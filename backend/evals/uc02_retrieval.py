"""Measure UC-02 retrieval and source validity against pinned sqlparse."""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import statistics
import tempfile
import time
from pathlib import Path

from .usage import trace_usage

ROOT = Path(__file__).resolve().parent
CITATION = re.compile(r"([A-Za-z0-9_./-]+):L(\d+)(?:-L?(\d+))?")


def citation_spans(text: str) -> set[tuple[str, int, int]]:
    return {(path, int(start), int(end or start)) for path, start, end in CITATION.findall(text)}


def run_uc02(target: Path) -> dict:
    from agent_system.subagents.rag_agent import query_codebase
    from agent_system.subagents.rag_agent.agent import validate_answer_citations
    dataset = [json.loads(line) for line in (ROOT / "datasets/uc02_sqlparse.jsonl").read_text().splitlines()]
    from scripts.fetch_target import verify_target_checkout
    if not target.is_dir() or not verify_target_checkout(target)["valid"]:
        raise ValueError("Fetch pinned sqlparse with python scripts/fetch_target.py first")
    results, recall_values, valid_count, citation_count = [], [], 0, 0
    # The edited case uses its own repository so evaluations never mutate the pinned target.
    with tempfile.TemporaryDirectory(prefix="rag-eval-") as temporary:
        edited_repo = Path(temporary) / "repo"
        for case in dataset:
            started = time.perf_counter()
            repo = target
            expected = case["evidence"]
            try:
                if case["category"] == "incremental":
                    shutil.copytree(target, edited_repo, ignore=shutil.ignore_patterns(".git", "__pycache__"))
                    repo = edited_repo
                    query_codebase(case["query"], str(repo))
                    path = repo / "sqlparse/__init__.py"
                    old = path.read_text()
                    path.write_text(old + '\n\ndef khoi_refresh_marker():\n    return "KHOI_REFRESH_SENTINEL"\n')
                    line = len(old.splitlines()) + 3
                    expected = [{"path": "sqlparse/__init__.py", "start_line": line, "end_line": line + 1}]
                response = query_codebase(case["query"], str(repo), top_k=5)
                from evals.evidence import record
                record(case["id"], response["run_id"], response["trace"])
                retrieval = next(e for e in response["trace"] if e["step"] == "rag_retrieval")
                retrieved = retrieval["top_citations"]
                spans = citation_spans("\n".join(retrieved))
                hits = sum(any(path == evidence["path"] and start <= evidence["end_line"] and end >= evidence["start_line"] for path, start, end in spans) for evidence in expected)
                recall = hits / len(expected) if expected else None
                if recall is not None:
                    recall_values.append(recall)
                # Count all emitted references, including those rejected by the validator.
                answer = response["answer"]
                emitted = citation_spans(re.sub(r"```.*?```", "", answer, flags=re.S))
                valid = [
                    citation for citation in validate_answer_citations(answer, repo)
                    if any(path == citation["file_path"] and start <= citation["start_line"]
                           <= citation["end_line"] <= end for path, start, end in spans)
                ]
                valid_count += len(valid)
                citation_count += len(emitted)
                passed = response["insufficient_evidence"] if not expected else bool(valid) and recall == 1.0
                passed = passed and len(valid) == len(emitted)
                if case["category"] == "incremental":
                    stats = next(e for e in response["trace"] if e["step"] == "rag_index_stats")
                    passed = passed and "KHOI_REFRESH_SENTINEL" in response["answer"] and stats["indexed_paths"] == ["sqlparse/__init__.py"]
                results.append({"id": case["id"], "category": case["category"], "status": "passed" if passed else "failed", "recall_at_5": recall, "expected": expected, "retrieved": retrieved, "citations": response["citations"], "emitted_citations": len(emitted), "valid_citations": len(valid), "indexed_paths": stats["indexed_paths"] if case["category"] == "incremental" else None, "insufficient_evidence": response["insufficient_evidence"], "latency_ms": (time.perf_counter() - started) * 1000, "run_id": response["run_id"], **trace_usage(response["trace"])})
            except Exception as exc:
                results.append({"id": case["id"], "status": "failed", "error": f"{type(exc).__name__}: {exc}"})
    latencies = [case["latency_ms"] for case in results if "latency_ms" in case]
    return {
        "suite": "uc02",
        "cases": results,
        "passed": sum(case["status"] == "passed" for case in results),
        "total": len(results),
        "recall_at_5": statistics.mean(recall_values) if recall_values else None,
        "citation_valid_rate": valid_count / citation_count if citation_count else None,
        "avg_latency_ms": statistics.mean(latencies) if latencies else None,
    }


def main():
    parser = argparse.ArgumentParser(description="Evaluate UC-02 retrieval against pinned sqlparse.")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    from scripts.fetch_target import get_default_target_dir
    report = run_uc02(get_default_target_dir())
    report["embedder"] = os.getenv("RAG_EMBEDDER", "hash")
    report["device"] = os.getenv("RAG_EMBEDDING_DEVICE", "cpu")
    report["llm_provider"] = os.getenv("LLM_PROVIDER", "fake")
    report["model"] = os.getenv("RAG_EMBEDDING_MODEL")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({k: v for k, v in report.items() if k != "cases"}))
    return 0 if report["passed"] == report["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
