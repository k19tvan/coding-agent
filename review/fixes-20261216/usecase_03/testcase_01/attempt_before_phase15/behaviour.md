# Kết quả mới · bug-001

**Chưa chấm test ẩn**. Sandbox success; verified. Hidden grading pending.

Run ID HTTP: `40f3ba9c620043c2a6cd4c4a431da3ca`, `5ce424bbf7824177a806cf30f0fc6973`.

## Nguyên văn phản hồi hiển thị

### Lần 1

````text
ISSUE ANALYSIS
Loại: bug
Đề xuất: fix
17 steps (9 tools) · 10,070 tokens · $0.0000
skill:gather_context
list_files
search_code
read_file
Xem trong Session →
11s

Đã phân tích xong và phân loại issue là bug (P1), định tuyến sang nhánh fix (chế độ hiện tại chỉ phân tích, chưa tự động sửa mã nguồn). Chi tiết báo cáo bên dưới:

PHIẾU ISSUE — UC-01
Trạng thái	Loại (type)	Ưu tiên (priority)	Nhánh xử lý (route)
Completed	bug	P1	fix
1. Tóm tắt phân tích

String literals with a length exactly equal to the truncate_strings value incorrectly have the truncate_char appended. For example, sqlparse.format("SELECT 'abcdef'", truncate_strings=6) returns "SELECT 'abcdef[...]'" instead of the expected "SELECT 'abcdef'".

Lý do ưu tiên (priority_reason): The bug affects a core formatting feature (truncation) and produces incorrect output for valid SQL strings, which can lead to data corruption or incorrect SQL generation in user applications.

2. Tệp ảnh hưởng (affected_files)
sqlparse/formatter.py
3. Bước tái hiện (reproduction_steps)
import sqlparse
sql = "SELECT 'abcdef', 'abcdefghij' FROM users;"
formatted = sqlparse.format(sql, truncate_strings=6)
print(formatted)
4. Tiêu chí chấp nhận (acceptance_criteria)
sqlparse.format("SELECT 'abcdef'", truncate_strings=6) returns "SELECT 'abcdef'" without appending the truncation character.
sqlparse.format("SELECT 'abcdefg'", truncate_strings=6, truncate_char="...") returns "SELECT 'abcdef...'".
Double single-quoted string tokens are also handled correctly without unnecessary truncation suffixes.
Existing formatting and token filter tests pass without regression.
5. Thông tin còn thiếu (missing_info)

Không có thông tin cần bổ sung.

SOURCES
sqlparse/formatter.py:L1
05:28 PM
````

### Lần 2

````text
BUGFIX_AGENT
Trạng thái: thành công
Sửa 2 file
107 steps (81 tools) · 5,161 tokens · $0.0000
git_diff
run_tests
skill:bug-fix
list_files
Xem trong Session →
2 errors
1m 13s

Found a fix in an isolated copy of the repository (your working tree is unchanged).

Root cause: The TruncateStringFilter.process method in sqlparse/filters/tokens.py uses a non-strict comparison len(inner) >= self.width to decide whether to append the truncation character. This causes strings with length exactly equal to self.width to be truncated, even though no characters are actually removed. It should use len(inner) > self.width.

Files changed: sqlparse/filters/tokens.py, tests/test_repro.py

diff
Copy
--- a/sqlparse/filters/tokens.py
+++ b/sqlparse/filters/tokens.py
@@ -54,6 +54,6 @@
                 inner = value[1:-1]
                 quote = "'"
 
-            if len(inner) >= self.width:
+            if len(inner) > self.width:
                 value = ''.join((quote, inner[:self.width], self.char, quote))
             yield ttype, value
