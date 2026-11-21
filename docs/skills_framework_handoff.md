# T04 Skills Framework — Architecture & Downstream Integration Guide (T07 / T11 / T12 / T13 / T14)

## 1. Overview & Implementation Status in T04

The T04 Skills Framework provides a fail-closed contract validator, secure directory/YAML loader, load-time and runtime tool permission enforcement, untrusted prompt-boundary packaging, and versioned trace recording (`skill_start`, `skill_error`, `skill_end`).

| Skill Directory | Contract Status | Consumer Status in T04 | Target Task / Use Case | Permitted Tools in T04 | Downstream Tool Extension |
| --- | --- | --- | --- | --- | --- |
| `skills/gather_context/SKILL.md` | **Full Contract** | **Active Consumer** (`IssueAgent`, `process_issue`, `gather_context`) | UC-01 Issue Triage | `list_files`, `read_file`, `search_code` | Read-only (no change needed) |
| `skills/bug-fix/SKILL.md` | **Full Contract** | **Active Consumer** (`IssueAgent(skill="bug-fix")`, `process_issue(..., skill_name="bug-fix")`, `bug_fix_context`) | UC-03 Bug Localization (T04) & Automated Repair Loop (T07) | `list_files`, `read_file`, `search_code` | T07 adds `apply_patch`, `run_tests` once T03 is merged |
| `skills/code-review/SKILL.md` | **Contract Scaffold** *(khung contract)* | Scaffold only (awaited by T11 `reviewer_agent`) | UC-06 / T11 Reviewer Agent | `list_files`, `read_file`, `search_code` | T11 optionally adds read-only `git_diff` from T03; **never** write/shell tools |
| `skills/unit-test-generation/SKILL.md` | **Contract Scaffold** *(khung contract)* | Scaffold only (awaited by T12 test generator) | UC-07 / T12 Unit Test Generation | `list_files`, `read_file`, `search_code` | T12 adds `apply_patch`, `run_tests` once T03 is merged |
| `skills/bug-triage/SKILL.md` | **Contract Scaffold** *(khung contract)* | Scaffold only (awaited by T13 CI log analyzer) | UC-08 / T13 CI/Pytest Failure Triage | `list_files`, `read_file`, `search_code` | Read-only + T06 RAG retriever if available |
| `skills/release-note-generation/SKILL.md` | **Contract Scaffold** *(khung contract)* | Scaffold only (awaited by T14 PR/changelog subagent) | UC-09 / T14 PR & Release Notes | `list_files`, `read_file`, `search_code` | T14 adds read-only `git_log`, `git_diff` from T03 |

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
| **1. Contract hợp lệ** | Đủ 10 trường YAML front matter, tên khớp thư mục, content hash `sha256:<12-hex>` ổn định (chuẩn hóa CRLF/LF) | `backend/src/agent_system/skills/contracts.py`, `loader.py`, `skills/*/SKILL.md` | `uv run pytest tests/unit/test_skills_framework.py -k TestGroup1ValidContracts -v` | **PASS (10/10)**: Load thành công cả 6 skill (`gather_context`, `bug-fix`, `code-review`, `unit-test-generation`, `bug-triage`, `release-note-generation`). |
| **2. Contract sai** | Thiếu trường, YAML lỗi, khóa trùng lặp (`UniqueKeySafeLoader`), kiểu sai, `allowed_tools: []`, tên lệch thư mục, `version: "latest"` hoặc spoofed `sha256:...` đều bị từ chối | `backend/src/agent_system/skills/contracts.py`, `loader.py` | `uv run pytest tests/unit/test_skills_framework.py -k TestGroup2InvalidContracts -v` | **PASS (54/54)**: Chặn toàn bộ 10 trường thiếu, duplicate YAML key `allowed_tools`, floating/spoofed version và skill không tồn tại. |
| **3. Script & Binary** | Từ chối file script/thực thi trực tiếp hoặc trong thư mục con (`.sh`, `.py`, `.ps1`, `.bat`, `.cmd`, `.exe`, `.dll`, `.hta`, v.v.), shebang `#!`, PE/ELF/Mach-O/Wasm magic, null bytes toàn file; không bao giờ chạy thử file | `backend/src/agent_system/skills/loader.py` | `uv run pytest tests/unit/test_skills_framework.py -k TestGroup3ScriptAndBinaryRejection -v` | **PASS (23/23)**: Mọi script trực tiếp/nested, shebang (kể cả có UTF-8 BOM), binary magic và null byte sau byte 4096 đều bị từ chối với `SkillSecurityError`. |
| **4. Quyền load-time** | `allowed_tools` phải là tập con của registry/agent/role; reviewer bị chặn dùng skill có `run_command` kể cả khi host registry có `run_command` | `backend/src/agent_system/skills/permissions.py` | `uv run pytest tests/unit/test_skills_framework.py -k TestGroup4LoadTimeToolPermissions -v` | **PASS (7/7)**: `validate_skill_permissions` và `ROLE_TOOL_POLICIES["reviewer"]` từ chối mọi tool vượt quyền hoặc `run_command` với `SkillPermissionError`. |
| **5. Quyền runtime** | `SkillScopedRegistry` chặn gọi tool ngoài `allowed_tools` tại runtime (`call`, `action`, `build_tool_graph`) và phong tỏa `_inner`, `_tools`, `register` | `backend/src/agent_system/skills/permissions.py` | `uv run pytest tests/unit/test_skills_framework.py -k TestGroup5RuntimeToolPermissions -v` | **PASS (3/3)**: Gọi tool ngoài `allowed_tools` hoặc truy cập `_inner`/`_tools`/`register` bị chặn trước khi chạm tool hoặc `HITLGate`. |
| **6. Root/Path & Symlink/Junction** | Chỉ đọc trong `skills_root` tin cậy; chặn `..`, đường dẫn tuyệt đối, drive letter, symlink và Windows directory junction (`mklink /J`) thoát root | `backend/src/agent_system/skills/loader.py` | `uv run pytest tests/unit/test_skills_framework.py -k TestGroup6PathTraversalAndJunctionEscape -v` | **PASS (16/16)**: Tạo directory junction thật bằng `mklink /J` trên Windows (0 skipped), chặn cả skill dir junction, nested junction và root junction. |
| **7. Prompt Boundary & Injection** | Đóng gói `<skill_contract ... trust="untrusted_data">` ở `user` message, neutralize closing tags (`</skill_contract>`, `</repo_context>`, `</issue_data>`) và redact secret/canary trước khi cắt độ dài | `backend/src/agent_system/skills/prompt_boundary.py`, `subagents/issue_agent/prompts.py` | `uv run pytest tests/unit/test_skills_framework.py -k TestGroup7PromptBoundaryAndNeutralization -v` | **PASS (3/3)**: Không thể tự đóng tag để thoát block hoặc chèn chỉ dẫn vào system prompt; canary/secret bị mask thành `[REDACTED]`. |
| **8. Consumer thật (`gather_context` & `bug-fix`)** | Ít nhất 2 skill đầy đủ contract được agent dùng thật qua `IssueAgent`, `create_issue_agent`, `process_issue` | `subagents/issue_agent/skills/gather_context.py`, `bug_fix.py`, `subagents/issue_agent/graph.py`, `orchestrator/process.py` | `uv run pytest tests/integration/test_skills_consumer_e2e.py -k "TestConsumer1GatherContextE2E or TestConsumer2BugFixE2E" -v` | **PASS (4/4)**: Cả `gather_context` và `bug-fix` load contract thật, gọi tool thật qua `SkillScopedRegistry`, chèn `<skill_contract>` vào prompt và trả `IssueResult` + trace khớp `version`. |
| **9. Trace, Error & HITL Interrupt/Resume** | `skill_start`/`skill_end` có `skill`, `version`, `run_id`; lỗi phản ánh `status="failed"`, `success=False` và redact secret; `GraphBubbleUp` interrupt/resume hoạt động nguyên vẹn | `subagents/issue_agent/graph.py`, `skills/permissions.py` | `uv run pytest tests/integration/test_skills_consumer_e2e.py -k "TestAgentFlowPermissionEnforcement or TestForgedSkillPromptInjectionDefenseE2E or TestTraceFailureAndHITLInterruptSemantics" -v` | **PASS (5/5)**: Trace giữ nguyên khi `SkillError` xảy ra, không phát thành công giả khi lỗi, không lộ canary, và HITL pause/resume chạy đúng. |
| **10. Regression** | Toàn bộ luồng `gather_context`/tool/agent/orchestrator/CLI/API và `evals.runner` hiện có hoạt động đúng baseline | Toàn bộ `backend/` | `LLM_PROVIDER=fake uv run pytest` & `LLM_PROVIDER=fake uv run python -m evals.runner` | **PASS**: 123/123 test mới pass; 714/724 tổng test pass (9 lỗi baseline môi trường/cũ trên `origin/main`, 0 regression mới); UC-01 eval 14/14 (100%). |

---

## 5. Milestone Commits & Verification Summary

- **Base `origin/main` SHA**: `92c59c05dd4576514dce24594f1742e3444f1265`
- **Branch**: `feature/skills-framework`
- **C1**: `1429522b96ffcf6e8e4c605a7c83211b00539584` — `feat(skills): add validated skill contracts and secure loader`
- **C2**: `e8d4392cf89f4bd3425ca08b225af5be637c6d81` — `feat(skills): integrate skill consumers and versioned tracing`
- **C3**: `5d5508535caa4068ba6338741cf7aa0fd26c82c0` — `test(skills): verify skill execution and reject privilege escalation`
- **C4**: `659fbda2045216e34503007f67cc40caab6b97f7` — `docs(skills): document framework and acceptance evidence`
