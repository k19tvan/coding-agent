"""Paired UC-02 reader benchmark. The default probe checks source coverage, not prose quality."""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import tempfile
import time
from pathlib import Path

from agent_system.core.llm.client import FakeLLM
from agent_system.subagents.rag_agent import query_codebase
from agent_system.subagents.rag_agent.citations import extract_source_ranges
from agent_system.subagents.rag_agent.prompts import NOT_FOUND_MESSAGE
from agent_system.subagents.rag_agent.repository_qa import INSUFFICIENT
from agent_system.subagents.rag_agent.service import preindex_repository
from scripts.fetch_target import get_default_target_dir, verify_target_checkout

DATA = Path(__file__).parent / "datasets"
LABEL = re.compile(r"\[(S\d+)\] (?:\[Source: )?([^\s]+?):L(\d+)-L(\d+)")


def cases():
    for filename in ("uc02_sqlparse.jsonl", "uc02_adaptive.jsonl"):
        for line in (DATA / filename).read_text(encoding="utf-8").splitlines():
            yield json.loads(line)


def overlaps(ref, expected):
    path, low, high = ref
    return path == expected["path"] and low <= expected["end_line"] and high >= expected["start_line"]


def probe(expected):
    # Only acknowledge gold evidence visible in this request. Never put gold
    # labels in the retrieval query. A partial match requires more context.
    def respond(messages):
        packet = messages[-1].content.split("</evidence>", 1)[0]
        visible = [(key, (path, int(lo), int(hi))) for key, path, lo, hi in LABEL.findall(packet)]
        matches = [next((key for key, ref in visible if overlaps(ref, item)), None) for item in expected]
        if "Extract up to four" in messages[0].content:
            return {"facts": [{"text": "Visible", "source": key} for key in matches if key]}
        if not matches or not all(matches):
            return "NO_EVIDENCE"
        return "Visible " + " ".join(f"[{key}]" for key in matches)

    client = FakeLLM([respond])
    client.name = "coverage-probe"
    return client


def measure(case, root, strategy, live):
    expected = case["evidence"]
    os.environ["RAG_STRATEGY"] = strategy
    started = time.monotonic()
    result = query_codebase(case["query"], str(root), history=case.get("history", []),
                            llm=None if live else probe(expected))
    trace = result["trace"]
    calls = [event for event in trace if event["step"] == "llm_call"]
    refs = list(dict.fromkeys(extract_source_ranges(result["answer"])))
    hits = sum(any(overlaps(ref, item) for ref in refs[:5]) for item in expected)
    reader = next((e for e in trace if e["step"] == "rag_retrieval"), {})
    valid = len(result["citations"])
    ranking = next((e for e in trace if e["step"] == "rag_dense_ranking"), None)
    ranked = []
    if ranking:
        for label in ranking["top_citations"][:5]:
            path, lo, hi = re.fullmatch(r"(.+):L(\d+)-L(\d+)", label).groups()
            ranked.append((path, int(lo), int(hi)))
    ranked_hits = sum(any(overlaps(ref, item) for ref in ranked) for item in expected)
    if expected:
        passed = result["grounded"] and hits == len(expected) and valid == len(refs)
        if live and case["category"] == "incremental":
            stats = next(e for e in trace if e["step"] == "rag_index_stats")
            passed = (passed and "KHOI_REFRESH_SENTINEL" in result["answer"]
                      and stats["indexed_paths"] == ["sqlparse/__init__.py"])
    elif strategy == "bounded":
        # Bounded mode must abstain, never infer nonexistence from a partial scan.
        passed = (result["answer"] == INSUFFICIENT and result["insufficient_evidence"]
                  and reader.get("fusion") == "bounded" and (bool(calls) or any(
                      e["step"] == "rag_local_search" and not e["matching_files"] for e in trace))
                  and not any(e["step"] == "rag_budget_exhausted" for e in trace))
    else:
        passed = result["answer"] == NOT_FOUND_MESSAGE and reader.get("fusion") == "whole_repository"
    if live and not calls and expected:
        passed = False
    return dict(id=case["id"], mode=strategy, live=live, seconds=round(time.monotonic() - started, 3),
                prompt=trace[-1]["tokens"]["prompt"] if live else None,
                completion=trace[-1]["tokens"]["completion"] if live else None,
                usage_complete=trace[-1]["usage_complete"] if live else None,
                ranked_recall=ranked_hits / len(expected) if ranking and expected else None,
                calls=len(calls), fusion=reader.get("fusion"), refs=len(refs), valid=valid,
                dense=any(e["step"] == "rag_dense_ranking" for e in trace),
                recall=hits / len(expected) if expected else None, passed=passed,
                answer=result["answer"] if live else None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--target", type=Path, default=get_default_target_dir())
    parser.add_argument("--live", action="store_true", help="Send selected repository sources to the configured LLM")
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--ids", nargs="+")
    parser.add_argument("--modes", choices=("full", "adaptive", "bounded"), nargs="+",
                        default=["full", "adaptive"])
    parser.add_argument("--preindex", action="store_true", help="Warm the target before measuring queries")
    args = parser.parse_args()
    selected = {c["id"]: c for c in cases()}
    ids = args.ids or list(selected)
    if args.repeat < 1 or set(ids) - selected.keys():
        parser.error("Choose known case IDs and a positive repeat count")
    if args.live and os.getenv("LLM_PROVIDER", "fake") == "fake":
        parser.error("Configure a live LLM provider first")
    if not verify_target_checkout(args.target)["valid"]:
        parser.error("Fetch the clean pinned sqlparse revision first")
    if os.getenv("RAG_LIVE_DENSE") == "1" and os.getenv("RAG_EMBEDDER") == "local":
        from agent_system.subagents.rag_agent.live_dense import _live_embedder
        _live_embedder().embed(["warmup"], is_query=True)
    if args.preindex:
        print("preindex", preindex_repository(args.target))
    errors = 0
    with tempfile.TemporaryDirectory() as tmp, args.out.open("x", encoding="utf-8") as report:
        edited = Path(tmp) / "copy"
        for iteration in range(args.repeat):
            for position, name in enumerate(ids):
                case = selected[name]
                repo = args.target
                modes = args.modes
                for strategy in modes[::-1] if (position + iteration) % 2 else modes:
                    if case["category"] == "incremental":
                        if not edited.exists():
                            shutil.copytree(repo, edited, ignore=shutil.ignore_patterns(".git", "__pycache__"))
                        repo = edited
                        path = edited / "sqlparse/__init__.py"
                        original = (args.target / "sqlparse/__init__.py").read_text()
                        path.write_text(original)
                        preindex_repository(repo)
                        path.write_text(original + '\n\ndef khoi_refresh_marker():\n    return "KHOI_REFRESH_SENTINEL"\n')
                        line = len(original.splitlines()) + 3
                        case["evidence"] = [dict(path="sqlparse/__init__.py", start_line=line, end_line=line+1)]
                    row = measure(case, repo, strategy, args.live)
                    errors += not row["passed"]
                    print(json.dumps(dict(rep=iteration, **row), ensure_ascii=False), file=report, flush=True)
    return int(errors > 0)


if __name__ == "__main__":
    raise SystemExit(main())