--- /dev/null
+++ b/tests/test_repro.py
@@ -0,0 +1,36 @@
+import sqlparse
+
+def test_truncate_strings_exact_length():
+    """
+    Reproduce the issue where string literals of exact length N 
+    have the truncate_char appended when truncate_strings=N.
+    """
+    sql = "SELECT 'abcdef', 'abcdefghij' FROM users;"
+    # Expected: 'abcdef' (length 6) remains untouched, 'abcdefghij' (length 10) is truncated.
+    # Actual (bug): 'abcdef' becomes 'abcdef[...]'
+    formatted = sqlparse.format(sql, truncate_strings=6)
+    
+    expected = "SELECT 'abcdef', 'abcdef[...]' FROM users;"
+    assert formatted == expected
+
+def test_truncate_strings_custom_char():
+    """
+    Verify custom truncate_char with exact length string.
+    """
+    sql = "SELECT 'abcdefg'"
+    # 'abcdefg' is length 7. truncate_strings=6 should truncate it.
+    formatted = sqlparse.format(sql, truncate_strings=6, truncate_char="...")
+    
+    expected = "SELECT 'abcdef...'"
+    assert formatted == expected
+
+def test_truncate_strings_exact_length_custom_char():
+    """
+    Verify custom truncate_char with exact length string.
+    """
+    sql = "SELECT 'abcdef'"
+    # 'abcdef' is length 6. truncate_strings=6 should NOT truncate it.
+    formatted = sqlparse.format(sql, truncate_strings=6, truncate_char="...")
+    
+    expected = "SELECT 'abcdef'"
+    assert formatted == expected
Reviewer đã duyệt sau 1 lượt. Chưa ghi vào kho mã gốc.
BÁO CÁO PHÂN TÍCH CHI TIẾT
Trạng thái
Completed
Bản vá đề xuất (Sandbox)

Reviewer đã duyệt sau 1 lượt. Chưa ghi vào kho mã gốc.

Trước / Sau
Unified Diff
sqlparse/filters/tokens.py
@@ -54,6 +54,6 @@
54
54
                inner = value[1:-1]
55
55
                quote = "'"
56
56
 
57
-
            if len(inner) >= self.width:
57
+
            if len(inner) > self.width:
58
58
                value = ''.join((quote, inner[:self.width], self.char, quote))
59
59
            yield ttype, value
tests/test_repro.py (tệp mới)
@@ -0,0 +1,36 @@
1
+
import sqlparse
2
+
 
3
+
def test_truncate_strings_exact_length():
4
+
    """
5
+
    Reproduce the issue where string literals of exact length N 
6
+
    have the truncate_char appended when truncate_strings=N.
7
+
    """
8
+
    sql = "SELECT 'abcdef', 'abcdefghij' FROM users;"
9
+
    # Expected: 'abcdef' (length 6) remains untouched, 'abcdefghij' (length 10) is truncated.
10
+
    # Actual (bug): 'abcdef' becomes 'abcdef[...]'
11
+
    formatted = sqlparse.format(sql, truncate_strings=6)
12
+
    
13
+
    expected = "SELECT 'abcdef', 'abcdef[...]' FROM users;"
14
+
    assert formatted == expected
15
+
 
16
+
def test_truncate_strings_custom_char():
17
+
    """
18
+
    Verify custom truncate_char with exact length string.
19
+
    """
20
+
    sql = "SELECT 'abcdefg'"
21
+
    # 'abcdefg' is length 7. truncate_strings=6 should truncate it.
22
+
    formatted = sqlparse.format(sql, truncate_strings=6, truncate_char="...")
23
+
    
24
+
    expected = "SELECT 'abcdef...'"
25
+
    assert formatted == expected
26
+
 
27
+
def test_truncate_strings_exact_length_custom_char():
28
+
    """
29
+
    Verify custom truncate_char with exact length string.
30
+
    """
31
+
    sql = "SELECT 'abcdef'"
32
+
    # 'abcdef' is length 6. truncate_strings=6 should NOT truncate it.
33
+
    formatted = sqlparse.format(sql, truncate_strings=6, truncate_char="...")
34
+
    
35
+
    expected = "SELECT 'abcdef'"
36
+
    assert formatted == expected
Review patch
Xem Trước / Sau trong Code Workspace →
SOURCES
sqlparse/filters/tokens.py:L1
tests/test_repro.py:L1
05:29 PM
````

## Các bước / file / test / trace

Ghi nguyên trạng trong [fresh-result.json](fresh-result.json), [trace 1](chat-trace.json) · [trace 2](sandbox-trace.json).
Không suy ra test pass hoặc file đã sửa từ lời tự nhận của model. Diff chỉ là sandbox, chưa apply vào repo gốc.

[Đầu vào](01-chat.png) · [Kết quả](02-result.png)

Đối chiếu [lượt trước khi sửa](../../../../usecase_03/testcase_01/readme.md); không tính là lượt này.
