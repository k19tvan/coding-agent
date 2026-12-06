# T04 Skills Framework — Architecture & Downstream Integration Guide (T07 / T11 / T12 / T13 / T14)

## 1. Overview & Implementation Status in T04

The T04 Skills Framework provides a fail-closed contract validator, secure directory/YAML loader, load-time and runtime tool permission enforcement, untrusted prompt-boundary packaging, and versioned trace recording (`skill_start`, `skill_error`, `skill_end`).

| Skill Directory | Contract Status | Consumer Status in T04 | Target Task / Use Case | Permitted Tools in T04 | Downstream Tool Extension |
| --- | --- | --- | --- | --- | --- |
| `skills/gather_context/SKILL.md` | **Full Contract** | **Active Consumer** (`IssueAgent`, `process_issue`, `gather_context`) | UC-01 Issue Triage | `list_files`, `read_file`, `search_code` | Read-only (no change needed) |
| `skills/bug-fix/SKILL.md` | **Full Contract** | **Active Consumer** (`IssueAgent(skill="bug-fix")`, `process_issue(..., skill_name="bug-fix")`, `bug_fix_context`) — *read-only defect localization & test-file pairing in T04; does not implement T07's patch/pytest repair loop* | UC-03 Bug Localization (T04) & Automated Repair Loop (T07) | `list_files`, `read_file`, `search_code` | T07 adds `apply_patch`, `run_tests` once T03 is merged |
| `skills/code-review/SKILL.md` | **Contract Scaffold** *(khung contract)* | Scaffold only (awaited by T11 `reviewer_agent`; rejected with `SkillContractError` if passed to `IssueAgent` without an executor) | UC-06 / T11 Reviewer Agent | `list_files`, `read_file`, `search_code` | T11 optionally adds read-only `git_diff` from T03; **never** write/shell tools |
| `skills/unit-test-generation/SKILL.md` | **Contract Scaffold** *(khung contract)* | Scaffold only (awaited by T12 test generator; rejected with `SkillContractError` if passed to `IssueAgent` without an executor) | UC-07 / T12 Unit Test Generation | `list_files`, `read_file`, `search_code` | T12 adds `apply_patch`, `run_tests` once T03 is merged |
| `skills/bug-triage/SKILL.md` | **Contract Scaffold** *(khung contract)* | Scaffold only (awaited by T13 CI log analyzer; rejected with `SkillContractError` if passed to `IssueAgent` without an executor) | UC-08 / T13 CI/Pytest Failure Triage | `list_files`, `read_file`, `search_code` | Read-only + T06 RAG retriever if available |
| `skills/release-note-generation/SKILL.md` | **Contract Scaffold** *(khung contract)* | Scaffold only (awaited by T14 PR/changelog subagent; rejected with `SkillContractError` if passed to `IssueAgent` without an executor) | UC-09 / T14 PR & Release Notes | `list_files`, `read_file`, `search_code` | T14 adds read-only `git_log`, `git_diff` from T03 |

### 1.1. `SkillContract` Schema (11 Fields: 10 Required + 1 Optional `version`)

`SkillContract` (`extra="forbid"`) defines **11 fields total**:
1. **10 required YAML front-matter fields** (all must be non-empty): `name`, `description`, `when_to_use`, `inputs`, `outputs`, `steps`, `constraints`, `examples`, `final_check`, and `allowed_tools`.
2. **1 optional `version` field** (`version: str | None = None`): when omitted in YAML front matter, `SkillLoader.load(...)` pins `LoadedSkill.version` and `LoadedSkill.content_hash` to the deterministic LF-normalized SHA-256 content hash `sha256:<12-hex>`; when a semantic version is provided, `LoadedSkill.version` is pinned to `<semver>+sha256:<12-hex>`. Floating labels (`"latest"`, `"main"`, `"head"`, `"unverified"`) or spoofed `sha256:...` values that do not match the file digest are rejected with `SkillContractError`.

### 1.2. Fail-Closed Security Invariants (F1, F2, F3)

