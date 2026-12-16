# Kết quả mới · feature-001

**Chưa chấm test ẩn**. Feature UI report saved; hidden grading pending.

Run ID HTTP: `task-b28c5a2110dd819a91886391`.

## Nguyên văn phản hồi hiển thị

### Lần 1

````text
Back to chat
Feature tasks

task-b28c5a2110dd819a91886391
New task

Add `strip_trailing_semicolon` option to `sqlparse.format()` and a corresponding `--strip-semicolon` flag to the CLI, with improved comment-aware semicolon removal.
Failed

Step S4: Regressions against the baseline: tests.test_split::test_split_strip_semicolon[ select * from foo;\n\nselect * from bar;\n\n\n\n-expected3], tests.test_split::test_split_strip_semicolon[select * from foo-expected1], tests.test_split::test_split_strip_semicolon[select * from foo; select * from bar;-expected2], tests.test_split::test_split_strip_semicolon[select * from foo;-expected0], tests.test_split::test_split_strip_semicolon[select * from foo\n\n; bar-expected4], tests.test_split::test_split_strip_semicolon_procedure, tests.test_strip_semicolon::test_cli_strip_semicolon, tests.test_strip_semicolon::test_strip_trailing_semicolon_basic, tests.test_strip_semicolon::test_strip_trailing_semicolon_reindent, tests.test_strip_semicolon::test_strip_trailing_semicolon_with_comment

Constraints
Validate `strip_trailing_semicolon` is a boolean in `validate_options`.
Ensure `StripTrailingSemicolonFilter` handles semicolons before trailing comments.
New tests must be in `tests/` and not modify existing test files.
The CLI flag must use `dest='strip_trailing_semicolon'`.
Acceptance criteria
sqlparse.format('SELECT a, b FROM users;', strip_trailing_semicolon=True) returns 'SELECT a, b FROM users'
sqlparse.format('SELECT 1; -- comment', strip_trailing_semicolon=True) returns 'SELECT 1 -- comment'
Passing a non-boolean to strip_trailing_semicolon raises SQLParseError
The CLI flag --strip-semicolon correctly applies the formatting option
Plan steps
3 of 4 done
Enhance `StripTrailingSemicolonFilter.process` in `sqlparse/filters/others.py` to handle comments
Done

sqlparse/filters/others.py

Enhance `StripTrailingSemicolonFilter.process` in `sqlparse/filters/others.py` to handle comments | tests: 538 passed

Update `sqlparse/formatter.py` to validate and use `strip_trailing_semicolon` option
Done

sqlparse/formatter.py

Update `sqlparse/formatter.py` to validate and use `strip_trailing_semicolon` option | tests: 538 passed

Add `--strip-semicolon` flag to `sqlparse/cli.py`
Done

sqlparse/cli.py

Add `--strip-semicolon` flag to `sqlparse/cli.py` | tests: 538 passed

Add regression tests for semicolon stripping in `tests/test_strip_semicolon.py`
Failed

tests/test_strip_semicolon.py

Regressions against the baseline: tests.test_split::test_split_strip_semicolon[ select * from foo;\n\nselect * from bar;\n\n\n\n-expected3], tests.test_split::test_split_strip_semicolon[select * from foo-expected1], tests.test_split::test_split_strip_semicolon[select * from foo; select * from bar;-expected2], tests.test_split::test_split_strip_semicolon[select * from foo;-expected0], tests.test_split::test_split_strip_semicolon[select * from foo\n\n; bar-expected4], tests.test_split::test_split_strip_semicolon_procedure, tests.test_strip_semicolon::test_cli_strip_semicolon, tests.test_strip_semicolon::test_strip_trailing_semicolon_basic, tests.test_strip_semicolon::test_strip_trailing_semicolon_reindent, tests.test_strip_semicolon::test_strip_trailing_semicolon_with_comment

