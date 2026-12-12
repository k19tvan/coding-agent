# UC-02 adaptive retrieval

The default live reader still uses `RAG_STRATEGY=full`. Set `RAG_STRATEGY=adaptive` before starting the backend to opt in for all live QA turns. Restart with `full` to roll back. Unknown values use the full reader. The existing offline retrieval path, UI, HTTP contract and evaluation policy are unchanged.

## Behavior

1. Index the same screened source snapshot as the full reader. The optional dense ranker uses the current repository's vector store. Each process retains one local embedding model keyed by model, revision, device, offline setting and maximum sequence length. API clients and their credentials stay outside this cache.
2. Match exact definitions across the index before limiting candidates. Prefer a named file and qualified symbol, then combine dense and lexical suggestions. The previous user question helps resolve follow-ups. Previous answers cannot serve as source evidence.
3. Read candidate files through the existing path filters and compare each file's SHA-256 to the snapshot. Send up to eight source passages first. On insufficient evidence or invalid citation ranges, expand once if more passages exist. Limit the expanded request to 24 passages and the smaller of 24,000 bytes and the configured source budget. These limits apply to selected sources, excluding instructions, history and output.
4. Fall back to the full reader if no valid answer emerges. Recognized overview and exhaustive questions go directly to the full reader. Negative phrasing checks are heuristic. A citation proves a location exists, not that every sentence is true. Use full mode when completeness is critical.
5. Validate returned citations against the current file contents. Inspect `rag_context`, `rag_expand_full`, `rag_retrieval`, `rag_dense_ranking` and `rag_dense_fallback` in the trace. Check `run_summary` for measured tokens and model calls. Expansion can cost more than a direct full scan.

## Local verification

Run from `backend/` with Python 3.12 and uv.

```bash
uv sync --frozen
LLM_PROVIDER=fake RAG_EMBEDDER=hash uv run --frozen pytest -q \
  tests/unit/test_{adaptive_rag,rag*,repository_qa,live_dense,chunking,chat_orchestrator}.py \
  tests/integration/test_rag*.py
uv run --frozen python -m scripts.fetch_target
out=$(mktemp -d)
LLM_PROVIDER=fake RAG_EMBEDDER=hash uv run --frozen python -m evals.uc02_adaptive \
  --out "$out/probe.jsonl"
```

The paired runner uses the 14 existing pinned cases plus 16 new cases. Each case runs three times in each mode with alternating order. The edit fixture uses a disposable copy. The original UC-02 evaluator still tests incremental invalidation. The probe uses a scripted reader that acknowledges only labeled ranges supplied in the current request. It tests coverage, fallback and provenance. It cannot grade natural language or estimate real tokens and latency.

## Live measurement

Run on a trusted machine with an authorized live provider, a clean pinned sqlparse checkout and a configured embedding runtime. The example assumes the local Qwen model and CUDA dependencies already exist in the active environment. Set the provider, model, base URL and credentials in the server environment. Keep credentials out of the repository. Live runs send repository content to the configured provider. Use a fresh output filename on each run.

```bash
export RAG_LIVE_DENSE=1 RAG_EMBEDDER=local
export RAG_EMBEDDING_MODEL=Qwen/Qwen3-Embedding-0.6B
export RAG_EMBEDDING_DEVICE=cuda RAG_EMBEDDING_OFFLINE=1
python -m evals.uc02_adaptive --live --ids symbol-split flow-parse symbol-lexer \
  --repeat 3 --out "$out/live.jsonl"
```

Omit `--ids` for the full 180-turn live run. Use `--target` for a non-default pinned checkout. Both modes share the same model cache. The local embedder warms up before measurement. Each row records the mode, repetition, latency in seconds, input tokens, successful model calls, dense ranker use, actual retrieval path, valid citation count and overlap with expected evidence in the first five citations. Missing evidence cases require a full read and the explicit no-evidence result. Review live answers separately for semantic correctness. Output may contain source excerpts and should stay private.

## Measurements on 2026-12-12

Base revision `2729df0`, pinned sqlparse `09dbe1e`, Qwen3-Embedding-0.6B on CUDA, Gemma UIT `gemma-4-26b`. The paired runs compared the two reader strategies on the same branch and shared warmed model and vector caches. These are end-to-end query measurements excluding browser rendering and startup. The full reader is the reference strategy. This comparison does not isolate the effect of caching relative to an unmodified deployment.

| Metric | Full | Adaptive |
|---|---:|---:|
| Live turns passing source checks | 9/9 | 9/9 |
| Median input tokens | 166,356 | 2,667 |
| Median successful calls | 12 | 1 |
| Median seconds | 14.373 | 3.989 |
| Nearest-rank P95 seconds | 22.877 | 5.602 |
| Valid cited ranges | 16/16 | 23/23 |
| Expected evidence recall in first five citations | 100% | 100% |

The live sample covers two symbol questions and one cross-file question, each repeated three times per mode. At this sample size nearest-rank P95 equals the maximum. The measured 98.4% input reduction and 72.25% latency reduction apply to these cases only. Range validation does not grade answer semantics.

The separate scripted probe passed 180/180 turns across 30 questions, with 66 of 90 adaptive turns using selected passages. The other 24 used whole-repository reading. The original 14-case offline suite with Qwen and fake generation passed 14/14, including the edited-file check.

A separate browser check on the adaptive server asked about `sqlparse.split` in `sqlparse/__init__.py`. The first request took 22.12 seconds including cold model startup. A warm HTTP repeat took 5.29 seconds. A query for the absent `parse_jwt_token` expanded to the full reader and returned no evidence in 21.15 seconds. Keep full mode as default pending broader live evaluation.
