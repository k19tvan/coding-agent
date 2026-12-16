# Kết quả mới · bug-005

**Chưa chấm test ẩn**. Sandbox success; verified. Hidden grading pending.

Run ID HTTP: `cb90bb5dbe8b4cd49fd94bc618cb1884`, `c8bc50bed2ee40e8b18e59b8f11c2158`.

## Nguyên văn phản hồi hiển thị

### Lần 1

````text
ISSUE ANALYSIS
Loại: bug
Đề xuất: fix
17 steps (9 tools) · 9,755 tokens · $0.0000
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

The sqlparse.split() function incorrectly treats certain transaction-starting BEGIN statements (like BEGIN DEFERRED;, BEGIN IMMEDIATE;, etc.) as the start of a procedural BEGIN ... END block. This causes the splitter to fail to recognize the semicolon as a statement terminator, merging all subsequent statements into a single block until an END keyword is encountered.

Lý do ưu tiên (priority_reason): The bug causes sqlparse.split() to fail its core functionality (splitting statements) when specific transaction keywords are used, which can lead to incorrect SQL execution if the output is used to run scripts.

2. Tệp ảnh hưởng (affected_files)
sqlparse/engine/statement_splitter.py
sqlparse/engine/grouping.py
sqlparse/lexer.py
3. Bước tái hiện (reproduction_steps)
import sqlparse
sql = "BEGIN DEFERRED; INSERT INTO users VALUES (1); COMMIT;"
stmts = sqlparse.split(sql)
print(len(stmts), stmts)
4. Tiêu chí chấp nhận (acceptance_criteria)
sqlparse.split correctly identifies and splits statements after 'BEGIN TRANSACTION;', 'BEGIN WORK;', 'BEGIN DEFERRED;', 'BEGIN IMMEDIATE;', and 'BEGIN EXCLUSIVE;'.
Procedural 'BEGIN ... END;' blocks (e.g., in triggers or functions) continue to correctly group inner semicolons within the block.
5. Thông tin còn thiếu (missing_info)

Không có thông tin cần bổ sung.

SOURCES
sqlparse/engine/statement_splitter.py:L1
sqlparse/engine/grouping.py:L1
sqlparse/lexer.py:L1
05:33 PM
````

### Lần 2

````text
BUGFIX_AGENT
Trạng thái: thành công
Sửa 2 file
109 steps (81 tools) · 7,321 tokens · $0.0000
git_diff
run_tests
skill:bug-fix
list_files
Xem trong Session →
2 errors
1m 18s

Found a fix in an isolated copy of the repository (your working tree is unchanged).

Root cause: The _change_splitlevel method in sqlparse/engine/statement_splitter.py incorrectly treats any BEGIN keyword as the start of a procedural block by appending 'BEGIN' to self._block_stack and returning a level increase of 1 (L126-127). While there is logic to handle BEGIN TRANSACTION (L129-138), it only checks for the specific keyword TRANSACTION. It fails to account for other transaction-related keywords like DEFERRED, IMMEDIATE, EXCLUSIVE, or WORK that follow BEGIN in SQLite/PostgreSQL. Consequently, when BEGIN DEFERRED; is encountered, BEGIN is pushed to the block stack, and the subsequent semicolon is ignored as a statement terminator because BEGIN is in self._block_stack (L181).

Files changed: sqlparse/engine/statement_splitter.py, tests/test_repro.py

diff
Copy
--- a/sqlparse/engine/statement_splitter.py
+++ b/sqlparse/engine/statement_splitter.py
@@ -130,7 +130,7 @@
         # it's a transaction statement, not a block.
         if self._seen_begin and \
                 (ttype is T.Keyword or ttype is T.Name) and \
-                unified in ('TRANSACTION',):
+                unified in ('TRANSACTION', 'WORK', 'DEFERRED', 'IMMEDIATE', 'EXCLUSIVE'):
             self._seen_begin = False
             if self._block_stack and self._block_stack[-1] == 'BEGIN':
                 self._block_stack.pop()
