# Kết quả mới · bug-004

**Chưa đạt** · UI + test ẩn trên đúng diff.

- Luồng UI chưa kết thúc thành công: agent status=needs_user, stop=review_required. Patch qua test ẩn (nếu có) không thay thế bước bàn giao/duyệt còn thiếu.

## Nguyên văn phản hồi hiển thị trên UI

### Phản hồi 1

````text
ISSUE ANALYSIS
Loại: bug
Đề xuất: fix
17 steps (9 tools) · 10,163 tokens · $0.0000
skill:gather_context
list_files
search_code
read_file
Xem trong Session →
10s

Đã phân tích xong và phân loại issue là bug (P1), định tuyến sang nhánh fix (chế độ hiện tại chỉ phân tích, chưa tự động sửa mã nguồn). Chi tiết báo cáo bên dưới:

PHIẾU ISSUE — UC-01
Trạng thái	Loại (type)	Ưu tiên (priority)	Nhánh xử lý (route)
Completed	bug	P1	fix
1. Tóm tắt phân tích

Calling Case.get_cases() on a simple CASE expression (where an expression follows CASE before the first WHEN) or using sqlparse.format with reindent=True on such statements raises an IndexError: list index out of range. This occurs because the parser fails to handle the tokens between CASE and the first WHEN correctly in the get_cases implementation in sqlparse/sql.py.

Lý do ưu tiên (priority_reason): The issue reports an IndexError (crash) when using a core feature (CASE expression parsing and formatting), which affects the stability of the library.

2. Tệp ảnh hưởng (affected_files)
sqlparse/sql.py
sqlparse/filters/reindent.py
sqlparse/filters/aligned_indent.py
3. Bước tái hiện (reproduction_steps)
import sqlparse
stmt = sqlparse.parse("CASE status WHEN 1 THEN 'active' ELSE 'inactive' END")[0]
case_node = stmt.tokens[0]
print(case_node.get_cases(skip_ws=True))
4. Tiêu chí chấp nhận (acceptance_criteria)
case_node.get_cases(skip_ws=True) returns the parsed cases list without raising IndexError for simple CASE expressions.
sqlparse.format("SELECT CASE status WHEN 1 THEN 'a' ELSE 'b' END", reindent=True) completes without error.
Searched CASE expressions (CASE WHEN ...) continue to function correctly.
5. Thông tin còn thiếu (missing_info)

Không có thông tin cần bổ sung.

SOURCES
sqlparse/sql.py:L1
sqlparse/filters/reindent.py:L1
sqlparse/filters/aligned_indent.py:L1
03:49 PM
````


### Phản hồi 2

````text
BUGFIX_AGENT
Kết quả: review_required
Sửa 1 file
68 steps (43 tools) · 6,832 tokens · $0.0000
git_diff
run_tests
skill:bug-fix
list_files
Xem trong Session →
1 error
39s

Could not produce a verified fix (needs_user).

Root cause: The Case.get_cases() method in sqlparse/sql.py fails to initialize the ret list with an initial entry before processing tokens. When a simple CASE expression is used (e.g., CASE status WHEN ...), the first non-CASE token encountered is processed in CONDITION mode. Since ret is empty, ret[-1] raises an IndexError. The method should either initialize ret with a dummy entry or ensure the first WHEN or CASE token triggers the creation of the first entry in ret. However, for simple CASE, the expression following CASE is the condition, so ret should be initialized to handle tokens before the first WHEN.

Stopped because: review_required

Files changed: sqlparse/sql.py

diff
Copy
--- a/sqlparse/sql.py
+++ b/sqlparse/sql.py
@@ -610,6 +610,8 @@
 
             # Append token depending of the current mode
             if mode == CONDITION:
+                if not ret:
+                    ret.append(([], []))
                 ret[-1][0].append(token)
 
             elif mode == VALUE:
Cần người duyệt kiểm tra bản vá trước khi áp dụng.
sqlparse/sql.py:614 [index-bound] The code initializes ret with a tuple containing two empty lists ([], []) and then attempts to access ret[-1][0]. If ret is empty, ret[-1] will raise an IndexError. While the logic at line 613 attempts to prevent this by checking if not ret, the initialization ret.append(([], [])) only adds one element. If the loop continues and ret is no longer empty, ret[-1][0] is safe, but the logic for handling multiple modes or subsequent iterations depends heavily on how ret is managed elsewhere in the function.
BÁO CÁO PHÂN TÍCH CHI TIẾT
Trạng thái
Needs info
Bản vá đề xuất (Sandbox)