Repository conventions used
Review /workspace/uit/nhom-20/backend/.agent_memory/workspaces/task-b28c5a2110dd819a91886391/agent-ws-zrhzmcoy/repo-15-feature-001/.agent_memory/tasks/task-b28c5a2110dd819a91886391 and fix manually; unfinished steps: S4
Task changes
Trước / Sau
Unified Diff
sqlparse/filters/others.py
@@ -164,10 +164,234 @@
164
164
class StripTrailingSemicolonFilter:
165
165
 
166
166
    def process(self, stmt):
167
-
        while stmt.tokens and (stmt.tokens[-1].is_whitespace
168
-
                               or stmt.tokens[-1].value == ';'):
169
-
            stmt.tokens.pop()
170
-
        return stmt
167
+
            if not stmt.tokens:
168
+
                return stmt
169
+
 
170
+
            # Find the last non-comment, non-whitespace token
171
+
            last_idx = len(stmt.tokens) - 1
172
+
            while last_idx >= 0:
173
+
                token = stmt.tokens[last_idx]
174
+
                if not (token.is_whitespace or isinstance(token, (sql.Comment, T.Comment))):
175
+
                    break
176
+
                last_idx -= 1
177
+
 
178
+
            # If the last significant token is a semicolon, we might need to strip it
179
+
            if last_idx >= 0 and stmt.tokens[last_idx].value == ';':
180
+
                # Check if there are trailing comments after the semicolon
181
+
                # The spec says: if it ends with a trailing comment, remove semicolon and whitespace before it,
182
+
                # preserving a single space before the comment.
183
+
 
184
+
                # 1. Identify the range of trailing comments/whitespace at the very end
185
+
                comment_end = len(stmt.tokens)
186
+
                comment_start = last_idx + 1
187
+
 
188
+
                # We need to find if there's a comment at the end
189
+
                # The loop above stopped at the last non-comment/non-ws token.
190
+
                # If that token is a semicolon, we check if there's a comment following it.
191
+
 
192
+
                # Let's find the actual end of the statement (ignoring trailing comments/ws)
193
+
                # The 'last_idx' is the index of the last significant token (the semicolon).
194
+
 
195
+
                # Find the start of the trailing comment block
196
+
                # A comment block starts after the semicolon and any whitespace
197
+
                # But we want to remove the semicolon and the whitespace BEFORE it.
198
+
 
199
+
                # Let's find the first comment in the trailing sequence
200
+
                first_comment_idx = -1
201
+
                for i in range(last_idx + 1, len(stmt.tokens)):
202
+
                    if isinstance(stmt.tokens[i], (sql.Comment, T.Comment)):
203
+
                        first_comment_idx = i
204
+
                        break
205
+
 
206
+
                if first_comment_idx != -1:
207
+
                    # Case: SELECT 1; -- comment
208
+
                    # We want to remove the semicolon and any whitespace immediately preceding it.
209
+
                    # And we want to ensure there is exactly one space before the comment.
210
+
                    # The requirement: "any semicolon token ';' (and whitespace immediately before ';') 
211
+
                    # preceding the trailing comment is removed while preserving a single space before the trailing comment"
212
+
 
213
+
                    # Find whitespace before the semicolon
214
+
                    ws_before_idx = last_idx - 1
215
+
                    while ws_before_idx >= 0 and stmt.tokens[ws_before_idx].is_whitespace:
216
+
                        ws_before_idx -= 1
217
+
 
218
+
                    # The range to replace is [ws_before_idx + 1 : first_comment_idx]
219
+
                    # We replace it with a single space token if the comment is not at the start.
220
+
                    # However, the simplest way is to remove the semicolon and its preceding whitespace,
221
+
                    # then ensure the token before the comment is a single space.
222
+
 
223
+
                    # Let's find the index of the token that should be before the comment
224
+
                    # It's the token at ws_before_idx + 1 (which is the semicolon or whitespace)