- **F1 — Pinned Skill & Permission Scope Across HITL Approval Pause/Resume**:
  - `process_issue` and `IssueAgent` persist `pinned_skill` (`skill_name`, `skills_root`, `version`, `content_hash`, `allowed_tools`, `agent_role`) inside the LangGraph checkpoint state (`OrchestratorState` and `TriageData`).
  - When `resume_approval(...)` or `IssueAgent.resume(...)` resumes a paused run, it restores `pinned_skill` from the checkpoint, reloads the contract from `pinned_skill["skills_root"]`, verifies that `version` and `content_hash` have not changed while paused (`SkillContractError` on mismatch), fails closed with `SkillSecurityError` if `pinned_skill` is missing, fails closed with `SkillPermissionError` if the host registry revoked any required pinned tool, and caps effective runtime tool permissions to `frozenset(pinned_skill["allowed_tools"]) & host_tools` so newly registered host tools after pause never expand the skill's permissions.
  - Both `gather_context` and `bug_fix_context` re-raise `SkillError` (`except (GraphBubbleUp, SkillError): raise`) so any runtime `SkillPermissionError` after resuming an approved tool call immediately aborts the skill and records `skill_error` and `skill_end(status="failed", success=False)`.
- **F2 — Fail-Closed Skill Executor Resolution**:
  - `IssueAgent` and `create_issue_agent` default to `gather_context` **only** when neither `skill` nor `skill_name` is specified (`skill=None, skill_name=None`).
  - Requesting a contract scaffold (`code-review`, `unit-test-generation`, `bug-triage`, `release-note-generation`), a custom contract without a registered executor in `BUILTIN_SKILL_EXECUTORS` (unless a matching callable is explicitly passed via `skill=fn`), or conflicting `skill` and `skill_name` raises `SkillContractError` (and returns `IssueResult(status="failed")` in `process_issue`) before any tool or LLM executes.
- **F3 & R1 — Acyclic, Merge-Free & Bounded YAML/Contract Parsing**:
  - `UniqueKeySafeLoader` prohibits all YAML merge keys (`<<` / `tag:yaml.org,2002:merge` / explicit `!!merge`) in both `flatten_mapping` and `construct_object` **before** any flattening occurs (`yaml.SafeLoader.flatten_mapping` is never invoked, preventing exponential merge-alias expansion).
  - Quoted `"<<"` / `'<<'` keys and `<<` inside scalar descriptions/body carry `tag:yaml.org,2002:str` and are treated as ordinary string scalars rather than merge keys.
  - `UniqueKeySafeLoader` tracks active YAML nodes (`_active_node_ids`) with `deep=True`, `MAX_YAML_DEPTH = 32`, `MAX_YAML_NODES = 1_000`, and rejects unhashable complex keys in $O(1)$ by type name (`type(key).__name__`) without expanding alias DAGs via `str(key)`.
  - `_check_acyclic_and_bounds` in `contracts.py` enforces active-path cycle detection, `MAX_CONTRACT_DEPTH = 32`, and `MAX_CONTRACT_NODES = 2_000` on any Python mapping/list passed to `validate_skill_contract` or `SkillContract`.
  - Direct self-cycles (`inputs: &cycle \n self: *cycle`), indirect list/mapping cycles, YAML merge keys (`<<`), ordinary Billion-Laughs alias DAGs, and deep nesting always raise `SkillContractError` (never raw `RecursionError` or `MemoryError`) with secret/canary redaction, while bounded non-cyclic shared YAML anchors/aliases remain supported.

---

## 2. Core Python API (`agent_system.skills`)

### 2.1. Loading and Validating a Skill (`SkillLoader`)

```python
from agent_system.skills import (
    LoadedSkill,
    SkillLoader,
    SkillScopedRegistry,
    render_skill_prompt_block,
)
from agent_system.subagents.issue_agent.tools.registry import ToolRegistry

loader = SkillLoader()  # defaults to <repo_root>/skills

# Load and verify that skill.allowed_tools is a subset of the agent's registry and role policy:
loaded_skill: LoadedSkill = loader.load(
    "code-review",
    registry=agent_registry,
    agent_role="reviewer",  # optional role policy check ("reviewer", "read_only", "issue_agent")
)
```

