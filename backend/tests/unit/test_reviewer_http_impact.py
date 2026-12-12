"""End-to-end consumer checks exercise the real read-only registry, not the LLM."""

from difflib import unified_diff

import pytest

from agent_system.core.llm.client import FakeLLM
from agent_system.subagents.reviewer_agent import ReviewerAgent


@pytest.fixture(autouse=True)
def isolated_log(tmp_path_factory, monkeypatch):
    # Each review has a fresh audit log outside the repository under review.
    monkeypatch.setenv("AGENT_AUDIT_LOG", str(tmp_path_factory.mktemp("audit") / "events.jsonl"))


def patch(path, old, new):
    return "".join(unified_diff(old.splitlines(True), new.splitlines(True), "a/" + path, "b/" + path))


def review(tmp_path, source, client, *, updated=None, suffix="ts", checkout="old"):
    path = f"web/client.{suffix}"
    (tmp_path / "web").mkdir(exist_ok=True)
    revised = source.replace('"findings"', '"review_findings"')
    (tmp_path / "api.py").write_text(source if checkout == "old" else revised)
    (tmp_path / path).write_text(updated if updated is not None and checkout == "new" else client)
    diff = patch("api.py", source, revised)
    if updated is not None:
        diff += patch(path, client, updated)
    reviewer = ReviewerAgent(tmp_path, llm=FakeLLM([{"verdict": "approve", "findings": []}]))
    report = reviewer.review(diff)
    return [finding for finding in report.findings if finding.rule == "response-field-rename"]


def endpoint(decorator='@app.get("/api/review")'):
    return f'{decorator}\ndef review():\n    return {{"findings": [], "count": 1}}\n'


def view(call, *, prelude="", read="body.findings"):
    return prelude + f"""async function render() {{
  const response = await {call};
  const body = await response.json();
  return {read};
}}
"""


@pytest.mark.parametrize("method", ["GET", "POST", "PUT", "PATCH", "DELETE"])
@pytest.mark.parametrize("use_route", [False, True])
def test_match_exact_http_operation(tmp_path, method, use_route):
    decorator = (f'@bp.route("/api/review", methods=["{method}"])' if use_route
                 else f'@bp.{method.lower()}("/api/review")')
    client = view(f'fetch("/api/review", {{method: "{method.lower()}", headers: headers}})')
    finding, = review(tmp_path, endpoint(decorator), client)
    assert (finding.file, finding.line, finding.severity) == ("api.py", 3, "high")
    assert f"{method} /api/review" in finding.message
    assert "web/client.ts:L4" in finding.message


@pytest.mark.parametrize("suffix", ["js", "jsx", "ts", "tsx"])
def test_multi_method_route_and_json_status_tuple(tmp_path, suffix):
    source = '''from flask import jsonify as respond
@app.route("/api/review", methods=("GET", "POST"))
def review():
    return respond({"findings": []}), 201
'''
    client = view("fetch('/api/review?full=1', {'method': 'POST'})")
    finding, = review(tmp_path, source, client, suffix=suffix)
    assert f"web/client.{suffix}:L4" in finding.message
    assert "POST /api/review" in finding.message and finding.line == 4


def test_same_route_different_methods_are_distinct(tmp_path):
    source = endpoint() + '''
@app.post("/api/review")
def submit():
    return {"saved": True}
'''
    client = view('fetch("/api/review", {credentials: "same-origin"})')
    finding, = review(tmp_path, source, client)
    assert "GET /api/review" in finding.message


@pytest.mark.parametrize(("prelude", "call"), [
    ("const request = fetch;\n", 'request("/api/review", {method: "POST"})'),
    ("const send = window.fetch;\nconst request = send;\n", 'request("/api/review", {method: "POST"})'),
    ("function request(path, init) { return fetch(path, init); }\n", 'request("/api/review", {method: "POST"})'),
    ("const submit = path => fetch(path, {method: 'POST'});\n", 'submit("/api/review")'),
    ("const send = (url: string, method: string) => fetch(url, { method });\n", 'send("/api/review", "POST")'),
    ("const send = (url, options = {method: 'POST'}) => fetch(url, options);\n", 'send("/api/review")'),
    ("const url = '/api/review';\nconst verb = 'POST' as const;\n", "fetch(url, {method: verb})"),
    ("function send(url) { return fetch(url, {method: 'POST'}); }\nconst post = send;\n", 'post("/api/review")'),
])
def test_const_alias_and_forwarding_wrappers(tmp_path, prelude, call):
    client = view(call, prelude=prelude)
    finding, = review(tmp_path, endpoint('@app.post("/api/review")'), client)
    assert f"web/client.ts:L{4 + len(prelude.splitlines())}" in finding.message


