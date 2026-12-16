"""Verify publication, screenshots, verbatim input/output and original-source invariance."""
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import unquote

from PIL import Image
from ci_memory_provenance import verify_ci_memory_history

root = Path("/workspace/uit/nhom-20")
review = root / "review"
output = review / "fixes-20261216"
evidence = output / "evidence"
cases = json.loads((evidence / "cases.json").read_text())
ci_memory_proofs = verify_ci_memory_history(cases)
require_saved_ci_memory_proofs = json.loads((evidence / "ci-memory-provenance.json").read_text())
assert ci_memory_proofs == require_saved_ci_memory_proofs, "CI memory provenance changed after scoring"
published = json.loads((evidence / "published-cases.json").read_text())
errors = []
source_checks = 0
images = []
source_manifest = {}
final_phase = max(int(path.name.split("-")[0].removeprefix("phase"))
                  for path in evidence.glob("phase*-source-sha256.json"))
deployed_sources = json.loads((evidence / f"phase{final_phase}-source-sha256.json").read_text())


def require(condition, message):
    if not condition:
        errors.append(str(message))


def check_links(path):
    text = re.sub(r"(?ms)^(`{3,})[^\n]*\n.*?^\1\s*$", "", path.read_text())
    for destination in re.findall(r"!?\[[^\]\n]*\]\(([^)\n]+)\)", text):
        destination = destination.strip().split(' "', 1)[0].strip("<>")
        if not destination or re.match(r"^(?:https?|mailto|data):", destination) or destination.startswith("#"):
            continue
        target = unquote(destination.split("#", 1)[0].split("?", 1)[0])
        if target:
            require((path.parent / target).exists(), f"Broken link {path}: {destination}")


require(len(published) == len(cases) + 1, "Missing published chat/task/Inspector dossier")
for relative, expected in deployed_sources.items():
    path = root / relative
    require(path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == expected,
            f"Application changed after deployment: {path}")
for case in cases:
    folder = Path(case["case_dir"])
    require(bool(re.fullmatch(r"testcase_\d{2}", folder.name)), f"Invalid canonical case: {folder}")
    raw_file = folder / "fresh-result.json"
    raw = json.loads(raw_file.read_text())
    score = json.loads((folder / "final-score.json").read_text())
    require(score["raw_sha256"] == hashlib.sha256(raw_file.read_bytes()).hexdigest(), f"Stale score: {folder}")
    for name in ("readme.md", "behaviour.md", "01-chat.png", "02-result.png"):
        require((folder / name).is_file(), f"Missing {folder / name}")
    for message in raw["messages"]:
        require(message in (folder / "readme.md").read_text(), f"Input not verbatim: {folder}")
    for response in raw["displayed"]:
        require(response in (folder / "behaviour.md").read_text(), f"UI output not verbatim: {folder}")
    require(raw["model"]["llm"] == {
        "provider": "openai_compatible", "model": "gemma-4-26b", "is_offline": False,
    }, f"Wrong provider/model: {folder}")
    if case.get("baseline_case_dir") and case.get("kind") != "task":
        baseline_file = Path(case["baseline_case_dir"]) / "fresh-result.json"
        if baseline_file.exists():
            baseline = json.loads(baseline_file.read_text())
            if baseline.get("case", {}).get("id") == case["id"]:
                require(raw["messages"] == baseline["messages"], f"Changed original inputs: {folder}")
    if case.get("kind") == "task":
        require(raw["messages"] == [case["full_issue"]], f"Feature issue changed: {folder}")
    initial = json.loads((folder / "initial-state.json").read_text())
    for relative, expected in initial["files_sha256"].items():
        path = Path(case["repo"]) / relative
        data = path.read_bytes() if path.is_file() else b""
        actual = hashlib.sha256(data).hexdigest()
        if actual != expected:
            proof = ci_memory_proofs.get(case["repo"])
            if (relative == ".agent_memory/ci_error_memory.json" and proof
                    and expected == proof["before_sha256"] and actual == proof["after_sha256"]):
                source_checks += 1
                continue
            suffix = b'\n\ndef khoi_refresh_marker():\n    return "KHOI_REFRESH_SENTINEL"\n'
            require(case.get("category") == "incremental" and relative == "sqlparse/__init__.py"
                    and data.endswith(suffix)
                    and hashlib.sha256(data[:-len(suffix)]).hexdigest() == expected,
                    f"Unexpected source mutation: {path}")
        source_checks += 1
    for oracle_name in ("hidden-grade.json", "hidden-oracle.json", "hidden-fix-oracle.json"):
        oracle = folder / oracle_name
        if oracle.exists():
            source_manifest[str(oracle.relative_to(review))] = hashlib.sha256(oracle.read_bytes()).hexdigest()

for uc in range(1, 12):
    for name in ("overview.png", "overview.md"):
        require((output / f"usecase_{uc:02d}" / name).is_file(), f"Missing UC{uc} overview: {name}")
for path in output.rglob("*.png"):
    try:
        with Image.open(path) as image:
            image.verify()
        with Image.open(path) as image:
            image.load()
            require(image.width >= 320 and image.height >= 200, f"Image too small: {path}")
            colors = image.convert("RGB").getcolors(maxcolors=8)
            require(colors is None or len(colors) > 5, f"Blank screenshot: {path}")
        images.append(str(path.relative_to(review)))
    except (OSError, ValueError, SyntaxError) as error:
        errors.append(f"Invalid PNG {path}: {error}")
for path in [*output.glob("*.md"), review / "readme.md", review / "coverage.md",
             *output.glob("usecase_*/overview.md"),
             *output.glob("usecase_*/testcase_*/*.md"),
             *output.glob("usecase_*/testcase_*/attempt_*/*.md")]:
    check_links(path)
bug = output / "usecase_03/testcase_08"
raw = json.loads((bug / "fresh-result.json").read_text())
issue = (root / raw["case"]["source"]).read_text()
require(raw["messages"][0] == "/issue " + issue, "bug-008 full issue was not sent verbatim")
require(hashlib.sha256(issue.encode()).hexdigest()
        == "c3a4da4e879bbea43f6ea74a52872067cb8047d0946e9c2ac7971ad2d50b84fd", "bug-008 original changed")
require((bug / "sandbox.diff").is_file(), "bug-008 actual sandbox diff missing")
grade = json.loads((bug / "hidden-grade.json").read_text())
require(bool(grade.get("processes")), "bug-008 real test subprocess outputs missing")
private_key = re.compile(r"sk-uit-[A-Za-z0-9]{20,}")
for path in output.rglob("*"):
    if path.is_file() and path.suffix in {".json", ".jsonl", ".md", ".log", ".py", ".cjs", ".diff"}:
        require(not private_key.search(path.read_text(errors="replace")), f"Credential found: {path}")
for relative, expected in json.loads((evidence / "baseline-checksums.json").read_text()).items():
    path = review / relative
    require(path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == expected,
            f"Baseline artifact modified: {path}")
result = {"errors": errors, "dossiers": len(published), "verified_pngs": len(images),
          "source_hash_checks": source_checks, "deployed_source_checks": len(deployed_sources),
          "images": images, "oracle_sha256": source_manifest}
(evidence / "artifact-validation.json").write_text(json.dumps(result, ensure_ascii=False, indent=2))
print(json.dumps({key: value for key, value in result.items() if key not in {"images", "oracle_sha256"}},
                 ensure_ascii=False, indent=2))
assert not errors
