# Bounded repository QA and specialist metrics

## Live comparison

On 17 December 2026 the team benchmark used the backend API in Python on host 152, Gemma 4 26B via UIT, local Qwen3-Embedding-0.6B on CUDA and sqlparse at 09dbe1eec31ed1b3cd05366748865f11ba427d32. The baseline was adaptive on 85d0036. The candidate was bounded on bc764ef, including upstream bc3ffc8. Each mode ran once over the 14 UC-02 cases with the embedding model and repository vectors warmed before timing. Live service load can vary. These timings exclude upload, first indexing and browser rendering. In a separate earlier bounded run the mean was 3.198 seconds.

| Metric | Adaptive | Bounded |
|---|---:|---:|
| Mean query time | 10.637 s | 2.649 s |
| Median query time | 5.836 s | 1.683 s |
| Mean reported tokens | 76,535 | 3,072 |
| Total chat tokens | 1,071,487 | 43,008 |
| Model calls | 89 | 17 |
| Cases passing | 14/14 | 14/14 |

For each positive case the returned citations had to cover the expected spans. All ten positive queries in bounded mode also reached Recall@5 of 1.0 on the actual dense ranking. The original baseline evaluator recorded answer citations only. Four negative cases required abstention. Adaptive scanned the repository, while bounded explicitly reported insufficient evidence. A partial read cannot prove absence. The new incremental check also requires the sentinel and exactly one reindexed file. Source coverage alone does not grade every statement in an answer.

| Case | Before (s) | After (s) | Tokens before | Tokens after | Calls before | Calls after |
|---|---:|---:|---:|---:|---:|---:|
| symbol-parse | 7.169 | 5.707 | 3137 | 2505 | 1 | 1 |
| symbol-split | 3.197 | 3.222 | 2716 | 2428 | 1 | 1 |
| symbol-lexer | 1.411 | 1.349 | 2960 | 2110 | 1 | 1 |
| symbol-validate | 2.024 | 1.859 | 3158 | 2537 | 1 | 1 |
| flow-parse | 33.345 | 8.086 | 176968 | 6517 | 15 | 2 |
| flow-format | 4.503 | 4.611 | 3638 | 2908 | 1 | 1 |
| setup-install | 1.852 | 1.457 | 2648 | 2004 | 1 | 1 |
| setup-cli | 25.067 | 1.533 | 183415 | 2346 | 16 | 1 |
| setup-conventions | 1.432 | 1.449 | 2536 | 2037 | 1 | 1 |
| missing-wallet | 16.795 | 1.7 | 174749 | 6226 | 13 | 2 |
| missing-kubernetes | 16.298 | 1.383 | 168006 | 1603 | 12 | 1 |
| after-edit | 2.269 | 1.667 | 2737 | 2302 | 1 | 1 |
| missing-auth-vn | 16.334 | 1.332 | 167488 | 1192 | 12 | 1 |
| missing-function-nearby | 17.226 | 1.728 | 177331 | 6293 | 13 | 2 |

## Reproduction

Run from backend with a clean pinned sqlparse checkout. Use a fresh output filename. The coverage probe supplies simulated answers. For a live run configure the approved provider privately, enable RAG_LIVE_DENSE=1, set RAG_EMBEDDER=local and use cached Qwen weights. Append --live to the last command only when authorized to send source excerpts. The evaluator alternates the order of modes across cases to reduce order bias.

```bash
uv sync --frozen
LLM_PROVIDER=fake uv run --frozen pytest -q tests/unit/test_adaptive_rag.py tests/unit/test_live_dense.py tests/unit/test_trace_usage.py
uv run --frozen python -m evals.uc02_adaptive --modes adaptive bounded --repeat 3 --preindex --out results.jsonl --ids symbol-parse symbol-split symbol-lexer symbol-validate flow-parse flow-format setup-install setup-cli setup-conventions missing-wallet missing-kubernetes after-edit missing-auth-vn missing-function-nearby
```

## Operations

The hosted Compose configurations select RAG_STRATEGY=bounded. Unconfigured Python processes keep their original full strategy. To restore exhaustive fallback set RAG_STRATEGY=adaptive. Bounded QA prioritizes named definitions and command examples and searches screened files locally when more evidence is needed. It sends at most two requests. RAG_TOKEN_BUDGET=8000 is a soft budget for chat tokens. Input length uses a byte-based estimate before each call and reported usage afterwards. Provider tokenization, extra client context and embedding work can differ from this estimate.

RAG_PREINDEX_ON_UPLOAD=1 enables a single background worker slot per process on published uploads. Busy uploads index lazily. Vector persistence uses the existing RAG_CACHE_DIR and is scoped by path and model settings. Changed files are still checked at query time. Enable preindexing only for trusted, approved embedding endpoints. Set it to 0 to disable eager processing.

The run summary includes llm_duration_ms, llm_failures and usage_complete. Missing usage makes totals partial. Durations sum individual attempts and can overlap. A resumed trace can include history from before approval, so do not add it to the original trace. The private rename optimization applies to explicit single-file private function renames. It keeps Rope, permission checks, rollback, API checks and tests. No live latency claim is made for approval, refactor or MCP.