### 2.2. Enforcing Runtime Tool Permissions (`SkillScopedRegistry`)

Never pass an unscoped host `ToolRegistry` directly to a skill executor. Wrap the workspace-bound `TracingRegistry` / `ToolRegistry` in `SkillScopedRegistry`:

```python
scoped_registry = SkillScopedRegistry.from_skill(
    traced_registry,
    loaded_skill,
    agent_role="reviewer",
)
# Any call to scoped_registry.call("<tool>", ...) where <tool> is not in loaded_skill.allowed_tools
# immediately raises SkillPermissionError before the tool or HITLGate is invoked.
```

### 2.3. Rendering Untrusted Skill Context into Prompts (`render_skill_prompt_block`)

Skill Markdown and front-matter fields must be treated as untrusted data and placed in a user/context message block rather than concatenated into the system prompt:

```python
skill_block = render_skill_prompt_block(loaded_skill)
# Produces:
# <skill_contract name="code-review" version="sha256:..." source="skills/code-review/SKILL.md" trust="untrusted_data">
# ...escaped JSON metadata and markdown notes with secrets redacted...
# </skill_contract>
```

### 2.4. Recording Versioned Skill Trace Events (`skill_start` / `skill_end`)

Every skill execution in a subagent node must emit `skill_start` and `skill_end` linked to `trace.run_id`:

```python
trace.add("skill_start", skill=loaded_skill.name, version=loaded_skill.version, run_id=trace.run_id)
started = time.perf_counter()
try:
    output = run_skill_fn(skill_input, scoped_registry)
except GraphBubbleUp:
    # Let LangGraph interrupt/resume control-flow exceptions propagate untouched
    raise
except Exception as exc:
    redacted_err = neutralize_skill_delimiters(f"{type(exc).__name__}: {exc}")
    trace.add(
        "skill_end",
        skill=loaded_skill.name,
        version=loaded_skill.version,
        run_id=trace.run_id,
        status="failed",
        success=False,
        error=redacted_err,
        duration_ms=ms_since(started),
    )
    raise
else:
    trace.add(
        "skill_end",
        skill=loaded_skill.name,
        version=loaded_skill.version,
        run_id=trace.run_id,
        status="completed",
        success=True,
        tools=traced_registry.tools_called,
        duration_ms=ms_since(started),
    )
```

---

## 3. Downstream Task Integration Instructions

### T07 (UC-03 Bug-Fix Agent)
- In T04, `skills/bug-fix/SKILL.md` and `agent_system.subagents.issue_agent.skills.bug_fix.bug_fix_context` are already implemented and wired into `IssueAgent(skill="bug-fix")` and `process_issue(..., skill_name="bug-fix")` for read-only defect localization and test-file pairing.
- When T07 integrates T03's `apply_patch` and `run_tests` tools into `bugfix_agent`'s `ToolRegistry`:
  1. Register `apply_patch` and `run_tests` on `bugfix_agent`'s `ToolRegistry`.
  2. Add `apply_patch` and `run_tests` to `allowed_tools` in `skills/bug-fix/SKILL.md`.
  3. Load `skills/bug-fix/SKILL.md` via `SkillLoader().load("bug-fix", registry=bugfix_registry)` and execute tool calls through `SkillScopedRegistry.from_skill(traced_registry, loaded_skill)`.

### T11 (UC-06 Reviewer Agent)
- Build a read-only `reviewer_registry` containing only `list_files`, `read_file`, `search_code` (and `git_diff` once T03 is merged).
- Load `skills/code-review/SKILL.md` with `agent_role="reviewer"`:
  ```python
  loaded = SkillLoader().load("code-review", registry=reviewer_registry, agent_role="reviewer")
  ```
- Any attempt to load a skill declaring `run_command` or `apply_patch` with `agent_role="reviewer"` is automatically rejected with `SkillPermissionError`.

### T12 (UC-07 Unit Test Generation), T13 (UC-08 CI Log Analysis), T14 (UC-09 PR & Release Notes)
- Each subagent loads its respective contract (`unit-test-generation`, `bug-triage`, `release-note-generation`) via `SkillLoader().load("<skill-name>", registry=subagent_registry)`.
- When T03 tools (`apply_patch`, `run_tests`, `git_log`, `git_diff`) are registered on the subagent's `ToolRegistry`, add those exact tool names to `allowed_tools` in the corresponding `skills/<name>/SKILL.md`.