--- /dev/null
+++ b/tests/test_repro.py
@@ -0,0 +1,21 @@
+import sqlparse
+
+def test_split_transaction_begin_deferred():
+    """
+    Reproduces the issue where sqlparse.split() incorrectly treats transaction-starting
+    BEGIN statements (like BEGIN DEFERRED;) as the start of a procedural BEGIN ... END block,
+    causing it to merge subsequent statements.
+    """
+    sql = "BEGIN DEFERRED; INSERT INTO users VALUES (1); COMMIT;"
+    expected = ['BEGIN DEFERRED;', ' INSERT INTO users VALUES (1);', ' COMMIT;']
+    
+    # Note: sqlparse.split() often preserves leading whitespace/newlines in subsequent statements.
+    # We strip to ensure the comparison is robust against whitespace variations if necessary,
+    # but the issue report implies exact string matching or at least correct splitting.
+    stmts = sqlparse.split(sql)
+    
+    # Clean up whitespace for comparison to avoid brittle tests due to sqlparse's whitespace handling
+    cleaned_stmts = [s.strip() for s in stmts]
+    cleaned_expected = [s.strip() for s in expected]
+    
+    assert cleaned_stmts == cleaned_expected
Reviewer đã duyệt sau 1 lượt. Chưa ghi vào kho mã gốc.
BÁO CÁO PHÂN TÍCH CHI TIẾT
Trạng thái
Completed
Bản vá đề xuất (Sandbox)

Reviewer đã duyệt sau 1 lượt. Chưa ghi vào kho mã gốc.

Trước / Sau
Unified Diff
sqlparse/engine/statement_splitter.py
@@ -130,7 +130,7 @@
130
130
        # it's a transaction statement, not a block.
131
131
        if self._seen_begin and \
132
132
                (ttype is T.Keyword or ttype is T.Name) and \
133
-
                unified in ('TRANSACTION',):
133
+
                unified in ('TRANSACTION', 'WORK', 'DEFERRED', 'IMMEDIATE', 'EXCLUSIVE'):
134
134
            self._seen_begin = False
135
135
            if self._block_stack and self._block_stack[-1] == 'BEGIN':
136
136
                self._block_stack.pop()
tests/test_repro.py (tệp mới)
@@ -0,0 +1,21 @@
1
+
import sqlparse
2
+
 
3
+
def test_split_transaction_begin_deferred():
4
+
    """
5
+
    Reproduces the issue where sqlparse.split() incorrectly treats transaction-starting
6
+
    BEGIN statements (like BEGIN DEFERRED;) as the start of a procedural BEGIN ... END block,
7
+
    causing it to merge subsequent statements.
8
+
    """
9
+
    sql = "BEGIN DEFERRED; INSERT INTO users VALUES (1); COMMIT;"
10
+
    expected = ['BEGIN DEFERRED;', ' INSERT INTO users VALUES (1);', ' COMMIT;']
11
+
    
12
+
    # Note: sqlparse.split() often preserves leading whitespace/newlines in subsequent statements.
13
+
    # We strip to ensure the comparison is robust against whitespace variations if necessary,
14
+
    # but the issue report implies exact string matching or at least correct splitting.
15
+
    stmts = sqlparse.split(sql)
16
+
    
17
+
    # Clean up whitespace for comparison to avoid brittle tests due to sqlparse's whitespace handling
18
+
    cleaned_stmts = [s.strip() for s in stmts]
19
+
    cleaned_expected = [s.strip() for s in expected]
20
+
    
21
+
    assert cleaned_stmts == cleaned_expected
Review patch
Xem Trước / Sau trong Code Workspace →
SOURCES
sqlparse/engine/statement_splitter.py:L1
tests/test_repro.py:L1
05:34 PM
````

## Các bước / file / test / trace

Ghi nguyên trạng trong [fresh-result.json](fresh-result.json), [trace 1](chat-trace.json) · [trace 2](sandbox-trace.json).
Không suy ra test pass hoặc file đã sửa từ lời tự nhận của model. Diff chỉ là sandbox, chưa apply vào repo gốc.

[Đầu vào](01-chat.png) · [Kết quả](02-result.png)

Đối chiếu [lượt trước khi sửa](../../../../usecase_03/testcase_05/readme.md); không tính là lượt này.
