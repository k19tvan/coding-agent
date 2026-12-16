# UC-02 / symbol-parse — hành vi sau sửa

**Kết luận: Đạt.** 

Run HTTP: `444a6d59f4ad4492bf67448fcb3ef79f`. Run chuyên trách: `xem trace`.

Không suy ra đạt từ HTTP 200 hoặc lời model. Kết luận độc lập dựa trên đúng output UI này.

## Nguyên văn mọi phản hồi hiển thị

### Phản hồi / dialog 1

````text
CODEBASE Q&A
Grounded in repo
83 steps · 2,990 tokens · $0.0000
Xem trong Session →
58s

The parse function is defined in sqlparse/__init__.py 
sqlparse/__init__.py:L20-L31
.

It returns a tuple containing sql.Statement instances 
sqlparse/__init__.py:L20-L31
.

SOURCES
sqlparse/__init__.py:L20-L31
04:47 PM
````

## Response Markdown / dữ liệu của chính các message

````json
[
  {
    "id": "9fb0062f09ae",
    "role": "assistant",
    "content": "The `parse` function is defined in `sqlparse/__init__.py` `sqlparse/__init__.py:L20-L31`.\n\nIt returns a `tuple` containing `sql.Statement` instances `sqlparse/__init__.py:L20-L31`.",
    "created_at": "2026-12-16T16:47:42.357643+00:00",
    "route": "rag_qa",
    "repo_path": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-01-sqlparse-qa",
    "citations": [
      {
        "file_path": "sqlparse/__init__.py",
        "start_line": 20,
        "end_line": 31,
        "snippet": "def parse(\n    sql: str, encoding: str | None = None\n) -> tuple[sql.Statement, ...]:\n    \"\"\"Parse sql and return a list of statements.\n\n    :param sql: A string containing one or more SQL statements.\n    :param encoding: The encoding of the statement (optional).\n    :returns: A tuple of :class:`~sqlparse.sql.Statement` instances.\n    \"\"\"\n    return tuple(parsestream(sql, encoding))\n\n"
      }
    ],
    "grounded": true,
    "insufficient_evidence": false,
    "result": {
      "status": "completed",
      "run_id": "ae5668f3-7a0b-4b00-970e-1494f21a6b4d",
      "trace": [
        {
          "step": "rag_qa_start",
          "seq": 1,
          "ts": "2026-12-16T16:46:44.174122+00:00",
          "title": "Where is parse defined and what does it return?",
          "repo_path": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-01-sqlparse-qa"
        },
        {
          "step": "rag_index_start",
          "seq": 2,
          "ts": "2026-12-16T16:46:44.174412+00:00"
        },
        {
          "step": "rag_index_file",
          "seq": 3,
          "ts": "2026-12-16T16:46:44.249493+00:00",
          "path": ".gitignore",
          "chunks": 1
        },
        {
          "step": "rag_index_file",
          "seq": 4,
          "ts": "2026-12-16T16:46:44.250646+00:00",
          "path": "AGENTS.md",
          "chunks": 21
        },
        {
          "step": "rag_index_file",
          "seq": 5,
          "ts": "2026-12-16T16:46:44.254085+00:00",
          "path": "CHANGELOG",
          "chunks": 8
        },
        {
          "step": "rag_index_file",
          "seq": 6,
          "ts": "2026-12-16T16:46:44.254768+00:00",
          "path": "CLAUDE.md",
          "chunks": 1
        },
        {
          "step": "rag_index_file",
          "seq": 7,
          "ts": "2026-12-16T16:46:44.255249+00:00",
          "path": "CONTRIBUTING.md",
          "chunks": 1
        },
        {
          "step": "rag_index_file",
          "seq": 8,
          "ts": "2026-12-16T16:46:44.255931+00:00",
          "path": "LICENSE",
          "chunks": 1
        },
        {
          "step": "rag_index_file",
          "seq": 9,
          "ts": "2026-12-16T16:46:44.256483+00:00",
          "path": "Makefile",
          "chunks": 1
        },
        {
          "step": "rag_index_file",
          "seq": 10,
          "ts": "2026-12-16T16:46:44.257447+00:00",
          "path": "README.md",
          "chunks": 12
        },
        {
          "step": "rag_index_file",
          "seq": 11,
          "ts": "2026-12-16T16:46:44.257975+00:00",
          "path": "SECURITY.md",
          "chunks": 3
        },
        {
          "step": "rag_index_file",
          "seq": 12,
          "ts": "2026-12-16T16:46:44.259471+00:00",
          "path": "pyproject.toml",
          "chunks": 1
        },
        {
          "step": "rag_index_file",
          "seq": 13,
          "ts": "2026-12-16T16:46:44.260494+00:00",
          "path": "benchmarks/README.md",
          "chunks": 3
        },
        {
          "step": "rag_index_file",
          "seq": 14,
          "ts": "2026-12-16T16:46:44.264693+00:00",
          "path": "benchmarks/_harness.py",
          "chunks": 10
        },
        {
          "step": "rag_index_file",
          "seq": 15,
          "ts": "2026-12-16T16:46:44.265579+00:00",
          "path": "benchmarks/bench_group_comments.py",
          "chunks": 2
        },
        {
          "step": "rag_index_file",
          "seq": 16,
          "ts": "2026-12-16T16:46:44.266607+00:00",
          "path": "benchmarks/bench_grouping.py",
          "chunks": 4
        },
        {
          "step": "rag_index_file",
          "seq": 17,
          "ts": "2026-12-16T16:46:44.267744+00:00",
          "path": "benchmarks/bench_lexer_delimiters.py",
          "chunks": 3
        },
        {
          "step": "rag_index_file",
          "seq": 18,
          "ts": "2026-12-16T16:46:44.268621+00:00",
          "path": "benchmarks/bench_reindent_offset.py",
          "chunks": 4
        },
        {
          "step": "rag_index_file",
          "seq": 19,
          "ts": "2026-12-16T16:46:44.269605+00:00",
          "path": "benchmarks/bench_split_newlines.py",
          "chunks": 3
        },
        {
          "step": "rag_index_file",
          "seq": 20,
          "ts": "2026-12-16T16:46:44.270311+00:00",
          "path": "docs/Makefile",
          "chunks": 1
        },
        {
          "step": "rag_index_file",
          "seq": 21,
          "ts": "2026-12-16T16:46:44.270971+00:00",
          "path": "docs/source/analyzing.rst",
          "chunks": 1
        },
        {
          "step": "rag_index_file",
          "seq": 22,
          "ts": "2026-12-16T16:46:44.271643+00:00",
          "path": "docs/source/api.rst",
          "chunks": 2
        },
        {
          "step": "rag_index_file",
          "seq": 23,
          "ts": "2026-12-16T16:46:44.271964+00:00",
          "path": "docs/source/changes.rst",
          "chunks": 1
        },
        {
          "step": "rag_index_file",
          "seq": 24,
          "ts": "2026-12-16T16:46:44.273475+00:00",
          "path": "docs/source/conf.py",
          "chunks": 1
        },
        {
          "step": "rag_index_file",
          "seq": 25,
          "ts": "2026-12-16T16:46:44.274543+00:00",
          "path": "docs/source/extending.rst",
          "chunks": 1
        },
        {
          "step": "rag_index_file",
          "seq": 26,
          "ts": "2026-12-16T16:46:44.275420+00:00",
          "path": "docs/source/index.rst",
          "chunks": 1
        },
        {
          "step": "rag_index_file",
          "seq": 27,
          "ts": "2026-12-16T16:46:44.275975+00:00",
          "path": "docs/source/indices.rst",
          "chunks": 1
        },
        {
          "step": "rag_index_file",
          "seq": 28,
          "ts": "2026-12-16T16:46:44.276703+00:00",
          "path": "docs/source/intro.rst",
          "chunks": 2
        },
        {
          "step": "rag_index_file",
          "seq": 29,
          "ts": "2026-12-16T16:46:44.276988+00:00",
          "path": "docs/source/license.rst",
          "chunks": 1
        },
        {
          "step": "rag_index_file",
          "seq": 30,
          "ts": "2026-12-16T16:46:44.277490+00:00",
          "path": "docs/source/ui.rst",
          "chunks": 1
        },
        {
          "step": "rag_index_file",
          "seq": 31,
          "ts": "2026-12-16T16:46:44.278351+00:00",
          "path": "examples/column_defs_lowlevel.py",
          "chunks": 2
        },
        {
          "step": "rag_index_file",
          "seq": 32,
          "ts": "2026-12-16T16:46:44.279725+00:00",
          "path": "examples/extract_table_names.py",
          "chunks": 5
        },
        {
          "step": "rag_index_file",
          "seq": 33,
          "ts": "2026-12-16T16:46:44.280698+00:00",
          "path": "sqlparse/__init__.py",
          "chunks": 5
        },
        {
          "step": "rag_index_file",
          "seq": 34,
          "ts": "2026-12-16T16:46:44.281690+00:00",
          "path": "sqlparse/__main__.py",
          "chunks": 1
        },
        {
          "step": "rag_index_file",
          "seq": 35,
          "ts": "2026-12-16T16:46:44.283685+00:00",
          "path": "sqlparse/cli.py",
          "chunks": 5
        },
        {
          "step": "rag_index_file",
          "seq": 36,
          "ts": "2026-12-16T16:46:44.284290+00:00",
          "path": "sqlparse/exceptions.py",
          "chunks": 2
        },
        {
          "step": "rag_index_file",
          "seq": 37,
          "ts": "2026-12-16T16:46:44.286383+00:00",
          "path": "sqlparse/formatter.py",
          "chunks": 3
        },
        {
          "step": "rag_index_file",
          "seq": 38,
          "ts": "2026-12-16T16:46:44.293739+00:00",
          "path": "sqlparse/keywords.py",
          "chunks": 5
        },
        {
          "step": "rag_index_file",
          "seq": 39,
          "ts": "2026-12-16T16:46:44.295984+00:00",
          "path": "sqlparse/lexer.py",
          "chunks": 10
        },
        {
          "step": "rag_index_file",
          "seq": 40,
          "ts": "2026-12-16T16:46:44.303025+00:00",
          "path": "sqlparse/sql.py",
          "chunks": 77
        },
        {
          "step": "rag_index_file",
          "seq": 41,
          "ts": "2026-12-16T16:46:44.304301+00:00",
          "path": "sqlparse/tokens.py",
          "chunks": 5
        },
        {
          "step": "rag_index_file",
          "seq": 42,
          "ts": "2026-12-16T16:46:44.305911+00:00",
          "path": "sqlparse/utils.py",
          "chunks": 8
        },
        {
          "step": "rag_index_file",
          "seq": 43,
          "ts": "2026-12-16T16:46:44.306742+00:00",
          "path": "sqlparse/engine/__init__.py",
          "chunks": 1
        },
        {
          "step": "rag_index_file",
          "seq": 44,
          "ts": "2026-12-16T16:46:44.307654+00:00",
          "path": "sqlparse/engine/filter_stack.py",
          "chunks": 5
        },
        {
          "step": "rag_index_file",
          "seq": 45,
          "ts": "2026-12-16T16:46:44.313154+00:00",
          "path": "sqlparse/engine/grouping.py",
          "chunks": 30
        },
        {
          "step": "rag_index_file",
          "seq": 46,
          "ts": "2026-12-16T16:46:44.315676+00:00",
          "path": "sqlparse/engine/statement_splitter.py",
          "chunks": 8
        },
        {
          "step": "rag_index_file",
          "seq": 47,
          "ts": "2026-12-16T16:46:44.316544+00:00",
          "path": "sqlparse/filters/__init__.py",
          "chunks": 1
        },
        {
          "step": "rag_index_file",
          "seq": 48,
          "ts": "2026-12-16T16:46:44.318534+00:00",
          "path": "sqlparse/filters/aligned_indent.py",
          "chunks": 13
        },
        {
          "step": "rag_index_file",
          "seq": 49,
          "ts": "2026-12-16T16:46:44.321769+00:00",
          "path": "sqlparse/filters/others.py",
          "chunks": 17
        },
        {
          "step": "rag_index_file",
          "seq": 50,
          "ts": "2026-12-16T16:46:44.323327+00:00",
          "path": "sqlparse/filters/output.py",
          "chunks": 9
        },
        {
          "step": "rag_index_file",
          "seq": 51,
          "ts": "2026-12-16T16:46:44.327406+00:00",
          "path": "sqlparse/filters/reindent.py",
          "chunks": 19
        },
        {
          "step": "rag_index_file",
          "seq": 52,
          "ts": "2026-12-16T16:46:44.328514+00:00",
          "path": "sqlparse/filters/right_margin.py",
          "chunks": 5
        },
        {
          "step": "rag_index_file",
          "seq": 53,
          "ts": "2026-12-16T16:46:44.330274+00:00",
          "path": "sqlparse/filters/tokens.py",
          "chunks": 10
        },
        {
          "step": "rag_index_file",
          "seq": 54,
          "ts": "2026-12-16T16:46:44.331393+00:00",
          "path": "tests/conftest.py",
          "chunks": 4
        },
        {
          "step": "rag_index_file",
          "seq": 55,
          "ts": "2026-12-16T16:46:44.334413+00:00",
          "path": "tests/test_cli.py",
          "chunks": 23
        },
        {
          "step": "rag_index_file",
          "seq": 56,
          "ts": "2026-12-16T16:46:44.336839+00:00",
          "path": "tests/test_dos_prevention.py",
          "chunks": 10
        },
        {
          "step": "rag_index_file",
          "seq": 57,
          "ts": "2026-12-16T16:46:44.349158+00:00",
          "path": "tests/test_format.py",
          "chunks": 75
        },
        {
          "step": "rag_index_file",
          "seq": 58,
          "ts": "2026-12-16T16:46:44.358474+00:00",
          "path": "tests/test_grouping.py",
          "chunks": 63
        },
        {
          "step": "rag_index_file",
          "seq": 59,
          "ts": "2026-12-16T16:46:44.359643+00:00",
          "path": "tests/test_keywords.py",
          "chunks": 3
        },
        {
          "step": "rag_index_file",
          "seq": 60,
          "ts": "2026-12-16T16:46:44.366767+00:00",
          "path": "tests/test_parse.py",
          "chunks": 53
        },
        {
          "step": "rag_index_file",
          "seq": 61,
          "ts": "2026-12-16T16:46:44.371574+00:00",
          "path": "tests/test_split.py",
          "chunks": 37
        },
        {
          "step": "rag_index_file",
          "seq": 62,
          "ts": "2026-12-16T16:46:44.374591+00:00",
          "path": "tests/test_tokenize.py",
          "chunks": 28
        },
        {
          "step": "rag_index_file",
          "seq": 63,
          "ts": "2026-12-16T16:46:44.375783+00:00",
          "path": "tests/test_utils.py",
          "chunks": 3
        },
        {
          "step": "rag_index_file",
          "seq": 64,
          "ts": "2026-12-16T16:46:44.376301+00:00",
          "path": "tests/files/_Make_DirEntry.sql",
          "chunks": 1
        },
        {
          "step": "rag_index_file",
          "seq": 65,
          "ts": "2026-12-16T16:46:44.376928+00:00",
          "path": "tests/files/begintag.sql",
          "chunks": 1
        },
        {
          "step": "rag_index_file",
          "seq": 66,
          "ts": "2026-12-16T16:46:44.377519+00:00",
          "path": "tests/files/begintag_2.sql",
          "chunks": 1
        },
        {
          "step": "rag_index_file",
          "seq": 67,
          "ts": "2026-12-16T16:46:44.378160+00:00",
          "path": "tests/files/casewhen_procedure.sql",
          "chunks": 1
        },
        {
          "step": "rag_index_file",
          "seq": 68,
          "ts": "2026-12-16T16:46:44.378964+00:00",
          "path": "tests/files/dashcomment.sql",
          "chunks": 1
        },
        {
          "step": "rag_index_file",
          "seq": 69,
          "ts": "2026-12-16T16:46:44.379540+00:00",
          "path": "tests/files/encoding_utf8.sql",
          "chunks": 1
        },
        {
          "step": "rag_index_file",
          "seq": 70,
          "ts": "2026-12-16T16:46:44.380140+00:00",
          "path": "tests/files/function.sql",
          "chunks": 1
        },
        {
          "step": "rag_index_file",
          "seq": 71,
          "ts": "2026-12-16T16:46:44.380937+00:00",
          "path": "tests/files/function_psql.sql",
          "chunks": 1
        },
        {
          "step": "rag_index_file",
          "seq": 72,
          "ts": "2026-12-16T16:46:44.381227+00:00",
          "path": "tests/files/function_psql2.sql",
          "chunks": 1
        },
        {
          "step": "rag_index_file",
          "seq": 73,
          "ts": "2026-12-16T16:46:44.381653+00:00",
          "path": "tests/files/function_psql3.sql",
          "chunks": 1
        },
        {
          "step": "rag_index_file",
          "seq": 74,
          "ts": "2026-12-16T16:46:44.382138+00:00",
          "path": "tests/files/function_psql4.sql",
          "chunks": 1
        },
        {
          "step": "rag_index_file",
          "seq": 75,
          "ts": "2026-12-16T16:46:44.383289+00:00",
          "path": "tests/files/huge_select.sql",
          "chunks": 1
        },
        {
          "step": "rag_index_file",
          "seq": 76,
          "ts": "2026-12-16T16:46:44.383759+00:00",
          "path": "tests/files/multiple_case_in_begin.sql",
          "chunks": 1
        },
        {
          "step": "rag_index_file",
          "seq": 77,
          "ts": "2026-12-16T16:46:44.384378+00:00",
          "path": "tests/files/mysql_handler.sql",
          "chunks": 1
        },
        {
          "step": "rag_index_file",
          "seq": 78,
          "ts": "2026-12-16T16:46:44.384867+00:00",
          "path": "tests/files/stream.sql",
          "chunks": 1
        },
        {
          "step": "rag_index_stats",
          "seq": 79,
          "ts": "2026-12-16T16:46:44.385683+00:00",
          "total_files": 76,
          "indexed_files": 76,
          "skipped_files": 0,
          "total_chunks": 652,
          "embedded_chunks": 0,
          "indexed_paths": [
            ".gitignore",
            "AGENTS.md",
            "CHANGELOG",
            "CLAUDE.md",
            "CONTRIBUTING.md",
            "LICENSE",
            "Makefile",
            "README.md",
            "SECURITY.md",
            "pyproject.toml",
            "benchmarks/README.md",
            "benchmarks/_harness.py",
            "benchmarks/bench_group_comments.py",
            "benchmarks/bench_grouping.py",
            "benchmarks/bench_lexer_delimiters.py",
            "benchmarks/bench_reindent_offset.py",
            "benchmarks/bench_split_newlines.py",
            "docs/Makefile",
            "docs/source/analyzing.rst",
            "docs/source/api.rst",
            "docs/source/changes.rst",
            "docs/source/conf.py",
            "docs/source/extending.rst",
            "docs/source/index.rst",
            "docs/source/indices.rst",
            "docs/source/intro.rst",
            "docs/source/license.rst",
            "docs/source/ui.rst",
            "examples/column_defs_lowlevel.py",
            "examples/extract_table_names.py",
            "sqlparse/__init__.py",
            "sqlparse/__main__.py",
            "sqlparse/cli.py",
            "sqlparse/exceptions.py",
            "sqlparse/formatter.py",
            "sqlparse/keywords.py",
            "sqlparse/lexer.py",
            "sqlparse/sql.py",
            "sqlparse/tokens.py",
            "sqlparse/utils.py",
            "sqlparse/engine/__init__.py",
            "sqlparse/engine/filter_stack.py",
            "sqlparse/engine/grouping.py",
            "sqlparse/engine/statement_splitter.py",
            "sqlparse/filters/__init__.py",
            "sqlparse/filters/aligned_indent.py",
            "sqlparse/filters/others.py",
            "sqlparse/filters/output.py",
            "sqlparse/filters/reindent.py",
            "sqlparse/filters/right_margin.py",
            "sqlparse/filters/tokens.py",
            "tests/conftest.py",
            "tests/test_cli.py",
            "tests/test_dos_prevention.py",
            "tests/test_format.py",
            "tests/test_grouping.py",
            "tests/test_keywords.py",
            "tests/test_parse.py",
            "tests/test_split.py",
            "tests/test_tokenize.py",
            "tests/test_utils.py",
            "tests/files/_Make_DirEntry.sql",
            "tests/files/begintag.sql",
            "tests/files/begintag_2.sql",
            "tests/files/casewhen_procedure.sql",
            "tests/files/dashcomment.sql",
            "tests/files/encoding_utf8.sql",
            "tests/files/function.sql",
            "tests/files/function_psql.sql",
            "tests/files/function_psql2.sql",
            "tests/files/function_psql3.sql",
            "tests/files/function_psql4.sql",
            "tests/files/huge_select.sql",
            "tests/files/multiple_case_in_begin.sql",
            "tests/files/mysql_handler.sql",
            "tests/files/stream.sql"
          ],
          "deleted_paths": [],
          "truncated": false
        },
        {
          "step": "rag_dense_ranking",
          "seq": 80,
          "ts": "2026-12-16T16:47:41.667203+00:00",
          "model": "intfloat/multilingual-e5-small",
          "dimensions": 384,
          "count": 5,
          "embedded_chunks": 652,
          "top_files": [
            "sqlparse/__init__.py",
            "tests/test_parse.py",
            "README.md"
          ],
          "top_citations": [
            "sqlparse/__init__.py:L20-L29",
            "tests/test_parse.py:L75-L78",
            "sqlparse/__init__.py:L32-L43",
            "README.md:L73-L98",
            "tests/test_parse.py:L31-L33"
          ],
          "fusion": "rrf"
        },
        {
          "step": "rag_context",
          "seq": 81,
          "ts": "2026-12-16T16:47:41.714348+00:00",
          "passages": 8,
          "source_bytes": 6176
        },
        {
          "step": "llm_request",
          "seq": 82,
          "ts": "2026-12-16T16:47:41.716602+00:00",
          "provider": "openai_compatible",
          "model": "gemma-4-26b",
          "phase": "answer"
        },
        {
          "step": "llm_call",
          "seq": 83,
          "ts": "2026-12-16T16:47:42.344514+00:00",
          "model": "gemma-4-26b",
          "prompt_tokens": 2951,
          "completion_tokens": 39,
          "cost_usd": 0,
          "duration_ms": 627
        },
        {
          "step": "llm_response",
          "seq": 84,
          "ts": "2026-12-16T16:47:42.344939+00:00",
          "usage": {
            "prompt_tokens": 2951,
            "total_tokens": 2990,
            "completion_tokens": 39
          },
          "duration_ms": 628
        },
        {
          "step": "rag_retrieval",
          "seq": 85,
          "ts": "2026-12-16T16:47:42.346345+00:00",
          "fusion": "adaptive",
          "files_read": 4,
          "source_batches": 1,
          "retrieved_count": 1,
          "top_citations": [
            "sqlparse/__init__.py:L20-L31"
          ]
        },
        {
          "step": "rag_qa_finish",
          "seq": 86,
          "ts": "2026-12-16T16:47:42.348941+00:00",
          "answer": "The `parse` function is defined in `sqlparse/__init__.py` `sqlparse/__init__.py:L20-L31`.\n\nIt returns a `tuple` containing `sql.Statement` instances `sqlparse/__init__.py:L20-L31`.",
          "cited_files": [
            "sqlparse/__init__.py"
          ]
        },
        {
          "step": "run_summary",
          "seq": 87,
          "ts": "2026-12-16T16:47:42.348941+00:00",
          "duration_ms": 58174,
          "tokens": {
            "prompt": 2951,
            "completion": 39,
            "total": 2990
          },
          "cost_usd": 0,
          "tool_calls": 0,
          "llm_calls": 1,
          "status": "completed"
        }
      ],
      "citations": [
        {
          "file_path": "sqlparse/__init__.py",
          "start_line": 20,
          "end_line": 31,
          "snippet": "def parse(\n    sql: str, encoding: str | None = None\n) -> tuple[sql.Statement, ...]:\n    \"\"\"Parse sql and return a list of statements.\n\n    :param sql: A string containing one or more SQL statements.\n    :param encoding: The encoding of the statement (optional).\n    :returns: A tuple of :class:`~sqlparse.sql.Statement` instances.\n    \"\"\"\n    return tuple(parsestream(sql, encoding))\n\n"
        }
      ]
    }
  }
]
````

## Chấm độc lập, file và kết quả test

````json
{
  "status": "Đạt",
  "reasons": [],
  "metrics": {
    "ui_result_status": "completed",
    "actual_model_calls_in_parent_trace": 1,
    "unexpected_source_changes": [],
    "expected_span_hits": 1,
    "expected_spans": 1,
    "actual_dense_top5": [
      "sqlparse/__init__.py:L20-L29",
      "tests/test_parse.py:L75-L78",
      "sqlparse/__init__.py:L32-L43",
      "README.md:L73-L98",
      "tests/test_parse.py:L31-L33"
    ],
    "embedding_model": "intfloat/multilingual-e5-small",
    "embedded_chunks": 652,
    "live_recall_at_5": 1.0
  },
  "mode": "Actual UI outputs + independent acceptance/oracle checks",
  "raw_sha256": "1e94d8a9e688e8956ba04858110cc94f55877370bebb60a20cbb64f4f632a95c"
}
````

## Raw và trace

[chat-job.json](chat-job.json) · [chat-trace.json](chat-trace.json) · [final-score.json](final-score.json) · [fresh-result.json](fresh-result.json) · [initial-state.json](initial-state.json)

[Đầu vào](01-chat.png) · [Kết quả](02-result.png)