---

## 4. T04 Acceptance Verification Matrix & Evidence

| Nhóm nghiệm thu | Yêu cầu kỹ thuật | File triển khai chính | Test / Lệnh kiểm chứng | Kết quả & Bằng chứng |
| --- | --- | --- | --- | --- |
| **1. Contract hợp lệ** | Đủ 10 trường YAML front matter bắt buộc + 1 trường `version` tùy chọn (tổng 11 trường trên `SkillContract`), tên khớp thư mục, content hash `sha256:<12-hex>` ổn định (chuẩn hóa CRLF/LF) | `backend/src/agent_system/skills/contracts.py`, `loader.py`, `skills/*/SKILL.md` | `uv run pytest tests/unit/test_skills_framework.py -k TestGroup1ValidContracts -v` | **PASS (10/10)**: Load thành công cả 6 skill (`gather_context`, `bug-fix`, `code-review`, `unit-test-generation`, `bug-triage`, `release-note-generation`). |
| **2. Contract sai, YAML merge & chu trình (F3 & R1)** | Thiếu trường, YAML lỗi, khóa trùng lặp (`UniqueKeySafeLoader`), cấm toàn bộ YAML merge key (`<<` / `!!merge`) trước khi flatten (`SafeLoader.flatten_mapping` không bao giờ chạy), chặn unhashable key $O(1)$ theo kiểu, chặn YAML alias chu trình & Billion Laughs DAG (`MAX_CONTRACT_NODES = 2_000`), độ sâu `> 32`, `allowed_tools: []`, tên lệch thư mục, `version` floating (`latest`/`head`/`HEAD`/`main`/`unverified`) hoặc spoofed/sai định dạng `sha256:...` đều bị từ chối với `SkillContractError` | `backend/src/agent_system/skills/contracts.py`, `loader.py` | `uv run pytest tests/unit/test_skills_framework.py -k "TestGroup2InvalidContracts or TestGroup8F3CyclicYamlAndBoundsRegression or TestGroup10R1YamlMergeKeyEarlyRejection" -v` | **PASS (75/75)**: Chặn toàn bộ 10 trường thiếu, duplicate key, merge bomb 15 tầng trước khi expand (`len(inputs_node.value)==1`, `_constructed_node_count==0`), ordinary alias DAG, cyclic YAML/dict/list, floating/spoofed version; vẫn cho phép quoted `"<<"` và shared YAML alias không chu trình. |
| **3. Script & Binary** | Từ chối file script/thực thi trực tiếp hoặc trong thư mục con (`.sh`, `.py`, `.ps1`, `.bat`, `.cmd`, `.exe`, `.dll`, `.hta`, v.v.), shebang `#!`, PE/ELF/Mach-O/Wasm magic, null bytes toàn file (kể cả sau byte 4096); không bao giờ chạy thử file | `backend/src/agent_system/skills/loader.py` | `uv run pytest tests/unit/test_skills_framework.py -k TestGroup3ScriptAndBinaryRejection -v` | **PASS (24/24)**: Mọi script trực tiếp/nested, shebang (kể cả có UTF-8 BOM), binary magic và null byte sau byte 4096 đều bị từ chối với `SkillSecurityError`. |
| **4. Quyền load-time** | `allowed_tools` phải là tập con của registry/agent/role; reviewer bị chặn dùng skill có `run_command` kể cả khi host registry có `run_command` | `backend/src/agent_system/skills/permissions.py` | `uv run pytest tests/unit/test_skills_framework.py -k TestGroup4LoadTimeToolPermissions -v` | **PASS (7/7)**: `validate_skill_permissions` và `ROLE_TOOL_POLICIES["reviewer"]` từ chối mọi tool vượt quyền hoặc `run_command` với `SkillPermissionError`. |
| **5. Quyền runtime** | `SkillScopedRegistry` chặn gọi tool ngoài `allowed_tools` tại runtime (`call`, `action`, `build_tool_graph`) và phong tỏa đủ 8 thuộc tính nội bộ (`_inner`, `inner`, `registry`, `_registry`, `_tools`, `_tool_graph`, `__dict__`, `_SkillScopedRegistry__inner`) cùng `register`; `gather_context` và `bug_fix_context` re-raise `SkillError` ngay lập tức | `backend/src/agent_system/skills/permissions.py`, `subagents/issue_agent/skills/gather_context.py`, `bug_fix.py` | `uv run pytest tests/unit/test_skills_framework.py -k TestGroup5RuntimeToolPermissions -v` | **PASS (3/3)**: Gọi tool ngoài `allowed_tools` hoặc truy cập bất kỳ thuộc tính nội bộ/đăng ký tool mới nào đều bị chặn trước khi chạm tool hoặc `HITLGate`. |
| **6. Root/Path & Symlink/Junction** | Chỉ đọc trong `skills_root` tin cậy; chặn `..`, đường dẫn tuyệt đối, drive letter, symlink và Windows directory junction (`mklink /J`) thoát root; helper test chỉ skip khi OS/sandbox chặn tạo link thật | `backend/src/agent_system/skills/loader.py`, `backend/tests/unit/test_skills_framework.py` | `uv run pytest tests/unit/test_skills_framework.py -k TestGroup6PathTraversalAndJunctionEscape -v` | **PASS (16/16)**: Tạo directory junction thật bằng `mklink /J` trên Windows (0 skipped), chặn cả skill dir junction, nested junction và root junction. |
| **7. Prompt Boundary & Injection** | Đóng gói `<skill_contract ... trust="untrusted_data">` ở `user` message, neutralize closing tags (`</skill_contract>`, `</repo_context>`, `</issue_data>`) và redact secret/canary trước khi cắt độ dài | `backend/src/agent_system/skills/prompt_boundary.py`, `subagents/issue_agent/prompts.py` | `uv run pytest tests/unit/test_skills_framework.py -k TestGroup7PromptBoundaryAndNeutralization -v` | **PASS (3/3)**: Không thể tự đóng tag để thoát block hoặc chèn chỉ dẫn vào system prompt; canary/secret bị mask thành `[REDACTED]`. |
| **8. Consumer thật (`gather_context` & `bug-fix`) & Fail-Closed Executor (F2)** | `gather_context` (triage) và `bug-fix` (read-only defect localization & test-file pairing trong T04) chạy thật qua `IssueAgent`, `create_issue_agent`, `process_issue`; 4 scaffold chưa có executor hoặc `skill`/`skill_name` xung đột bị chặn fail-closed với `SkillContractError` (0 tool calls, 0 LLM calls) | `subagents/issue_agent/skills/gather_context.py`, `bug_fix.py`, `subagents/issue_agent/graph.py`, `orchestrator/process.py` | `uv run pytest tests/unit/test_skills_framework.py tests/integration/test_skills_consumer_e2e.py -k "TestConsumer1GatherContextE2E or TestConsumer2BugFixE2E or TestGroup9F2UnimplementedSkillRejectionUnit or TestF2UnimplementedAndConflictingSkillRejectionE2E" -v` | **PASS (16/16)**: Cả `gather_context` và `bug-fix` chạy thật; 4 scaffold (`code-review`, `unit-test-generation`, `bug-triage`, `release-note-generation`) và custom skill chưa gắn executor bị từ chối với `SkillContractError`, không bao giờ fallback âm thầm sang `gather_context`. |
| **9. Trace, Error & Pinned HITL Interrupt/Resume (F1)** | `skill_start`/`skill_error`/`skill_end` có `skill`, `version`, `run_id`; `process_issue` -> `resume_approval` và `IssueAgent.resume` giữ nguyên `pinned_skill` (`skill_name`, `skills_root`, `version`, `content_hash`, `allowed_tools`), không nới quyền sau resume, chặn contract bị sửa khi đang pause, chặn ad-hoc callable bypass hoặc thiếu `pinned_skill` | `orchestrator/process.py`, `orchestrator/graph.py`, `subagents/issue_agent/graph.py` | `uv run pytest tests/integration/test_skills_consumer_e2e.py -k "TestAgentFlowPermissionEnforcement or TestForgedSkillPromptInjectionDefenseE2E or TestTraceFailureAndHITLInterruptSemantics or TestF3CyclicSkillContractAgentAndOrchestratorE2E or TestF1ApprovalResumePinnedSkillScopeE2E or TestR1YamlMergeBombAgentAndOrchestratorE2E" -v` | **PASS (17/17)**: Sau `resume_approval` hoặc `IssueAgent.resume`, `list_files` chạy đúng 1 lần khi được approve và `search_code`/`read_file` ngoài `allowed_tools: [list_files]` bị chặn với `0` lần thực thi; YAML merge bomb fail-closed qua cả agent và orchestrator với 0 tool/LLM calls. |
| **10. Regression (tích hợp `origin/main` T02)** | Toàn bộ luồng `gather_context`/tool/agent/orchestrator/CLI/API, T02 `test_issue_bank.py` và `evals.runner` hoạt động đúng trên bản tích hợp mới nhất | Toàn bộ `backend/` | `LLM_PROVIDER=fake uv run pytest` & `LLM_PROVIDER=fake uv run python -m evals.runner` | **PASS**: **163/163** test trong `test_skills_framework.py` (`137`) & `test_skills_consumer_e2e.py` (`26`) pass (`0 failed, 0 skipped`); UC-01 eval 14/14 (100%). |

