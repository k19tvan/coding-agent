# UC-07 Unit Test Generation (`T12`, `K2`, `K7`)

> Branch: `feature/uc07-unit-test-generation` (based on `origin/feature/skills-framework`)
>
> Primary Package: `backend/src/agent_system/subagents/test_generation_agent/`
>
> Skill Contract: `skills/unit-test-generation/SKILL.md`
>
> Agent Role: `test_generation_agent` (`allowed_tools`: `list_files`, `read_file`, `search_code`, `apply_patch`, `run_tests`)

---

## 1. Architecture & Workflow

`TestGenerationAgent` executes a deterministic, fail-closed LangGraph state machine orchestrating pure static analysis, skill-governed context collection, bounded test generation/repair, anti-cheating verification, scoped workspace mutation, sandboxed pytest/coverage execution, and oracle-grounded failure triage:

```text
validate_request
  └──► analyze_module_ast           (pure ast.parse; zero module import/exec)
         └──► measure_baseline_coverage   (pytest --cov JSON; exit-5 static zero-test baseline)
                └──► gather_skill_context (SkillLoader + SkillScopedRegistry for unit-test-generation)
                       └──► generate_tests (group-chunked LLM generation or bounded repair)
                              └──► static_assertion_check (AST + dataflow anti-cheating gate)
                                     ├── failed & retries < max_retries ──► generate_tests
                                     ├── failed & exhausted ──────────────► verify_coverage_and_invariance (invalid_tests)
                                     └── passed ──► apply_tests_scoped (tests/test_<module>_generated.py only)
                                                      └──► run_generated_tests (generated + full-suite coverage)
                                                             └──► triage_or_repair
                                                                    ├── genuine_source_bug ──► verify_coverage_and_invariance (bug_detected)
                                                                    ├── wrong_test / exit-5 & retries left ──► generate_tests
                                                                    └── completed / threshold / inconclusive ──► verify_coverage_and_invariance ──► finalize
```

### Key Modules (`backend/src/agent_system/subagents/test_generation_agent/`)

| File | Responsibility |
|---|---|
| `contracts.py` | Strict Pydantic v2 contracts (`TestGenerationRequest`, `ModuleASTAnalysis`, `AssertionCheckResult`, `CoverageSnapshot`, `CoverageComparison`, `BugReport`, `TestGenerationReport`, etc.) |
| `ast_analyzer.py` | Pure-AST Python module inspector (`ast.parse` only), extracting signatures, decorators, exception handlers, I/O/collaborator candidates, docstrings, existing tests, and symbol groups |
| `assertion_checker.py` | Static AST + dataflow assertion quality checker enforcing real target-tied assertions and blocking tautologies, skips, exits, swallowed exceptions, target shadowing/monkeypatching, and trivial passes |
| `write_guard.py` | Scoped `apply_patch` wrapper restricting writes exclusively to `tests/test_<module>_generated.py`, blocking symlink/junction escapes and preexisting-test collisions, plus SHA-256 `WorkspaceSnapshot` invariance verifier and UUID-separated audit log |
| `runtime.py` | Sandboxed `run_tests` driver computing before/after `pytest-cov` statement coverage deltas on a comparable target module (with exit-5 static zero-test baseline fallback and post-gen zero-test rejection) |
| `skill_executor.py` | Loads and pins `skills/unit-test-generation/SKILL.md` via `SkillLoader` under `agent_role="test_generation_agent"` (`SkillScopedRegistry` enforcement), emitting `skill_start`/`skill_end` trace events and safely extracting repo specs/docs |
| `prompts.py` & `renderer.py` | Delimiter-neutralized (`<source_code trust="untrusted_data">`, etc.) prompt builders with canary/secret redaction and markdown summary rendering |
| `bug_classifier.py` | Oracle-grounded failure classifier (`genuine_source_bug` vs `wrong_test` vs `inconclusive`) built strictly from independent specifications, module/symbol docstrings, and preexisting non-generated tests |
| `offline_llm.py` | Zero-hardcoding generic AST/spec-driven `OfflineTestGenerationLLM` for `LLM_PROVIDER=fake` |
| `agent.py` | `TestGenerationAgent` LangGraph pipeline & `generate_unit_tests(request)` entry point |
| `__main__.py` | Standalone module CLI (`python -m agent_system.subagents.test_generation_agent`) |