def test_typed_wrapper_returning_json_and_aliased_payload(tmp_path):
    client = '''export async function request<T>(path: string, init?: RequestInit) {
  const response = await fetch(path, init);
  return response.json() as Promise<T>;
}
async function render() {
  const body = await request<Result>("/api/review");
  const alias = body;
  return alias["findings"];
}
'''
    finding, = review(tmp_path, endpoint(), client)
    assert "web/client.ts:L8" in finding.message


def test_method_fixed_by_wrapper_and_inline_json(tmp_path):
    client = '''const update = (url, body) => fetch(url, {method: "PATCH", body});
async function render() {
  const data = await (await update("/api/review", "{}")).json();
  return data.findings;
}
'''
    finding, = review(tmp_path, endpoint('@app.patch("/api/review")'), client)
    assert "PATCH /api/review" in finding.message and "web/client.ts:L4" in finding.message


@pytest.mark.parametrize("checkout", ["old", "new"])
def test_patched_client_and_alias_fallback(tmp_path, checkout):
    client = view('send("/api/review", {method: "PUT"})', prelude="const send = fetch;\n")
    updated = client.replace("body.findings", "body.review_findings ?? body.findings")
    assert not review(tmp_path, endpoint('@app.put("/api/review")'), client, updated=updated, checkout=checkout)


@pytest.mark.parametrize("call", [
    'fetch("/api/review", {method: "POST"})',
    'fetch("/api/review", {method: verb})',
    'fetch("/api/review", init)',
    'fetch("/api/review", {...options})',
    'fetch("/api/review", {method: "GET", ...options})',
    'fetch("/api/review", {[name]: "GET"})',
    'fetch("/api/review", {method: "GET", method: "DELETE"})',
    'fetch("/api/review-extra")',
    'fetch("/api/review" + suffix)',
    'send("/api/review")',
    'custom.fetch("/api/review")',
    'fetch("/api/review", {method: "GET "})',
])
def test_unresolved_or_mismatched_request_is_not_evidence(tmp_path, call):
    assert not review(tmp_path, endpoint(), view(call))


@pytest.mark.parametrize("client", [
    view('fetch("/api/review")', prelude='import fetch from "some-client";\n'),
    view('fetch("/api/review")').replace("render()", "render(fetch)"),
    view('fetch("/api/review")', prelude="const fetch = mock;\n"),
    view('request("/api/review")', prelude="const request = fetch;\n").replace("render()", "render(request)"),
    view('request("/api/review")', prelude="function other() { const request = fetch; }\n"),
    view('request("/api/review")', prelude="let request = fetch;\n"),
    view('request("/api/review")', prelude="function request(url) { return request(url); }\n"),
    view('request("/api/review")', prelude="function request(url) { if (flag) return other(); return fetch(url); }\n"),
    view('request("/api/review")', prelude="function request(url) { return fetch('/another'); }\n"),
    view('fetch("/api/review")', read="items => items.findings"),
    view('fetch("/api/review")', read="body => body.findings"),
    view('fetch("/api/review")').replace("await response.json()", "response.json()"),
    view('fetch("/api/review")').replace("await fetch", "fetch"),
    view('fetch("/api/review")') + "\nfunction broken( {",
])
def test_no_guessing_across_scopes_or_unknown_functions(tmp_path, client):
    assert not review(tmp_path, endpoint(), client)


@pytest.mark.parametrize("decorator", [
    '@app.route("/api/review", methods=verbs)',
    '@app.route("/api/review", methods=["POST", verb])',
    '@app.route("/api/review", methods=["POST"])',
    '@app.get("/api/<name>")',
    '@app.get(prefix + "/api/review")',
])
def test_unmatched_or_dynamic_flask_routes(tmp_path, decorator):
    assert not review(tmp_path, endpoint(decorator), view('fetch("/api/review")'))



@pytest.mark.parametrize("client", [
    view('fetch("/api/review")').replace("render()", "render({fetch})"),
    view('fetch("/api/review")', prelude="const {fetch} = custom;\n"),
    view('fetch("/api/review")', prelude="const {request: fetch} = custom;\n"),
    view('fetch("/api/review")', read="body.findings = body.review_findings"),
    view('fetch("/api/review")', read="delete body.findings"),
    view('fetch("/api/review")', read="(body.review_findings) ?? (body.findings)"),
    view('fetch("/api/review")').replace("return body.findings;", "const b = body; return b.review_findings ?? body.findings;"),
    view('fetch("/api/review")').replace("return body.findings;", "for (const body of rows) { show(body.findings); }"),
    view('fetch("/api/review")').replace("return body.findings;", "try {} catch (body) { show(body.findings); }"),
    view('fetch("/api/review", opts)', prelude='const opts = {method:"GET"}; opts.method = "POST";\n'),
    view('request("/api/review")', prelude="function request(url) { return fetch(url); }\nrequest = other;\n"),
])
def test_writes_fallbacks_and_shadowing_are_not_reads(tmp_path, client):
    assert not review(tmp_path, endpoint(), client)


