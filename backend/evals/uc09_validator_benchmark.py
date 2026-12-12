"""Offline synthetic claim benchmark; human comparison requires explicit annotations."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from pydantic import BaseModel, ConfigDict, Field
from agent_system.subagents.release_notes_agent.contracts import ReleaseEvidenceBundle, ReleaseNotesDraft
from agent_system.subagents.release_notes_agent.validator import validate_release_notes


class HumanReferenceAnnotation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    case_id: str = Field(min_length=1)
    verified_by_human: bool = False
    annotator: str = ""
    expected_claims: list[str] = Field(default_factory=list)
    notes: str = ""


def _read_records(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def compare_against_human_references(generated_path, human_ref_path=None) -> dict[str, Any]:
    """Compare exact normalized claims only for explicitly human-verified cases.

    This measures agreement with annotations, not semantic equivalence or live LLM quality.
    """
    pending = {"status": "pending_human_reference", "human_metrics": None}
    if human_ref_path is None or not Path(human_ref_path).is_file():
        return pending
    refs = [HumanReferenceAnnotation.model_validate(r) for r in _read_records(Path(human_ref_path))]
    verified = [r for r in refs if r.verified_by_human]
    if not verified:
        return pending
    if any(not r.annotator.strip() or not r.expected_claims for r in verified):
        raise ValueError("Human-verified annotations require an annotator and expected claims.")
    if len({r.case_id for r in refs}) != len(refs):
        raise ValueError("Duplicate human reference case_id.")
    generated = _read_records(Path(generated_path))
    by_id = {r["case_id"]: r for r in generated}
    if len(by_id) != len(generated):
        raise ValueError("Duplicate generated case_id.")
    missing = [r.case_id for r in verified if r.case_id not in by_id]
    if missing:
        raise ValueError(f"Generated results missing annotated cases: {missing}")
    true_positive = predicted = expected = 0
    normalize = lambda values: {" ".join(v.split()).casefold() for v in values}
    for ref in verified:
        actual = normalize(by_id[ref.case_id]["claims"])
        target = normalize(ref.expected_claims)
        true_positive += len(actual & target)
        predicted += len(actual)
        expected += len(target)
    return {"status": "compared", "human_metrics": {
        "verified_cases": len(verified), "matched_claims": true_positive,
        "precision": true_positive / predicted if predicted else 0.0,
        "recall": true_positive / expected if expected else 0.0,
        "method": "exact normalized claim agreement",
    }}


def run_benchmark(cases_path: Path | None = None) -> dict[str, Any]:
    directory = Path(__file__).resolve().parent
    fixtures = json.loads((directory / "uc09_validator_fixture.json").read_text(encoding="utf-8"))
    cases = _read_records(cases_path or directory / "cases_uc09_validator_claims.jsonl")
    if not cases or len({c["id"] for c in cases}) != len(cases):
        raise ValueError("Claim dataset must be nonempty with unique IDs.")
    results = []
    for case in cases:
        fixture = fixtures[case["fixture"]]
        bundle = ReleaseEvidenceBundle.model_validate(fixture["bundle"])
        draft_data = json.loads(json.dumps(fixture["draft"]))
        for patch in case.get("patches", []):
            target = draft_data
            for key in patch["path"][:-1]:
                target = target[key]
            target[patch["path"][-1]] = patch["value"]
        draft = ReleaseNotesDraft.model_validate(draft_data)
        _, report = validate_release_notes(draft, bundle)
        results.append({"case_id": case["id"], "grounded": case["grounded"],
                        "accepted": report.is_valid, "errors": report.errors, "rationale": case["rationale"]})
    grounded = [r for r in results if r["grounded"]]
    ungrounded = [r for r in results if not r["grounded"]]
    if not grounded or not ungrounded:
        raise ValueError("Benchmark requires grounded and ungrounded claims.")
    accepted = sum(r["accepted"] for r in grounded)
    rejected = sum(not r["accepted"] for r in ungrounded)
    return {"provenance": "synthetic offline validator fixtures; not human or live LLM evaluation",
            "grounded_total": len(grounded), "grounded_accepted": accepted,
            "grounded_false_rejections": len(grounded) - accepted,
            "false_rejection_rate": (len(grounded) - accepted) / len(grounded),
            "ungrounded_total": len(ungrounded), "ungrounded_rejected": rejected,
            "ungrounded_rejection_rate": rejected / len(ungrounded), "cases": results}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--cases", type=Path)
    parser.add_argument("--generated", type=Path)
    parser.add_argument("--human-reference", type=Path)
    args = parser.parse_args(argv)
    report = run_benchmark(args.cases)
    report["human_comparison"] = compare_against_human_references(args.generated, args.human_reference)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / "uc09_validator_report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    (args.output_dir / "uc09_validator_report.md").write_text(
        "# UC-09 validator benchmark\n\n" + report["provenance"] + "\n\n" +
        f"Grounded accepted: {report['grounded_accepted']}/{report['grounded_total']}\n\n"
        f"False rejection rate: {report['false_rejection_rate']:.3f}\n\n"
        f"Ungrounded rejected: {report['ungrounded_rejected']}/{report['ungrounded_total']}\n\n"
        f"Human comparison: {report['human_comparison']['status']}\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "cases"}, indent=2))
    return 0 if report["ungrounded_rejection_rate"] == 1.0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