---

## 2. Usage & Clean-Install Commands

### Clean Environment Setup
```bash
cd backend
uv sync --frozen
```

### Python API & Orchestrator Adapter
```python
from agent_system.interfaces.adapter import call_test_generation
from agent_system.subagents.test_generation_agent import (
    TestGenerationRequest,
    generate_unit_tests,
)

req = TestGenerationRequest(
    repo_path="path/to/repo",
    target_file="pkg/module.py",      # or dotted_module="pkg.module"
    specification="Optional inline spec or SPEC.md",
    min_coverage_delta=20.0,
    max_retries=2,
)
report = generate_unit_tests(req)     # direct entry point
# or via the interface adapter: call_test_generation(req)
```

### Main CLI (`issue-agent --generate-tests`) & Standalone CLI
```bash
# Via main issue-agent CLI (from backend/)
LLM_PROVIDER=fake uv run --frozen --no-sync issue-agent \
  --generate-tests -r path/to/repo --target pkg/module.py \
  --spec SPEC.md --min-coverage-delta 20 --json

# Standalone module CLI (from backend/)
LLM_PROVIDER=fake uv run --frozen --no-sync python -m agent_system.subagents.test_generation_agent \
  --repo-path path/to/repo --target pkg/module.py \
  --spec SPEC.md --out-dir /tmp/uc07-out --json
```

### HTTP REST Endpoint (`POST /api/test-generation`)
Start the server (`uv run --frozen --no-sync issue-agent-server`) and invoke:
```bash
curl -X POST http://127.0.0.1:8000/api/test-generation \
  -H "Content-Type: application/json" \
  -d '{
    "repo_path": "path/to/repo",
    "target_file": "pkg/module.py",
    "specification": "Optional spec text or SPEC.md",
    "min_coverage_delta": 20.0,
    "max_retries": 2
  }'
```

### Evaluation Harness (`UC-07` & `UC-01`)
```bash
cd backend
LLM_PROVIDER=fake uv run --frozen --no-sync python -m evals.runner --uc07 --output-dir /tmp/uc07-eval
LLM_PROVIDER=fake uv run --frozen --no-sync python -m evals.runner --output-dir /tmp/uc01-eval
```

---

## 3. Security, Anti-Cheating & Reliability Guarantees

- **Zero Target Code Execution During Analysis**: `ast_analyzer.py` inspects modules exclusively via `ast.parse`; target code runs only inside sandboxed `run_tests` subprocesses with timeout process-tree termination (`os.killpg` on POSIX, `CREATE_NEW_PROCESS_GROUP` + `taskkill /F /T /PID` on Windows).
- **Static AST + Dataflow Assertion Checker**: Every `test_*` function must contain at least one real `ast.Assert` (or `with pytest.raises(...)` context manager) whose checked expression traces via local dataflow to a target symbol call or observable side effect. Rejects empty bodies, `assert True`, tautologies (`1 == 1`, `res == res`, `or True`, `and False`), dead-branch assertions (`if False:`), `pytest.skip`/`xfail`/`exit`, `sys.exit`/`os._exit`, `isinstance(..., object)`, swallowed `except Exception`/`AssertionError`, `unittest.mock.patch`/monkeypatch/`setattr`/`delattr` on the target under test, and target symbol shadowing (module-level or nested).
- **Scoped Workspace Mutations & Invariance**: Generated tests are written strictly to `tests/test_<module>_generated.py` (collisions with preexisting files, path traversal, symlinks, and Windows junctions/`FILE_ATTRIBUTE_REPARSE_POINT` are blocked). Every source file, config file, and preexisting test file is SHA-256 verified before and after execution (`source_invariance.verified == True`). Audit logs use server-side UUID filenames inside confined `tempdir` roots rather than raw user `request_id`.
- **Comparable Coverage & Zero-Test Rejection**: Baseline and post-generation snapshots must match exact `measured_file` path, `source_sha256`, and `pytest_cov_json` denominator (or static statement count when baseline collects `exit_code == 5` with 0 tests). Post-generation exit-5 / 0-collected runs are strictly rejected (`invalid_tests` / `no_generated_tests_collected`) after exhausting retries.
- **Oracle-Grounded Defect Detection**: `bug_classifier.py` only emits `genuine_source_bug` + `BugReport` when an assertion failure contradicts an independent oracle entry (`specification`, `SPEC.md`, module/symbol docstring, or preexisting non-generated test); ungrounded failures trigger bounded repair or fail closed (`wrong_test` / `inconclusive`).
- **Prompt Injection & Secret Redaction**: Source code, specs, and tracebacks sit inside `<... trust="untrusted_data">` XML boundaries with closing-tag neutralization and regex canary/secret redaction across prompts, traces, `BugReport`s, and `TestGenerationReport`s.
- **Oracle Isolation in Evals**: Hidden ground-truth `expected` and `hidden_fix_files` metadata never enters LLM prompts; Verified by `_SpyOfflineLLM` in `tests/unit/test_uc07_evals.py`.