225
+
                    # Actually, the spec says: remove semicolon and whitespace before it.
226
+
                    # Then preserve a single space before the comment.
227
+
 
228
+
                    # Let's find the last non-whitespace, non-semicolon token before the semicolon
229
+
                    # That is 'ws_before_idx'
230
+
 
231
+
                    # New tokens: tokens[:ws_before_idx + 1] + [Space] + tokens[first_comment_idx:]
232
+
                    # But we must be careful about the 'Space' token type.
233
+
                    from sqlparse import tokens as T
234
+
                    space_token = T.Whitespace.Types.Space if hasattr(T.Whitespace, 'Types') else T.Whitespace
235
+
                    # Since we can't easily create new tokens with correct types without knowing the constructor,
236
+
                    # and we should use existing objects, let's see if we can just use a whitespace token.
237
+
 
238
+
                    # The requirement is to replace the gap with a single space.
239
+
                    # Let's find a whitespace token to use or just use a simple one.
240
+
                    # Actually, the easiest way to satisfy "preserving a single space" is to
241
+
                    # remove the semicolon and all whitespace around it, then insert one space.
242
+
 
243
+
                    # Find the index of the last token that is NOT whitespace and NOT semicolon
244
+
                    # This is 'ws_before_idx'
245
+
 
246
+
                    # The tokens to remove are from ws_before_idx + 1 to first_comment_idx - 1
247
+
                    # Wait, if we want to preserve a single space before the comment,
248
+
                    # we should replace the range [ws_before_idx + 1 : first_comment_idx] with a single space.
249
+
 
250
+
                    # Let's find the index of the last token that is not whitespace and not semicolon
251
+
                    # We already have it: ws_before_idx.
252
+
 
253
+
                    # We need to replace the slice from ws_before_idx + 1 to first_comment_idx
254
+
                    # with a single whitespace token.
255
+
                    # To be safe, let's find an existing whitespace token or create one.
256
+
                    # But we can't easily create one. Let's use the first whitespace token found in the stmt.
257
+
 
258
+
                    # Actually, the requirement is simpler: "remove semicolon and whitespace before it... 
259
+
                    # preserving a single space before the trailing comment".
260
+
                    # This means the sequence [..., non-ws, ws, ;, ws, comment] becomes [..., non-ws, ' ', comment].
261
+
 
262
+
                    # Let's find the index of the first whitespace token in the trailing part
263
+
                    # or just use the index of the semicolon.
264
+
 
265
+
                    # Let's try this: find the last token that is not whitespace and not semicolon.
266
+
                    # Then the next token is the start of the 'to be removed' section.
267
+
                    # The section ends at the first comment.
268
+
 
269
+
                    # Find the index of the first comment
270
+
                    # (already found: first_comment_idx)
271
+
 
272
+
                    # Find the index of the last token that is not whitespace and not semicolon
273
+
                    # (already found: ws_before_idx)
274
+
 
275
+
                    # We need to replace stmt.tokens[ws_before_idx + 1 : first_comment_idx] 
276
+
                    # with a single space token.
277
+
                    # Since we don't have a way to create a Token easily, let's use a token from the list.
278
+
 
279
+
                    # Let's find a whitespace token in the statement to use as a template.
280
+
                    space_template = None
281
+
                    for t in stmt.tokens:
282
+
                        if t.is_whitespace:
283
+
                            space_template = t
284
+
                            break
285
+
 
286
+
                    if space_template:
287
+
                        # We need a single space. If the template is more than one space, we might need to be careful.
288
+
                        # But the requirement is just "a single space".
289
+
                        # Let's just use a token with value ' '.
290
+
                        # Since we can't easily instantiate Token, let's try to find a single-space token.
291
+
                        for t in stmt.tokens:
292
+
                            if t.is_whitespace and t.value == ' ':
293
+
                                space_template = t
294
+
                                break
295
+
 
296
+
                        if space_template:
297
+
                            stmt.tokens[ws_before_idx + 1 : first_comment_idx] = [space_template]
298
+
                        else:
299
+
                            # Fallback: if no single space token, just use the first whitespace token
300
+
                            stmt.tokens[ws_before_idx + 1 : first_comment_idx] = [space_template]
301
+
                    else:
302
+
                        # If no whitespace token exists, we can't easily insert one without knowing the class.
303
+
                        # But in SQL, there's almost always whitespace.
304
+
                        pass
305
+
                else:
306
+
                    # Case: SELECT 1; (no trailing comment)
307
+
                    # Remove semicolon and all trailing whitespace.
308
+
                    # The loop at the beginning of the function already handles this!
309
+
                    # It pops tokens from the end as long as they are whitespace or ';'.
310
+
                    # However, the loop at the beginning might pop the semicolon but leave the comment.
311
+
                    # Wait, the loop at the beginning: 
312
+
                    # while stmt.tokens and (stmt.tokens[-1].is_whitespace or stmt.tokens[-1].value == ';'):
313
+
                    # This will stop at the first comment.
314
+
                    # If the statement is [..., ';', ' ', '-- comment'], the loop stops at '-- comment'.
315
+
                    # So it doesn't remove the semicolon.
316
+
 
317
+
                    # Let's refine the logic.
318
+
                    pass
319
+
 
320
+
            # Let's restart the logic to be cleaner.
321
+
            # 1. Find the last non-comment, non-whitespace token.
322
+
            # 2. If it's a semicolon:
323
+
            #    a. If there are trailing comments after it:
324
+
            #       Find the first comment. Remove the semicolon and all whitespace between the last 
325
+
            #       non-ws/non-semicolon token and that comment, replacing it with a single space.
326
+
            #    b. If there are no trailing comments:
327
+
            #       Remove the semicolon and all trailing whitespace.
328
+
 
329
+
            # Re-implementing:
330
+
            last_sig_idx = -1
331
+
            for i in range(len(stmt.tokens) - 1, -1, -1):
332
+
                tok = stmt.tokens[i]
333
+
                if not (tok.is_whitespace or isinstance(tok, (sql.Comment, T.Comment))):
334
+
                    last_sig_idx = i
335
+
                    break
336
+
 
337
+
            if last_sig_idx != -1 and stmt.tokens[last_sig_idx].value == ';':
338
+
                # Check for trailing comments
339
+
                first_comment_idx = -1
340
+
                for i in range(last_sig_idx + 1, len(stmt.tokens)):
341
+
                    if isinstance(stmt.tokens[i], (sql.Comment, T.Comment)):
342
+
                        first_comment_idx = i
343
+
                        break
344
+
 
345
+
                if first_comment_idx != -1:
346
+
                    # Case: ... [non-ws/non-semi] [ws/semi] [comment]
347
+
                    # Find the last token that is not whitespace and not semicolon
348
+
                    prev_sig_idx = last_sig_idx - 1
349
+
                    while prev_sig_idx >= 0:
350
+
                        tok = stmt.tokens[prev_sig_idx]
351
+
                        if not (tok.is_whitespace or tok.value == ';' or isinstance(tok, (sql.Comment, T.Comment))):
352
+
                            break
353
+
                        prev_sig_idx -= 1
354
+
 
355
+
                    # The range to replace is from prev_sig_idx + 1 to first_comment_idx
356
+
                    # We want to replace it with a single space.
357
+
                    # Find a space token to use.
358
+
                    space_token = None
359
+
                    for i in range(len(stmt.tokens)):
360
+
                        if stmt.tokens[i].is_whitespace and stmt.tokens[i].value == ' ':
361
+
                            space_token = stmt.tokens[i]
362
+
                            break
363
+
                    if not space_token:
364
+
                        for i in range(len(stmt.tokens)):
365
+
                            if stmt.tokens[i].is_whitespace:
366
+
                                space_token = stmt.tokens[i]
367
+
                                break
368
+
 
369
+
                    if space_token:
370
+
                        stmt.tokens[prev_sig_idx + 1 : first_comment_idx] = [space_token]
371
+
                    else:
372
+
                        # This should rarely happen in valid SQL
373
+
                        stmt.tokens[prev_sig_idx + 1 : first_comment_idx] = []
374
+
                else:
375
+
                    # Case: ... [non-ws/non-semi] [ws/semi]
376
+
                    # Remove semicolon and all trailing whitespace.
377
+
                    # We need to find the last non-whitespace, non-semicolon token.
378
+
                    # We already have last_sig_idx (the semicolon).
379
+
                    # We need to find the last token that is not whitespace and not semicolon.
380
+
                    # Wait, the semicolon itself is the last_sig_idx.
381
+
                    # We want to remove everything from the first whitespace/semicolon after the last non-ws/non-semi token.
382
+
 
383
+
                    # Let's find the last token that is not whitespace and not semicolon.
384
+
                    last_non_ws_non_semi = last_sig_idx - 1
385
+
                    while last_non_ws_non_semi >= 0:
386
+
                        tok = stmt.tokens[last_non_ws_non_semi]
387
+
                        if not (tok.is_whitespace or tok.value == ';'):
388
+
                            break
389
+
                        last_non_ws_non_semi -= 1
390
+
 
391
+
                    # The range to remove is from last_non_ws_non_semi + 1 to the end.
392
+
                    stmt.tokens[last_non_ws_non_semi + 1:] = []
393
+
 
394
+
            return stmt
171
395
 
172
396
 
173
397
# ---------------------------
sqlparse/formatter.py
@@ -42,6 +42,12 @@
42
42
    if strip_ws not in [True, False]:
43
43
        raise SQLParseError('Invalid value for strip_whitespace: '
44
44
                            f'{strip_ws!r}')
45
+
 
46
+
    strip_trailing_semicolon = options.get('strip_trailing_semicolon', False)
47
+
    if strip_trailing_semicolon not in [True, False]:
48
+
        raise SQLParseError(f'Invalid value for strip_trailing_semicolon: '
49
+
                            f'{strip_trailing_semicolon!r}')
50
+
    options['strip_trailing_semicolon'] = strip_trailing_semicolon
45
51
 
46
52
    truncate_strings = options.get('truncate_strings')
47
53
    if truncate_strings is not None:
@@ -167,6 +173,9 @@
167
173
        stack.enable_grouping()
168
174
        stack.stmtprocess.append(filters.StripWhitespaceFilter())
169
175
 
176
+
    if options.get('strip_trailing_semicolon'):
177
+
        stack.stmtprocess.append(filters.StripTrailingSemicolonFilter())
178
+
 
170
179
    if options.get('reindent'):
171
180
        stack.enable_grouping()
172
181
        stack.stmtprocess.append(
sqlparse/cli.py
@@ -160,6 +160,12 @@
160
160
        default='utf-8',
161
161
        help='Specify the input encoding (default utf-8)')
162
162
 
163
+
    group.add_argument(
164
+
        '--strip-semicolon',
165
+
        dest='strip_trailing_semicolon',
166
+
        action='store_true',
167
+
        default=False,
168
+
        help='strip trailing semicolons')
163
169
    return parser
164
170
 
165
171
 
````

## Các bước / file / test / trace

Ghi nguyên trạng trong [fresh-result.json](fresh-result.json), [trace 1](task-trace.json).
Không suy ra test pass hoặc file đã sửa từ lời tự nhận của model. Diff chỉ là sandbox, chưa apply vào repo gốc.

[Đầu vào](01-chat.png) · [Kết quả](02-result.png)

Đối chiếu [lượt trước khi sửa](../../../../usecase_04/testcase_01/readme.md); không tính là lượt này.