Cần người duyệt kiểm tra bản vá trước khi áp dụng.
- sqlparse/sql.py:614 [index-bound] The code initializes `ret` with a tuple containing two empty lists `([], [])` and then attempts to access `ret[-1][0]`. If `ret` is empty, `ret[-1]` will raise an `IndexError`. While the logic at line 613 attempts to prevent this by checking `if not ret`, the initialization `ret.append(([], []))` only adds one element. If the loop continues and `ret` is no longer empty, `ret[-1][0]` is safe, but the logic for handling multiple modes or subsequent iterations depends heavily on how `ret` is managed elsewhere in the function.

Trước / Sau
Unified Diff
sqlparse/sql.py
@@ -610,6 +610,8 @@
610
610
 
611
611
            # Append token depending of the current mode
612
612
            if mode == CONDITION:
613
+
                if not ret:
614
+
                    ret.append(([], []))
613
615
                ret[-1][0].append(token)
614
616
 
615
617
            elif mode == VALUE:
Review patch
Xem Trước / Sau trong Code Workspace →
SOURCES
sqlparse/sql.py:L1
03:50 PM
````

## Run và thao tác HTTP thực

````json
[
  {
    "at": "2026-12-16T15:49:15.362Z",
    "label": "chat",
    "request": {
      "kind": "chat",
      "body": {
        "content": "# `Case.get_cases()` and `sqlparse.format(..., reindent=True)` raise `IndexError` on simple `CASE <expr> WHEN ...` statements\n\n## Description\n\nSQL supports two forms of `CASE` expressions:\n1. Searched `CASE`: `CASE WHEN status = 1 THEN 'active' ELSE 'inactive' END`\n2. Simple `CASE`: `CASE status WHEN 1 THEN 'active' ELSE 'inactive' END` (where an expression immediately follows `CASE` before the first `WHEN`).\n\nCalling `get_cases()` on a parsed simple `CASE` expression (or formatting it with `sqlparse.format(..., reindent=True)` / `reindent_aligned=True`) crashes with `IndexError: list index out of range` when encountering tokens between `CASE` and the first `WHEN`.\n\n## Steps to Reproduce\n\n```python\nimport sqlparse\n\nstmt = sqlparse.parse(\"CASE status WHEN 1 THEN 'active' ELSE 'inactive' END\")[0]\ncase_node = stmt.tokens[0]\nprint(case_node.get_cases(skip_ws=True))\n```\n\n## Expected Behavior\n\n`case_node.get_cases(skip_ws=True)` should not raise `IndexError`; it should collect the initial expression before `WHEN` as the first entry in the returned list of `(condition, value)` tuples, and `sqlparse.format(\"SELECT CASE status WHEN 1 THEN 'a' ELSE 'b' END\", reindent=True)` should complete without crashing.\n\n## Actual Behavior\n\nRaises `IndexError: list index out of range` in `Case.get_cases()`.\n\n## Acceptance Criteria\n\n1. `sqlparse.parse(\"CASE status WHEN 1 THEN 'active' ELSE 'inactive' END\")[0].tokens[0].get_cases(skip_ws=True)` returns the parsed cases list without raising `IndexError`.\n2. `sqlparse.format(\"SELECT CASE status WHEN 1 THEN 'active' ELSE 'inactive' END FROM users\", reindent=True)` succeeds without error.\n3. Searched `CASE WHEN ... THEN ... END` expressions continue to work as expected.",
        "triage_only": true,
        "repo_path": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/fresh-review-workspaces/bug-004"
      },
      "session_id": "dcaf6b37aa78"
    },
    "response": {
      "run_id": "dd0900f7ce3946368f8a6401b161c852",
      "status": "running"
    }
  },
  {
    "at": "2026-12-16T15:49:28.203Z",
    "label": "sandbox",
    "request": {
      "kind": "chat",
      "body": {
        "content": "Có, hãy thực hiện nhánh xử lý được đề xuất trong phiếu issue.",
        "issue_action": {
          "message_id": "cf0292b8dec0",
          "decision": "approve"
        },
        "repo_path": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/fresh-review-workspaces/bug-004"
      },
      "session_id": "dcaf6b37aa78"
    },
    "response": {
      "run_id": "545dda327d1c4545be860365384f28b6",
      "status": "running"
    }
  }
]
````

## Kết quả chấm độc lập