---

## 4. Known Limitations

1. **Dynamic Python Constructs**: Pure static `ast.parse` cannot resolve runtime `importlib.import_module`, dynamic `getattr` dispatch, metaclass-generated methods, or C-extension internals without explicit type annotations or docstrings.
2. **Mocking & Side-Effect Inference**: Without type hints or recognizable AST subscript/`.get()` patterns, complex third-party client protocols fall back to conservative structural assertions unless a real LLM (`LLM_PROVIDER!=fake`) provides domain fixtures.
3. **Oracle Availability**: When a target function lacks an independent specification (`specification` / `SPEC.md`), docstring contract, or preexisting test oracle, runtime assertion mismatches cannot be proven as source defects and classify conservatively as `wrong_test` or `inconclusive`.
4. **Windows Symlink Privilege**: Running host unit tests that themselves call `Path.symlink_to` (unrelated to UC-07) still requires Developer Mode or `SeCreateSymbolicLinkPrivilege` on Windows.

---

## 4A. Post-MVP Reliability & Evaluation Enhancements

- **Draft Merge Warnings**: When merging chunked test drafts across symbol groups, unparseable drafts are dropped individually with redacted parse warnings attached to `TestGenerationReport.warnings` instead of discarding valid sibling groups (`test_uc07_draft_merge.py`).
- **Low-Coverage Module Advisor** *(on `improve/uc07-coverage-suggestions`)*: Non-executing `suggest_low_coverage_modules` helper ranks up to 3 uncovered source modules from existing coverage reports while distinguishing `0.0%` coverage from `no_coverage_data`.
- **Opt-In AST Mutation Check (`enable_mutation_check=False` default)**: When enabled via request or `--enable-mutation`, `mutation.py` creates an isolated secondary `Workspace` copy, verifies baseline tests pass first, evaluates bounded single-site AST mutants (`max_mutants`, `mutant_timeout_seconds`, `mutation_total_timeout_seconds`), and reports `MutationSummary` using `mutation_score = killed / (killed + survived)` (`invalid`, `timeout`, and infra/collection `error` runs are excluded from the denominator and never counted as `killed`). Does not alter `TestGenerationReport.status` or modify the source repository.
- **Extended Offline Fixtures (`cases_uc07_extended.jsonl`, `--include-extended`)**: Two multi-branch Python utility fixtures (`UC07-EXT-01`, `UC07-EXT-02`) adapted offline with BSD-3-Clause attribution from `andialbrecht/sqlparse` commit `09dbe1eec31ed1b3cd05366748865f11ba427d32`. These deterministic fixtures supplement the 5 core cases without network cloning and do not claim exhaustive coverage across arbitrary third-party repositories.

---

## 5. Verification & Evaluation Results (HEAD `0300841`)

Verification executed on branch `feature/uc07-unit-test-generation` commit `0300841` with `LLM_PROVIDER=fake`:

