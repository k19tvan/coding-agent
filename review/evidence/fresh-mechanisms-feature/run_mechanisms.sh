#!/usr/bin/env bash
set -uo pipefail

cd /workspace/uit/nhom-20/backend
evidence=/workspace/uit/nhom-20/review/evidence/fresh-mechanisms-feature
mkdir -p "$evidence/runtime/tmp" "$evidence/runtime/cache" "$evidence/runtime/traces"
export TMPDIR="$evidence/runtime/tmp"
export TMP="$TMPDIR"
export TEMP="$TMPDIR"
export UV_CACHE_DIR="$evidence/runtime/cache"
export PYTHONDONTWRITEBYTECODE=1
export PYTEST_ADDOPTS="-p no:cacheprovider"
export AGENT_AUDIT_LOG="$evidence/runtime/audit.jsonl"
export TRACE_DIR="$evidence/runtime/traces"
export UC10_CHECKPOINT_DB="$evidence/runtime/uc10.sqlite"
export LLM_PROVIDER=fake
export RAG_EMBEDDER=hash
export UV_OFFLINE=1
export UV_NO_SYNC=1

{
  date -u '+START %Y-%m-%dT%H:%M:%SZ'
  printf 'HEAD '; git rev-parse HEAD
  uv --version
  .venv/bin/python --version
  printf '\nEnvironment:\n'
  env | sort | grep -E '^(TMPDIR|TMP|TEMP|UV_CACHE_DIR|PYTHONDONTWRITEBYTECODE|PYTEST_ADDOPTS|AGENT_AUDIT_LOG|TRACE_DIR|UC10_CHECKPOINT_DB|LLM_PROVIDER|RAG_EMBEDDER|UV_OFFLINE|UV_NO_SYNC)='
  printf '\nExact pytest command (shell trace):\n'
  set -x
  uv run --offline --no-sync --frozen pytest -vv -rA --tb=short \
    --basetemp="$evidence/runtime/pytest" \
    --junitxml="$evidence/pytest.xml" --durations=15 \
    tests/unit/test_feature_agent.py \
    tests/unit/test_compaction.py \
    tests/unit/test_repo_memory.py \
    tests/unit/test_apply_patch.py \
    tests/unit/test_run_tests.py \
    tests/unit/test_bugfix_agent.py::test_verified_repair_has_report_trace_and_correct_test_sequence \
    tests/unit/test_bugfix_agent.py::test_regression_including_missing_and_skipped_tests_prevents_success \
    tests/unit/test_bugfix_agent.py::test_five_rounds_then_controlled_failure \
    tests/unit/test_bugfix_agent.py::test_patch_failure_refreshes_context_before_retry \
    tests/unit/test_bugfix_agent.py::test_patch_retry_limit_is_separate_from_iteration_limit \
    tests/unit/test_bugfix_agent.py::test_bad_test_execution_stops_without_patch \
    tests/unit/test_bugfix_agent.py::test_timeout_after_patch_does_not_hang_or_retry \
    tests/unit/test_bugfix_agent.py::test_token_limit_prevents_applying_llm_output \
    tests/unit/test_bugfix_agent.py::test_time_limit_prevents_next_side_effect \
    tests/unit/test_bugfix_agent.py::test_existing_test_edit_is_blocked_before_backend \
    tests/unit/test_bugfix_agent.py::test_large_patch_requires_justification \
    tests/unit/test_reviewer_agent.py::test_read_only_registry \
    tests/unit/test_reviewer_agent.py::test_overprivileged_registry_rejected_during_construction \
    tests/unit/test_reviewer_agent.py::test_model_adds_semantic_finding_but_citations_filtered \
    tests/unit/test_reviewer_agent.py::test_no_grounded_evidence_hands_off \
    tests/unit/test_reviewer_agent.py::test_second_request_goes_to_human_and_never_revises_a_second_time \
    tests/unit/test_reviewer_agent.py::test_first_approval_short_circuits_and_missing_coder_waits \
    tests/unit/test_reviewer_agent.py::test_coder_failure_hands_off_with_first_report \
    tests/unit/test_reviewer_agent.py::test_failed_review_never_approves \
    tests/integration/test_review_handoff.py \
    -k 'not test_http_memory_routes'
  status=$?
  set +x
  printf 'PYTEST_EXIT_CODE=%s\n' "$status"
  date -u '+END %Y-%m-%dT%H:%M:%SZ'
  exit "$status"
} 2>&1 | tee "$evidence/pytest.log"
