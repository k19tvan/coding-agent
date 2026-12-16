# Kết quả mới · bug-004

**Chưa chấm test ẩn**. Sandbox success; verified. Hidden grading pending.

Run ID HTTP: `258b559bd444479a81805bf8d11ac51f`, `e9b43cd201734b71aaa89eba1aed3937`.

## Nguyên văn phản hồi hiển thị

### Lần 1

````text
ISSUE ANALYSIS
Loại: bug
Đề xuất: fix
17 steps (9 tools) · 10,176 tokens · $0.0000
skill:gather_context
list_files
search_code
read_file
Xem trong Session →
12s

Đã phân tích xong và phân loại issue là bug (P1), định tuyến sang nhánh fix (chế độ hiện tại chỉ phân tích, chưa tự động sửa mã nguồn). Chi tiết báo cáo bên dưới:

PHIẾU ISSUE — UC-01
Trạng thái	Loại (type)	Ưu tiên (priority)	Nhánh xử lý (route)
Completed	bug	P1	fix
1. Tóm tắt phân tích

Simple CASE expressions (e.g., CASE status WHEN 1 ...) cause an IndexError: list index out of range in Case.get_cases() and when using sqlparse.format() with reindent=True. This happens because the parser fails to handle tokens between the CASE keyword and the first WHEN token in simple case statements.

Lý do ưu tiên (priority_reason): The issue reports an IndexError (crash) when using a core feature (CASE expression parsing and formatting), which affects the reliability of the library.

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
sqlparse.parse("CASE status WHEN 1 THEN 'active' ELSE 'inactive' END")[0].tokens[0].get_cases(skip_ws=True) returns the parsed cases list without raising IndexError.
sqlparse.format("SELECT CASE status WHEN 1 THEN 'a' ELSE 'b' END FROM users", reindent=True) succeeds without error.
Searched CASE WHEN ... THEN ... END expressions continue to work as expected.
5. Thông tin còn thiếu (missing_info)

Không có thông tin cần bổ sung.

SOURCES
sqlparse/sql.py:L1
sqlparse/filters/reindent.py:L1
sqlparse/filters/aligned_indent.py:L1
05:32 PM
````

### Lần 2

````text
BUGFIX_AGENT
Trạng thái: thành công
Sửa 1 file
66 steps (43 tools) · 5,029 tokens · $0.0000
git_diff
run_tests
skill:bug-fix
list_files
Xem trong Session →
1 error
46s

Found a fix in an isolated copy of the repository (your working tree is unchanged).

Root cause: The Case.get_cases() method in sqlparse/sql.py fails to initialize the ret list with an entry before it starts processing tokens. When a simple CASE expression is used (e.g., CASE status WHEN ...), the first non-whitespace/non-CASE token encountered is treated as a CONDITION. The code attempts to append this token to the last entry in ret using ret[-1][0].append(token), but since ret is empty, it raises an IndexError. For searched CASE expressions (e.g., CASE WHEN ...), the WHEN token triggers ret.append(([], [])), which avoids the error.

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
Reviewer đã duyệt sau 1 lượt. Chưa ghi vào kho mã gốc.
BÁO CÁO PHÂN TÍCH CHI TIẾT
Trạng thái
Completed
Bản vá đề xuất (Sandbox)

Reviewer đã duyệt sau 1 lượt. Chưa ghi vào kho mã gốc.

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
05:33 PM
````

## Các bước / file / test / trace

Ghi nguyên trạng trong [fresh-result.json](fresh-result.json), [trace 1](chat-trace.json) · [trace 2](sandbox-trace.json).
Không suy ra test pass hoặc file đã sửa từ lời tự nhận của model. Diff chỉ là sandbox, chưa apply vào repo gốc.

[Đầu vào](01-chat.png) · [Kết quả](02-result.png)

Đối chiếu [lượt trước khi sửa](../../../../usecase_03/testcase_04/readme.md); không tính là lượt này.