### UC-07 Five Mandatory Scenarios (`python -m evals.runner --uc07`)

| Case ID | Scenario | Expected Status | Actual Status | Generated Tests | Cov Before | Cov After | Delta | Oracle Fix | Result |
|---|---|---|---|---:|---:|---:|---:|---|:---:|
| `UC07-01` | `pure_functions` (`pricing/discounts.py`) | `completed` | `completed` | 40 | 13.5% | 86.5% | **+73.1 pp** | — | **PASS** |
| `UC07-02` | `exception_handling` (`validators/account_rules.py`) | `completed` | `completed` | 11 | 13.0% | 47.8% | **+34.8 pp** | — | **PASS** |
| `UC07-03` | `io_mocking` (`integrations/weather_client.py`) | `completed` | `completed` | 20 | 13.9% | 69.6% | **+55.7 pp** | — | **PASS** |
| `UC07-04` | `seeded_bug` (`ledger/settlement.py`) | `bug_detected` | `bug_detected` | 54 | 14.8% | 95.1% | **+80.3 pp** | **PASS** | **PASS** |
| `UC07-05` | `large_module` (`inventory/warehouse_engine.py`, 2 groups) | `completed` | `completed` | 75 | 14.4% | 83.3% | **+69.0 pp** | — | **PASS** |

- **Summary**: **5 / 5 PASSED (`all_passed=True`)**, every scenario exceeded `+20.0 pp` delta with `invariance_verified=True`.

### Test Suites & Regression Matrix vs Pre-T12 Windows Baseline

| Check | Command | Result on `0300841` | Notes |
|---|---|---:|---|
| **UC-07 Unit + Integration Suite** | `pytest tests/unit/test_uc07_*.py tests/integration/test_uc07_test_generation_e2e.py -q` | **107 passed, 0 failed** | Covers AST analyzer, checker, write guards, runtime/coverage, Windows process-tree timeout, evals, CLI/HTTP/orch E2E |
| **UC-01 Offline Eval Suite** | `python -m evals.runner` | **14 / 14 passed** | Type Accuracy: **11 / 11 (100.0%)** |
| **T03 + T04 + CLI + Server Regressions** | `pytest tests/unit/test_skills_framework.py tests/integration/test_skills_consumer_e2e.py tests/unit/test_run_tests.py tests/unit/test_apply_patch.py tests/unit/test_cli.py tests/unit/test_server.py -k "not test_http_favicon_endpoint" -q` | **280 passed, 1 deselected** | `test_http_favicon_endpoint` is a preexisting frontend `dist/` 404 failure present in baseline |
| **Full Backend Suite vs Baseline** | `pytest --ignore=tests/test_issue_bank.py -q` | **946 passed, 1 skipped, 13 failed** | Baseline was `838 passed, 1 skipped, 14 failed`. **0 new regressions**, `+107` new UC-07 passes, and `1` baseline failure (`test_hanging_test_times_out_and_is_killed`) fixed via cross-platform process-tree kill. Remaining `13` failures are preexisting Windows symlink (`WinError 1314`, 8), POSIX shell command (`test_run_command.py`, 2), `test_checkpointer.py` (2), and `test_http_favicon_endpoint` (1). |

### Independent Diff Review (`Agent E`)

Two independent read-only review passes checked all changes from `origin/feature/skills-framework..HEAD`:
- Resolved all P1/P2/P3 findings: `setattr`/`delattr` & dynamic `patch` blocking, module/nested target alias shadowing, `AssertionError` swallow check, `or True`/`and False` tautologies, dead-branch `if False:` exclusion, post-generation exit-5 zero-collected rejection + retry state handoff (`repair_trigger`/`repair_errors`), per-test oracle protection in `_repair_tests` & float-tolerant oracle matching, Python 3.11+ `os.lstat` reparse-point checks, removal of remaining `isinstance(..., object)`, and CLI `--out-dir` gating on `completed`/`bug_detected`.
- Final reviewer confirmation on commit `0300841`: **0 P0, 0 P1, 0 P2 remaining**.
