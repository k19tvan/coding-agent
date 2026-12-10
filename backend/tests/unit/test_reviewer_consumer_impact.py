from difflib import unified_diff

import pytest

from agent_system.core.llm.client import FakeLLM
from agent_system.subagents.reviewer_agent import ReviewerAgent


API = '''@app.get("/api/review")
def review():
    return {"findings": [], "count": 0}
'''
CLIENT = '''async function draw() {
  const response = await fetch("/api/review");
  const body = await response.json();
  return body.findings.length;
}
'''


def patch(path, old, new):
    return "".join(unified_diff(old.splitlines(True), new.splitlines(True), "a/" + path, "b/" + path))


def review(tmp_path, *, after=None, client=CLIENT, new_client=None, checkout="old"):
    after = after or API.replace("findings", "review_findings")
    (tmp_path / "api.py").write_text(API if checkout == "old" else after)
    (tmp_path / "view.tsx").write_text(client if checkout == "old" or new_client is None else new_client)
    diff = patch("api.py", API, after)
    if new_client is not None:
        diff += patch("view.tsx", client, new_client)
    agent = ReviewerAgent(tmp_path, llm=FakeLLM([{"verdict": "approve", "findings": []}]))
    return agent.review(diff)


@pytest.mark.parametrize("checkout", ["old", "new"])
def test_review_cites_changed_key_and_matching_consumer(tmp_path, checkout):
    report = review(tmp_path, checkout=checkout)
    assert report.verdict == "request_changes"
    finding, = report.findings
    assert (finding.rule, finding.file, finding.line) == ("response-field-rename", "api.py", 3)
    assert "view.tsx:L4" in finding.message and "/api/review" in finding.message


def test_review_keeps_compatible_alias(tmp_path):
    assert review(tmp_path, after=API.replace('"count"', '"review_findings": [], "count"')).verdict == "approve"


@pytest.mark.parametrize("checkout", ["old", "new"])
def test_review_uses_revised_consumer_in_same_diff(tmp_path, checkout):
    assert review(tmp_path, new_client=CLIENT.replace("body.findings", "body.review_findings"),
                  checkout=checkout).verdict == "approve"


@pytest.mark.parametrize("client", [
    CLIENT.replace("/api/review", "/api/orders"),
    CLIENT.replace('fetch("/api/review")', 'fetch("/api/review", {method: "POST"})'),
    CLIENT.replace("return body.findings.length;", 'return "body.findings"; // body.findings'),
    CLIENT.replace("return body.findings.length;", "function other(body) { return body.findings; }"),
    CLIENT.replace("return body.findings.length;", "return unrelated.findings;"),
])
def test_unrelated_same_name_does_not_block_review(tmp_path, client):
    assert review(tmp_path, client=client).verdict == "approve"


def test_read_by_string_index_in_inline_fetch(tmp_path):
    client = """async function draw() {
      const payload = await (await fetch('/api/review')).json();
      return payload['findings'];
    }"""
    assert "view.tsx:L3" in review(tmp_path, client=client).findings[0].message


@pytest.mark.parametrize("expression", ["body.findings ?? body.review_findings",
                                        "body.review_findings || body['findings']"])
def test_compatible_browser_fallback(tmp_path, expression):
    assert review(tmp_path, client=CLIENT.replace("body.findings.length", expression)).verdict == "approve"


@pytest.mark.parametrize(("consumer", "alias", "broken"), [
    ("from pkg.calc import total as sum_items", "", True),
    ("from .calc import total", "", True),
    ("from pkg.other import total", "", False),
    ("from pkg.calc import total", "total = calculate_total\n", False),
    ("from pkg.calc import calculate_total", "", False),
])
def test_renamed_python_import(tmp_path, consumer, alias, broken):
    before = "def total(items):\n    return sum(items)\n"
    after = before.replace("def total(", "def calculate_total(") + alias
    package = tmp_path / "pkg"
    package.mkdir()
    (package / "calc.py").write_text(before)
    (package / "report.py").write_text(consumer)
    agent = ReviewerAgent(tmp_path, llm=FakeLLM([{"verdict": "approve", "findings": []}]))
    report = agent.review(patch("pkg/calc.py", before, after))
    hits = [finding for finding in report.findings if finding.rule == "broken-python-import"]
    assert bool(hits) == broken
    if broken:
        assert hits[0].line == 1 and "pkg/report.py:L1" in hits[0].message


def test_flask_jsonify_alias_and_explicit_get(tmp_path):
    before = '''from flask import jsonify as respond
@app.route("/api/review", methods=["GET"])
def view():
    return respond(findings=[])
'''
    after = before.replace("findings=", "review_findings=")
    (tmp_path / "api.py").write_text(after)
    (tmp_path / "view.js").write_text(CLIENT)
    agent = ReviewerAgent(tmp_path, llm=FakeLLM([{"verdict": "approve", "findings": []}]))
    finding, = agent.review(patch("api.py", before, after)).findings
    assert finding.line == 4 and "view.js:L4" in finding.message