@pytest.mark.parametrize("read", [
    "(body as Review).findings", "body!.findings", "(body).findings", "(await response.json()).findings",
])
def test_typescript_and_inline_body_reads(tmp_path, read):
    client = view('fetch("/api/review")', read=read)
    finding, = review(tmp_path, endpoint(), client)
    assert "web/client.ts:L4" in finding.message


def test_keyword_route_and_unrelated_import_renaming(tmp_path):
    client = view('fetch("/api/review", {method: "POST"})', prelude='import {fetch as fakeFetch} from "./mocks";\n')
    finding, = review(tmp_path, endpoint('@app.route(rule="/api/review", methods=["POST"])'), client)
    assert "POST /api/review" in finding.message


def test_explicit_undefined_uses_wrapper_default(tmp_path):
    client = view('post("/api/review", undefined)', prelude='function post(url, init={method: "POST"}) { return fetch(url, init); }\n')
    finding, = review(tmp_path, endpoint('@app.post("/api/review")'), client)
    assert "POST /api/review" in finding.message



@pytest.mark.parametrize("binding", ["findings", "findings: rows", '"findings": rows'])
def test_destructured_payload(tmp_path, binding):
    client = view('fetch("/api/review")').replace(
        "return body.findings;", f"const {{{binding}}} = body;"
    )
    finding, = review(tmp_path, endpoint(), client)
    assert "web/client.ts:L4" in finding.message


@pytest.mark.parametrize(("specifier", "method", "exported", "expected"), [
    ("./http", "PUT", True, True),
    ("./http.ts", "PUT", True, True),
    ("./http", "GET", True, False),
    ("./http", "PUT", False, False),
    ("http", "PUT", True, False),
    ("../../http", "PUT", True, False),
])
def test_named_import_of_forwarding_helper(tmp_path, specifier, method, exported, expected):
    (tmp_path / "web").mkdir()
    helper = ("export " if exported else "") + (
        f'function save(path: string) {{ return fetch(path, {{method: "{method}"}}); }}\n'
    )
    (tmp_path / "web/http.ts").write_text(helper)
    client = view('send("/api/review")', prelude=f'import {{save as send}} from "{specifier}";\n')
    findings = review(tmp_path, endpoint('@app.put("/api/review")'), client)
    assert bool(findings) is expected
    if expected:
        assert "web/client.ts:L5" in findings[0].message


def test_no_guess_between_ambiguous_helper_modules(tmp_path):
    (tmp_path / "web").mkdir()
    (tmp_path / "web/http.ts").write_text("export const send = fetch;")
    (tmp_path / "web/http.js").write_text("export const send = mock;")
    client = view('send("/api/review")', prelude='import {send} from "./http";\n')
    assert not review(tmp_path, endpoint(), client)


def test_no_read_through_symlinked_client_module(tmp_path):
    root, private = tmp_path / "repo", tmp_path / "private"
    (root / "web").mkdir(parents=True)
    private.mkdir()
    helper = private / "helper.ts"
    helper.write_text("export const send = fetch;")
    try:
        (root / "web/http.ts").symlink_to(helper)
    except OSError:
        pytest.skip("Creating file symlinks is unavailable")
    client = view('send("/api/review")', prelude='import {send} from "./http";\n')
    assert not review(root, endpoint(), client)



@pytest.mark.parametrize(("helper", "binding", "detected"), [
    ("export default function send(path) { return fetch(path); }", "load", True),
    ("export default function send(path) { return fetch(path); }", "{send as load}", False),
    ("export default path => fetch(path);", "load", True),
    ("const request = fetch; export {request as get};", "{get as load}", True),
    ("export function send(path) {return fetch(path);}\nsend = other;", "{send as load}", False),
])
def test_only_the_exported_binding_is_available(tmp_path, helper, binding, detected):
    (tmp_path / "web").mkdir()
    (tmp_path / "web/http.ts").write_text(helper)
    client = view('load("/api/review")', prelude=f'import {binding} from "./http";\n')
    assert bool(review(tmp_path, endpoint(), client)) is detected


def test_wrapper_overrides_spread_method(tmp_path):
    client = view('post("/api/review", options)',
                  prelude='const post = (path, opts) => fetch(path, {...opts, method: "POST"});\n')
    finding, = review(tmp_path, endpoint('@app.post("/api/review")'), client)
    assert "POST /api/review" in finding.message