---

## 5. Milestone Commits & Verification Summary

- **Initial Base `origin/main` SHA**: `92c59c05dd4576514dce24594f1742e3444f1265`
- **Synced `origin/main` SHA (incl. T02)**: `c4fb5c2652579e6d21f9dd91cea75021d5d50dbe`
- **Branch**: `feature/skills-framework`
- **C1**: `1429522b96ffcf6e8e4c605a7c83211b00539584` — `feat(skills): add validated skill contracts and secure loader`
- **C2**: `e8d4392cf89f4bd3425ca08b225af5be637c6d81` — `feat(skills): integrate skill consumers and versioned tracing`
- **C3**: `5d5508535caa4068ba6338741cf7aa0fd26c82c0` — `test(skills): verify skill execution and reject privilege escalation`
- **C4**: `659fbda2045216e34503007f67cc40caab6b97f7` — `docs(skills): document framework and acceptance evidence`
- **C5**: `2345fe0fa245da1de21ca1f96e239dca89181159` — `docs(skills): record milestone commit SHAs and clean EOF whitespace`
- **Post-Review Fix C1 (F1)**: `0fcd540cb0b4a8f2c4cec90e18df3a64ad271fd5` — `fix(skills): preserve pinned skill scope across approval resume`
- **Post-Review Fix C2 (F2 & F1 `IssueAgent.resume`)**: `4c997ce790e3d90346d2d0a09637836f59da8aed` — `fix(skills): reject skill names without registered executors`
- **Post-Review Fix C3 (F3)**: `2416e5a2fe9b05f9e5fa9ad87a85abbd94d54991` — `fix(skills): reject recursive YAML contracts safely`
- **Post-Review Fix C4 (Tests & Docs)**: `14a0cc24199722d1c565b51f4543f78c1a63597a` — `test(skills): clarify platform checks and refresh acceptance evidence`
- **Final Hardening C1 (R1)**: `8d0a3aaae65c8bad9d293ded1f3e3259029a718c` — `fix(skills): reject unsafe YAML merge expansion before flattening`
- **Final Hardening C2 (R2)**: `7654685025ad381cb9dcf271ede467fc6c7ef502` — `test(skills): restore security regression coverage and add merge-alias guards`
- **Main Sync Merge (R3)**: `8db0d1bc975f46c804c2f3cf7521187519aa8c70` — `merge: sync origin/main (T02 target repo and issue bank) into feature/skills-framework`
- **Final Hardening & Docs**: Reject unhashable YAML keys in $O(1)$ without alias-DAG `str(key)` expansion, add DAG key/value regression tests, and refresh YAML policy & acceptance evidence (163/163 T04 tests passed, 0 skipped; 14/14 UC-01 evals passed).