````json
{
  "actual_model_calls": 4,
  "hidden_grading": {
    "resolved": true,
    "regressions": [],
    "tests_passed": 540,
    "tests_failed": 0,
    "issue_id": "bug-004",
    "type": "bug",
    "status": "resolved",
    "errors": 0,
    "skipped": 0,
    "xfailed": 2,
    "timed_out": false,
    "duration_seconds": 2.653,
    "integrity_violations": [],
    "candidate_import_verified": true,
    "pytest_exit_code": 0,
    "baseline_suite": {
      "total": 540,
      "passed": 538,
      "failed": 0,
      "errors": 0,
      "skipped": 0,
      "xfailed": 2,
      "missing_count": 0
    },
    "hidden_suite": {
      "total": 2,
      "passed": 2,
      "failed": 0,
      "errors": 0,
      "skipped": 0,
      "xfailed": 0,
      "expected_count": 2,
      "missing_count": 0,
      "missing_tests": [],
      "unexpected_skipped": [],
      "failures": []
    }
  },
  "agent_status": "needs_user",
  "stop_reason": "review_required",
  "changed_files": [
    "sqlparse/sql.py"
  ],
  "diff_present": true
}
````

## Các bước agent / file / test

Không coi lời model tự nhận là test pass; không apply diff vào repo gốc. Trace nguyên trạng: [chat-trace.json](chat-trace.json) · [sandbox-trace.json](sandbox-trace.json).

Thứ tự step: route → triage_only → subagent_request → request_received → skill_start → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → skill_end → validation → route → finish → subagent_result → run_summary → issue_action → subagent_request → specialist_start → bugfix_start → bugfix_step → tool_call → tool_result → tool_call → tool_result → bugfix_step_end → bugfix_step → skill_start → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → skill_end → bugfix_retrieval → bugfix_step_end → bugfix_step → bugfix_hypothesis → bugfix_step_end → bugfix_step → bugfix_candidate → tool_call → tool_result → bugfix_step_end → bugfix_step → tool_call → tool_result → tool_call → tool_result → bugfix_test → bugfix_step_end → bugfix_step → bugfix_step_end → tool_call → tool_result → bugfix_iteration → bugfix_finish → review_request → review_report → coder_revision → human_handoff → delivery_review → specialist_end → subagent_result → run_summary.

### Diff thực từ sandbox

````diff
--- a/sqlparse/sql.py
+++ b/sqlparse/sql.py
@@ -610,6 +610,8 @@
 
             # Append token depending of the current mode
             if mode == CONDITION:
+                if not ret:
+                    ret.append(([], []))
                 ret[-1][0].append(token)
 
             elif mode == VALUE:

````

### Chạy test ẩn riêng trên đúng diff UI

[hidden-grade.json](hidden-grade.json). Grader nhận fixture riêng + patch agent; không gửi test ẩn cho model, không gọi model lần hai.

````json
{
  "command": [
    "/workspace/uit/nhom-20/backend/.venv/bin/python",
    "-c",
    "import importlib.util, pathlib, sys; root = pathlib.Path(sys.argv[1]).resolve(); sys.path.insert(0, str(root)); spec = importlib.util.find_spec('sqlparse'); origin = pathlib.Path(spec.origin).resolve() if (spec and spec.origin) else None; print(str(origin) if origin else ''); sys.exit(0 if (origin and origin.is_relative_to(root / 'sqlparse')) else 2)",
    "/tmp/grade_bug-004_8709rgf_/candidate"
  ],
  "cwd": "/tmp/grade_bug-004_8709rgf_/candidate",
  "timeout": 15,
  "environment": {
    "PYTHONPATH": "/tmp/grade_bug-004_8709rgf_/candidate",
    "PYTHONDONTWRITEBYTECODE": "1",
    "PYTHONNOUSERSITE": "1"
  },
  "exit_code": 0,
  "timed_out": false,
  "elapsed": 0.021
}
````

````json
{
  "command": [
    "/workspace/uit/nhom-20/backend/.venv/bin/python",
    "-m",
    "pytest",
    "--rootdir=/tmp/grade_bug-004_8709rgf_/candidate",
    "-c",
    "/tmp/grade_bug-004_8709rgf_/candidate/pyproject.toml",
    "--import-mode=importlib",
    "tests",
    "hidden_tests",
    "--junitxml=/tmp/grade_bug-004_8709rgf_/junit.xml",
    "--basetemp=/tmp/grade_bug-004_8709rgf_/pytest_tmp",
    "-o",
    "cache_dir=/tmp/grade_bug-004_8709rgf_/pytest_cache",
    "-q"
  ],
  "cwd": "/tmp/grade_bug-004_8709rgf_/candidate",
  "timeout": 180,
  "environment": {
    "PYTHONPATH": "/tmp/grade_bug-004_8709rgf_/candidate",
    "PYTHONDONTWRITEBYTECODE": "1",
    "PYTHONNOUSERSITE": "1"
  },
  "exit_code": 0,
  "timed_out": false,
  "elapsed": 2.653
}
````

[01-chat.png](01-chat.png)

[02-result.png](02-result.png)

Nguồn lịch sử (không tính vào lượt mới): [testcase_bug-004](../../archive/20261216-before-rerun/usecase_03/testcase_bug-004).
