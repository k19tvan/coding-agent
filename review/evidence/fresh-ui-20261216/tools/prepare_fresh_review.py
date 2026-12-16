"""Materialize only owned review fixtures; keep hidden tests outside UI inputs."""
import json
import hashlib
import shutil
import subprocess
from pathlib import Path

from evals.issues.prepare import prepare_workspace, copy_clean_target_tree
from evals.uc07_evals import load_uc07_cases, materialize_uc07_repo
from evals.uc09_evals import load_uc09_cases, materialize_uc09_repo
from evals.uc10_evals import load_uc10_cases, materialize_uc10_repo
from scripts.fetch_target import get_default_target_dir, verify_target_checkout

root = Path("/workspace/uit/nhom-20")
runtime = Path(__file__).parent / "fresh-review-workspaces"
runtime.mkdir(exist_ok=True)
target = get_default_target_dir()
assert verify_target_checkout(target)["valid"]
cases = []


def load(name):
    return [json.loads(line) for line in (root / "backend/evals" / name).read_text().splitlines() if line.strip()]


def add(uc, case_id, repo, message="", **extra):
    case_dir = root / "review" / f"usecase_{uc:02}" / f"testcase_{case_id.lower()}"
    case_dir.mkdir(parents=True, exist_ok=True)
    initial = case_dir / "initial-state.json"
    if not initial.exists():
        initial.write_text(json.dumps({
            "repo_path": str(repo),
            "files_sha256": {p.relative_to(repo).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                             for p in repo.rglob("*") if p.is_file() and not p.is_symlink()
                             and not any(part in {".git", "__pycache__", ".pytest_cache"} for part in p.relative_to(repo).parts)},
        }, ensure_ascii=False, indent=2))
    cases.append(dict(uc=uc, id=case_id.lower(), repo=str(repo), message=message, case_dir=str(case_dir), **extra))


qa_repo = runtime / "sqlparse-qa"
if not qa_repo.exists():
    copy_clean_target_tree(target, qa_repo)
for case in load("datasets/uc01_sqlparse.jsonl"):
    add(1, "sqlparse-" + case["id"], qa_repo, "/issue " + case["title"] + "\n" + case["description"],
        expected={"type": case["type"], "route": case["route"]}, source="backend/evals/datasets/uc01_sqlparse.jsonl")
for case in load("cases.jsonl"):
    add(1, case["id"], root / "backend" / case["repo_path"], "/issue " + case["title"] + "\n" + case["description"],
        expected=case["expected"], clarified_text=case.get("clarified_text"),
        fault_injection=case.get("fault_injection"), source="backend/evals/cases.jsonl")
for case in load("datasets/uc02_sqlparse.jsonl"):
    repo = qa_repo
    if case["category"] == "incremental":
        repo = runtime / "sqlparse-after-edit"
        if not repo.exists():
            copy_clean_target_tree(target, repo)
    add(2, case["id"], repo, "/ask " + case["query"], expected=case["evidence"], category=case["category"],
        source="backend/evals/datasets/uc02_sqlparse.jsonl")
for uc, prefix in [(3, "bug"), (4, "feature")]:
    for folder in sorted((root / "backend/evals/issues").glob(prefix + "-*")):
        issue = (folder / "issue.md").read_text()
        repo = runtime / folder.name
        if not repo.exists():
            prepare_workspace(folder.name, repo, target_dir=target, allow_network=False)
        add(uc, folder.name, repo, "/issue " + issue if uc == 3 else issue,
            full_issue=issue, kind="bug" if uc == 3 else "task",
            expected="Hidden acceptance tests pass with no baseline regressions.",
            source=f"backend/evals/issues/{folder.name}/issue.md")
for case in load("cases_uc06_review.jsonl"):
    review_repo = runtime / ("review-" + case["id"])
    review_repo.mkdir(exist_ok=True)
    (review_repo / "AGENTS.md").write_text("Use snake_case for Python functions. Add tests for changed behavior.\n")
    for name, text in case.get("files", {}).items():
        file = review_repo / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text)
    add(6, case["id"], review_repo, "/review\n" + case["diff"], expected=case["expected"],
        anchors=case["anchors"], source="backend/evals/cases_uc06_review.jsonl")
for case in load_uc07_cases():
    repo = runtime / case.id.lower()
    if not repo.exists():
        materialize_uc07_repo(case, repo)
    request = dict(target_file=case.target_file, target_symbols=case.target_symbols,
                   specification=case.specification, requirements=case.requirements)
    message = "Generate and run pytest unit tests for module " + case.target_file + ".\n"
    message += json.dumps(request, ensure_ascii=False, indent=2)
    add(7, case.id, repo, message, expected=vars(case.expected), source="backend/evals/cases_uc07_test_generation.jsonl")
for case in load("cases_uc08_ci.jsonl"):
    text = (root / "backend" / case["log_path"]).read_text()
    add(8, case["id"], qa_repo, "/ci " + text, expected=case["expected_category"], source="backend/" + case["log_path"])
for case in load_uc09_cases():
    repo = runtime / case.id.lower()
    materialized = materialize_uc09_repo(case, repo) if not repo.exists() else None
    base = materialized.base_sha if materialized else subprocess.check_output(
        ["git", "-C", str(repo), "rev-list", "--max-parents=0", "HEAD"], text=True).strip()
    request = dict(case.request_inputs, base_ref=base, head_ref="HEAD")
    add(9, case.id, repo, "Generate a PR description and Keep a Changelog release notes for this repository.\n"
        + json.dumps(request, ensure_ascii=False, indent=2, default=lambda item: item.model_dump(mode="json")), expected=case.expected.model_dump(),
        source="backend/evals/cases_uc09_release_notes.jsonl")
for case in load_uc10_cases():
    repo = runtime / case.id
    if not repo.exists():
        materialize_uc10_repo(case, repo)
    request = case.request_inputs.model_dump()
    add(10, case.id, repo, "Perform this behavior-preserving refactor in an isolated copy; do not modify existing tests.\n"
        + json.dumps(request, ensure_ascii=False, indent=2), expected=case.expected.model_dump(),
        source="backend/evals/cases_uc10_safe_refactor.jsonl",
        fault_injection_required=case.scenario == "step_breaking_tests")
manifest = root / "review/evidence/fresh-ui-20261216/cases.json"
manifest.write_text(json.dumps(cases, ensure_ascii=False, indent=2))
print("Prepared", len(cases), "cases:", manifest)
