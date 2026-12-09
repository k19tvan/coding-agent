# T18 evaluation evidence

These three reports retain measured suite metrics and per-case verdicts. Full local run reports include diagnostic and trace details.

| Run | Scope | Environment |
|---|---|---|
| [Baseline](baseline-hash.json) | UC-01–UC-07 and T19 | WSL, hash retrieval, fake LLM |
| [Candidate](candidate-qwen.json) | Same scope and case IDs | Server 152, Qwen3-Embedding-0.6B on CPU, fake LLM |
| [Checkpoint checks](workflow-checkpoints.json) | Submission scope with four additional T08 workflow cases | WSL, hash retrieval, fake LLM |

The candidate used the same pinned `sqlparse` target and a warm vector store from T06. UC-02 improved from **12/14 to 14/14**. Recall@5 rose from **0.85 to 1.00** and valid citations stayed at **100%**. The comparison found **zero previously passed cases regressed or disappeared**. Timing includes the actual environment and cache differences.

The third report verifies all ten UC-04 workflow and memory cases with the extended runner. Offline runs record the eleven live repair cases and three live feature cases as blocked.

Load these reports into the dashboard from the worktree root:

```sh
mkdir -p backend/evals/reports
cp docs/evidence/t18/*.json backend/evals/reports/
cd backend
uv run python -m evals.compare ../docs/evidence/t18/baseline-hash.json ../docs/evidence/t18/candidate-qwen.json --out evals/reports/hash-to-qwen
```
