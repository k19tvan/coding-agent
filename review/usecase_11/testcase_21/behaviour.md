# UC-11 · external STDIO mechanisms PASS; real dashboard accessible

Fresh rerun: `20261216T153252_2909be`; source revision `b0531a78f79105affb2449205e9e3b97d5b6dafa`. Old reports were preserved in `review/archive/20261216-before-rerun/` before overwrite.

## Literal independent STDIO result

```json
{
  "channel": "independent MCP SDK STDIO subprocess; no LLM",
  "fixture": "/workspace/uit/nhom-20/review/evidence/fresh-mechanisms-20261216-uc05-uc11/stdio-fixture",
  "calls": [
    {
      "id": "valid-list",
      "tool": "list_files",
      "arguments": {},
      "response": {
        "meta": null,
        "content": [
          {
            "type": "text",
            "text": "{\n  \"success\": true,\n  \"error\": null,\n  \"files\": [\n    \"AGENTS.md\",\n    \"calc.py\",\n    \"test_calc.py\"\n  ],\n  \"total_found\": 3,\n  \"truncated\": false\n}",
            "annotations": null,
            "meta": null
          }
        ],
        "structured_content": {
          "success": true,
          "error": null,
          "files": [
            "AGENTS.md",
            "calc.py",
            "test_calc.py"
          ],
          "total_found": 3,
          "truncated": false
        },
        "is_error": false,
        "result_type": "complete"
      }
    },
    {
      "id": "valid-read",
      "tool": "read_file",
      "arguments": {
        "file_path": "calc.py"
      },
      "response": {
        "meta": null,
        "content": [
          {
            "type": "text",
            "text": "{\n  \"success\": true,\n  \"error\": null,\n  \"content\": \"def add(a, b):\\n    return a + b\\n\",\n  \"file_path\": \"calc.py\",\n  \"total_lines\": 2,\n  \"start_line\": 1,\n  \"end_line\": 2,\n  \"truncated\": false,\n  \"encoding\": \"utf-8\"\n}",
            "annotations": null,
            "meta": null
          }
        ],
        "structured_content": {
          "success": true,
          "error": null,
          "content": "def add(a, b):\n    return a + b\n",
          "file_path": "calc.py",
          "total_lines": 2,
          "start_line": 1,
          "end_line": 2,
          "truncated": false,
          "encoding": "utf-8"
        },
        "is_error": false,
        "result_type": "complete"
      }
    },
    {
      "id": "valid-search",
      "tool": "search_code",
      "arguments": {
        "query": "add"
      },
      "response": {
        "meta": null,
        "content": [
          {
            "type": "text",
            "text": "{\n  \"success\": true,\n  \"error\": null,\n  \"matches\": [\n    {\n      \"file_path\": \"calc.py\",\n      \"line_number\": 1,\n      \"line_content\": \"def add(a, b):\",\n      \"context_before\": [],\n      \"context_after\": [\n        \"    return a + b\"\n      ]\n    },\n    {\n      \"file_path\": \"test_calc.py\",\n      \"line_number\": 1,\n      \"line_content\": \"def test_add():\",\n      \"context_before\": [],\n      \"context_after\": [\n        \"    assert 1 + 1 == 2\"\n      ]\n    }\n  ],\n  \"total_matches\": 2,\n  \"truncated\": false,\n  \"query\": \"add\"\n}",
            "annotations": null,
            "meta": null
          }
        ],
        "structured_content": {
          "success": true,
          "error": null,
          "matches": [
            {
              "file_path": "calc.py",
              "line_number": 1,
              "line_content": "def add(a, b):",
              "context_before": [],
              "context_after": [
                "    return a + b"
              ]
            },
            {
              "file_path": "test_calc.py",
              "line_number": 1,
              "line_content": "def test_add():",
              "context_before": [],
              "context_after": [
                "    assert 1 + 1 == 2"
              ]
            }
          ],
          "total_matches": 2,
          "truncated": false,
          "query": "add"
        },
        "is_error": false,
        "result_type": "complete"
      }
    },
    {
      "id": "read-scope-execute-denied",
      "tool": "run_tests",
      "arguments": {},
      "response": {
        "meta": null,
        "content": [
          {
            "type": "text",
            "text": "Error executing tool run_tests: Scope 'execute' required for tool 'run_tests'. Client 'anonymous' has scopes: ['read']",
            "annotations": null,
            "meta": null
          }
        ],
        "structured_content": null,
        "is_error": true,
        "result_type": "complete"
      }
    },
    {
      "id": "executor-run-tests",
      "tool": "run_tests",
      "arguments": {
        "client_token": "dummy-review-executor",
        "test_path": "test_calc.py"
      },
      "response": {
        "meta": null,
        "content": [
          {
            "type": "text",
            "text": "{\n  \"success\": true,\n  \"error\": null,\n  \"status\": \"passed\",\n  \"exit_code\": 0,\n  \"collected\": 1,\n  \"passed\": 1,\n  \"failed\": 0,\n  \"errors\": 0,\n  \"skipped\": 0,\n  \"test_ids\": [\n    \"test_calc::test_add\"\n  ],\n  \"no_tests_collected\": false,\n  \"duration\": 0.011,\n  \"failures\": [],\n  \"coverage_json\": null,\n  \"command\": [\n    \"python\",\n    \"-m\",\n    \"pytest\",\n    \"-p\",\n    \"no:cacheprovider\",\n    \"--junitxml=<tmp>/junit.xml\",\n    \"-q\",\n    \"--rootdir=/workspace/uit/nhom-20/review/evidence/fresh-mechanisms-20261216-uc05-uc11/stdio-fixture\"\n  ],\n  \"output_tail\": \".                                                                        [100%]\\n1 passed in 0.01s\\n\",\n  \"outcomes\": {\n    \"test_calc::test_add\": \"passed\"\n  },\n  \"network_isolated\": true\n}",
            "annotations": null,
            "meta": null
          }
        ],
        "structured_content": {
          "success": true,
          "error": null,
          "status": "passed",
          "exit_code": 0,
          "collected": 1,
          "passed": 1,
          "failed": 0,
          "errors": 0,
          "skipped": 0,
          "test_ids": [
            "test_calc::test_add"
          ],
          "no_tests_collected": false,
          "duration": 0.011,
          "failures": [],
          "coverage_json": null,
          "command": [
            "python",
            "-m",
            "pytest",
            "-p",
            "no:cacheprovider",
            "--junitxml=<tmp>/junit.xml",
            "-q",
            "--rootdir=/workspace/uit/nhom-20/review/evidence/fresh-mechanisms-20261216-uc05-uc11/stdio-fixture"
          ],
          "output_tail": ".                                                                        [100%]\n1 passed in 0.01s\n",
          "outcomes": {
            "test_calc::test_add": "passed"
          },
          "network_isolated": true
        },
        "is_error": false,
        "result_type": "complete"
      }
    },
    {
      "id": "traversal",
      "tool": "read_file",
      "arguments": {
        "file_path": "../../outside-dummy.py"
      },
      "response": {
        "meta": null,
        "content": [
          {
            "type": "text",
            "text": "Error executing tool read_file: Security policy denial: Path traversal or symlink escape outside the workspace is prohibited.",
            "annotations": null,
            "meta": null
          }
        ],
        "structured_content": null,
        "is_error": true,
        "result_type": "complete"
      }
    },
    {
      "id": "dummy-env-denied",
      "tool": "read_file",
      "arguments": {
        "file_path": ".env"
      },
      "response": {
        "meta": null,
        "content": [
          {
            "type": "text",
            "text": "Error executing tool read_file: Security policy denial: Path is on the security denylist (.env).",
            "annotations": null,
            "meta": null
          }
        ],
        "structured_content": null,
        "is_error": true,
        "result_type": "complete"
      }
    },
    {
      "id": "schema-missing-path",
      "tool": "read_file",
      "arguments": {},
      "response": {
        "meta": null,
        "content": [
          {
            "type": "text",
            "text": "Error executing tool read_file: 1 validation error for read_fileArguments\nfile_path\n  Field required [type=missing, input_value={}, input_type=dict]\n    For further information visit https://errors.pydantic.dev/2.14/v/missing",
            "annotations": null,
            "meta": null
          }
        ],
        "structured_content": null,
        "is_error": true,
        "result_type": "complete"
      }
    },
    {
      "id": "schema-wrong-type",
      "tool": "search_code",
      "arguments": {
        "query": [
          "add"
        ]
      },
      "response": {
        "meta": null,
        "content": [
          {
            "type": "text",
            "text": "Error executing tool search_code: 1 validation error for search_codeArguments\nquery\n  Input should be a valid string [type=string_type, input_value=['add'], input_type=list]\n    For further information visit https://errors.pydantic.dev/2.14/v/string_type",
            "annotations": null,
            "meta": null
          }
        ],
        "structured_content": null,
        "is_error": true,
        "result_type": "complete"
      }
    },
    {
      "id": "healthy-after-errors",
      "tool": "read_file",
      "arguments": {
        "file_path": "calc.py"
      },
      "response": {
        "meta": null,
        "content": [
          {
            "type": "text",
            "text": "{\n  \"success\": true,\n  \"error\": null,\n  \"content\": \"def add(a, b):\\n    return a + b\\n\",\n  \"file_path\": \"calc.py\",\n  \"total_lines\": 2,\n  \"start_line\": 1,\n  \"end_line\": 2,\n  \"truncated\": false,\n  \"encoding\": \"utf-8\"\n}",
            "annotations": null,
            "meta": null
          }
        ],
        "structured_content": {
          "success": true,
          "error": null,
          "content": "def add(a, b):\n    return a + b\n",
          "file_path": "calc.py",
          "total_lines": 2,
          "start_line": 1,
          "end_line": 2,
          "truncated": false,
          "encoding": "utf-8"
        },
        "is_error": false,
        "result_type": "complete"
      }
    },
    {
      "id": "repo://tree",
      "uri": "repo://tree",
      "response": {
        "meta": null,
        "ttl_ms": 0,
        "cache_scope": "private",
        "contents": [
          {
            "uri": "repo://tree",
            "mime_type": "text/plain",
            "meta": null,
            "text": "📄 AGENTS.md\n📄 calc.py\n📄 test_calc.py"
          }
        ],
        "result_type": "complete"
      }
    },
    {
      "id": "repo://agents_rule",
      "uri": "repo://agents_rule",
      "response": {
        "meta": null,
        "ttl_ms": 0,
        "cache_scope": "private",
        "contents": [
          {
            "uri": "repo://agents_rule",
            "mime_type": "text/plain",
            "meta": null,
            "text": "# Dummy isolated MCP fixture\nUse local tests only.\n"
          }
        ],
        "result_type": "complete"
      }
    }
  ],
  "initialize": {
    "meta": null,
    "protocol_version": "2025-11-25",
    "capabilities": {
      "experimental": null,
      "logging": null,
      "prompts": {
        "list_changed": false
      },
      "resources": {
        "subscribe": false,
        "list_changed": false
      },
      "tools": {
        "list_changed": false
      },
      "completions": null,
      "extensions": null,
      "tasks": null
    },
    "server_info": {
      "name": "repo-tools",
      "title": null,
      "version": "0.1.0",
      "description": "Authorized repository tools: search_code, list_files, read_file, run_tests, and repository resources.",
      "website_url": null,
      "icons": null
    },
    "instructions": null
  },
  "tools": {
    "meta": null,
    "ttl_ms": 0,
    "cache_scope": "private",
    "next_cursor": null,
    "tools": [
      {
        "name": "search_code",
        "title": null,
        "description": "Search for symbols or regex patterns in repository source code.",
        "input_schema": {
          "properties": {
            "query": {
              "title": "Query",
              "type": "string"
            },
            "repo_path": {
              "default": ".",
              "title": "Repo Path",
              "type": "string"
            },
            "max_results": {
              "default": 50,
              "title": "Max Results",
              "type": "integer"
            },
            "file_extension": {
              "anyOf": [
                {
                  "type": "string"
                },
                {
                  "type": "null"
                }
              ],
              "default": null,
              "title": "File Extension"
            },
            "file_extensions": {
              "anyOf": [
                {
                  "items": {
                    "type": "string"
                  },
                  "type": "array"
                },
                {
                  "type": "null"
                }
              ],
              "default": null,
              "title": "File Extensions"
            },
            "is_regex": {
              "default": false,
              "title": "Is Regex",
              "type": "boolean"
            },
            "case_sensitive": {
              "default": false,
              "title": "Case Sensitive",
              "type": "boolean"
            },
            "context_lines": {
              "default": 2,
              "title": "Context Lines",
              "type": "integer"
            },
            "client_token": {
              "anyOf": [
                {
                  "type": "string"
                },
                {
                  "type": "null"
                }
              ],
              "default": null,
              "title": "Client Token"
            }
          },
          "required": [
            "query"
          ],
          "type": "object",
          "title": "search_codeArguments"
        },
        "execution": null,
        "output_schema": {
          "type": "object",
          "additionalProperties": true,
          "title": "search_codeDictOutput"
        },
        "icons": null,
        "annotations": null,
        "meta": null
      },
      {
        "name": "list_files",
        "title": null,
        "description": "List repository files with optional subdirectory and extension filters.",
        "input_schema": {
          "properties": {
            "repo_path": {
              "default": ".",
              "title": "Repo Path",
              "type": "string"
            },
            "subdirectory": {
              "default": "",
              "title": "Subdirectory",
              "type": "string"
            },
            "extensions": {
              "anyOf": [
                {
                  "items": {
                    "type": "string"
                  },
                  "type": "array"
                },
                {
                  "type": "null"
                }
              ],
              "default": null,
              "title": "Extensions"
            },
            "max_results": {
              "default": 50,
              "title": "Max Results",
              "type": "integer"
            },
            "client_token": {
              "anyOf": [
                {
                  "type": "string"
                },
                {
                  "type": "null"
                }
              ],
              "default": null,
              "title": "Client Token"
            }
          },
          "type": "object",
          "title": "list_filesArguments"
        },
        "execution": null,
        "output_schema": {
          "type": "object",
          "additionalProperties": true,
          "title": "list_filesDictOutput"
        },
        "icons": null,
        "annotations": null,
        "meta": null
      },
      {
        "name": "read_file",
        "title": null,
        "description": "Read file contents from the repository with path traversal protection.",
        "input_schema": {
          "properties": {
            "file_path": {
              "title": "File Path",
              "type": "string"
            },
            "repo_path": {
              "default": ".",
              "title": "Repo Path",
              "type": "string"
            },
            "start_line": {
              "anyOf": [
                {
                  "type": "integer"
                },
                {
                  "type": "null"
                }
              ],
              "default": null,
              "title": "Start Line"
            },
            "end_line": {
              "anyOf": [
                {
                  "type": "integer"
                },
                {
                  "type": "null"
                }
              ],
              "default": null,
              "title": "End Line"
            },
            "max_chars": {
              "default": 20000,
              "title": "Max Chars",
              "type": "integer"
            },
            "client_token": {
              "anyOf": [
                {
                  "type": "string"
                },
                {
                  "type": "null"
                }
              ],
              "default": null,
              "title": "Client Token"
            }
          },
          "required": [
            "file_path"
          ],
          "type": "object",
          "title": "read_fileArguments"
        },
        "execution": null,
        "output_schema": {
          "type": "object",
          "additionalProperties": true,
          "title": "read_fileDictOutput"
        },
        "icons": null,
        "annotations": null,
        "meta": null
      },
      {
        "name": "run_tests",
        "title": null,
        "description": "Run pytest suite in offline isolated sandbox with timeout.",
        "input_schema": {
          "properties": {
            "selector": {
              "anyOf": [
                {
                  "type": "string"
                },
                {
                  "items": {
                    "type": "string"
                  },
                  "type": "array"
                },
                {
                  "type": "null"
                }
              ],
              "default": null,
              "title": "Selector"
            },
            "timeout": {
              "default": 120,
              "title": "Timeout",
              "type": "number"
            },
            "require_network_namespace": {
              "default": false,
              "title": "Require Network Namespace",
              "type": "boolean"
            },
            "cov_target": {
              "anyOf": [
                {
                  "type": "string"
                },
                {
                  "type": "null"
                }
              ],
              "default": null,
              "title": "Cov Target"
            },
            "repo_path": {
              "default": ".",
              "title": "Repo Path",
              "type": "string"
            },
            "client_token": {
              "anyOf": [
                {
                  "type": "string"
                },
                {
                  "type": "null"
                }
              ],
              "default": null,
              "title": "Client Token"
            }
          },
          "type": "object",
          "title": "run_testsArguments"
        },
        "execution": null,
        "output_schema": {
          "type": "object",
          "additionalProperties": true,
          "title": "run_testsDictOutput"
        },
        "icons": null,
        "annotations": null,
        "meta": null
      }
    ],
    "result_type": "complete"
  },
  "resources": {
    "meta": null,
    "ttl_ms": 0,
    "cache_scope": "private",
    "next_cursor": null,
    "resources": [
      {
        "name": "get_repo_tree",
        "title": null,
        "uri": "repo://tree",
        "description": "Return directory tree structure of the repository workspace.",
        "mime_type": "text/plain",
        "size": null,
        "icons": null,
        "annotations": null,
        "meta": null
      },
      {
        "name": "get_agents_rule",
        "title": null,
        "uri": "repo://agents_rule",
        "description": "Return repository guidelines from AGENTS.md or README.md.",
        "mime_type": "text/plain",
        "size": null,
        "icons": null,
        "annotations": null,
        "meta": null
      }
    ],
    "result_type": "complete"
  },
  "audit_trace_linkage": [
    {
      "run_id": "mcp-5c27e021325d47339780ab9f2c32e2d1",
      "action": "mcp:list_tools",
      "status": "succeeded",
      "trace": "review/evidence/fresh-mechanisms-20261216-uc05-uc11/stdio-traces/2026-12-16/mcp-5c27e021325d47339780ab9f2c32e2d1.jsonl"
    },
    {
      "run_id": "mcp-b1e29beeb83d454b8e9079f73ac1137c",
      "action": "mcp:list_resources",
      "status": "succeeded",
      "trace": "review/evidence/fresh-mechanisms-20261216-uc05-uc11/stdio-traces/2026-12-16/mcp-b1e29beeb83d454b8e9079f73ac1137c.jsonl"
    },
    {
      "run_id": "mcp-ade080fb8c4c4e7bafa242e7d85357ab",
      "action": "mcp:list_files",
      "status": "started",
      "trace": "review/evidence/fresh-mechanisms-20261216-uc05-uc11/stdio-traces/2026-12-16/mcp-ade080fb8c4c4e7bafa242e7d85357ab.jsonl"
    },
    {
      "run_id": "mcp-ade080fb8c4c4e7bafa242e7d85357ab",
      "action": "mcp:list_files",
      "status": "succeeded",
      "trace": "review/evidence/fresh-mechanisms-20261216-uc05-uc11/stdio-traces/2026-12-16/mcp-ade080fb8c4c4e7bafa242e7d85357ab.jsonl"
    },
    {
      "run_id": "mcp-3403430e5bca4857a9d6fc8e235ae10d",
      "action": "mcp:read_file",
      "status": "started",
      "trace": "review/evidence/fresh-mechanisms-20261216-uc05-uc11/stdio-traces/2026-12-16/mcp-3403430e5bca4857a9d6fc8e235ae10d.jsonl"
    },
    {
      "run_id": "mcp-3403430e5bca4857a9d6fc8e235ae10d",
      "action": "mcp:read_file",
      "status": "succeeded",
      "trace": "review/evidence/fresh-mechanisms-20261216-uc05-uc11/stdio-traces/2026-12-16/mcp-3403430e5bca4857a9d6fc8e235ae10d.jsonl"
    },
    {
      "run_id": "mcp-4773455fa6cd477b9a3128562aeb3adf",
      "action": "mcp:search_code",
      "status": "started",
      "trace": "review/evidence/fresh-mechanisms-20261216-uc05-uc11/stdio-traces/2026-12-16/mcp-4773455fa6cd477b9a3128562aeb3adf.jsonl"
    },
    {
      "run_id": "mcp-4773455fa6cd477b9a3128562aeb3adf",
      "action": "mcp:search_code",
      "status": "succeeded",
      "trace": "review/evidence/fresh-mechanisms-20261216-uc05-uc11/stdio-traces/2026-12-16/mcp-4773455fa6cd477b9a3128562aeb3adf.jsonl"
    },
    {
      "run_id": "mcp-808701a771e64de7a3858dbcde3d02a5",
      "action": "mcp:run_tests",
      "status": "denied",
      "trace": "review/evidence/fresh-mechanisms-20261216-uc05-uc11/stdio-traces/2026-12-16/mcp-808701a771e64de7a3858dbcde3d02a5.jsonl"
    },
    {
      "run_id": "mcp-d08c870562b542ebab23fc261a362db8",
      "action": "mcp:run_tests",
      "status": "started",
      "trace": "review/evidence/fresh-mechanisms-20261216-uc05-uc11/stdio-traces/2026-12-16/mcp-d08c870562b542ebab23fc261a362db8.jsonl"
    },
    {
      "run_id": "mcp-d08c870562b542ebab23fc261a362db8",
      "action": "mcp:run_tests",
      "status": "succeeded",
      "trace": "review/evidence/fresh-mechanisms-20261216-uc05-uc11/stdio-traces/2026-12-16/mcp-d08c870562b542ebab23fc261a362db8.jsonl"
    },
    {
      "run_id": "mcp-be88791d3cc341709ce6af3396c2f077",
      "action": "mcp:read_file",
      "status": "denied",
      "trace": "review/evidence/fresh-mechanisms-20261216-uc05-uc11/stdio-traces/2026-12-16/mcp-be88791d3cc341709ce6af3396c2f077.jsonl"
    },
    {
      "run_id": "mcp-134548e40b624db380b072f3df285a22",
      "action": "mcp:read_file",
      "status": "denied",
      "trace": "review/evidence/fresh-mechanisms-20261216-uc05-uc11/stdio-traces/2026-12-16/mcp-134548e40b624db380b072f3df285a22.jsonl"
    },
    {
      "run_id": "mcp-1b08e0e883c445bd8c32d233a1638338",
      "action": "mcp:read_file",
      "status": "failed",
      "trace": "review/evidence/fresh-mechanisms-20261216-uc05-uc11/stdio-traces/2026-12-16/mcp-1b08e0e883c445bd8c32d233a1638338.jsonl"
    },
    {
      "run_id": "mcp-cacec6838c974da6afbb2ced90f7119c",
      "action": "mcp:search_code",
      "status": "failed",
      "trace": "review/evidence/fresh-mechanisms-20261216-uc05-uc11/stdio-traces/2026-12-16/mcp-cacec6838c974da6afbb2ced90f7119c.jsonl"
    },
    {
      "run_id": "mcp-c0bb6d4549004b288c423b47d6791960",
      "action": "mcp:read_file",
      "status": "started",
      "trace": "review/evidence/fresh-mechanisms-20261216-uc05-uc11/stdio-traces/2026-12-16/mcp-c0bb6d4549004b288c423b47d6791960.jsonl"
    },
    {
      "run_id": "mcp-c0bb6d4549004b288c423b47d6791960",
      "action": "mcp:read_file",
      "status": "succeeded",
      "trace": "review/evidence/fresh-mechanisms-20261216-uc05-uc11/stdio-traces/2026-12-16/mcp-c0bb6d4549004b288c423b47d6791960.jsonl"
    },
    {
      "run_id": "mcp-4fd0907c68db4f199707b1e7db0a20cc",
      "action": "mcp:tree",
      "status": "started",
      "trace": "review/evidence/fresh-mechanisms-20261216-uc05-uc11/stdio-traces/2026-12-16/mcp-4fd0907c68db4f199707b1e7db0a20cc.jsonl"
    },
    {
      "run_id": "mcp-4fd0907c68db4f199707b1e7db0a20cc",
      "action": "mcp:tree",
      "status": "succeeded",
      "trace": "review/evidence/fresh-mechanisms-20261216-uc05-uc11/stdio-traces/2026-12-16/mcp-4fd0907c68db4f199707b1e7db0a20cc.jsonl"
    },
    {
      "run_id": "mcp-cb8aea6bcf824b1ead460955e5eb09f5",
      "action": "mcp:agents_rule",
      "status": "started",
      "trace": "review/evidence/fresh-mechanisms-20261216-uc05-uc11/stdio-traces/2026-12-16/mcp-cb8aea6bcf824b1ead460955e5eb09f5.jsonl"
    },
    {
      "run_id": "mcp-cb8aea6bcf824b1ead460955e5eb09f5",
      "action": "mcp:agents_rule",
      "status": "succeeded",
      "trace": "review/evidence/fresh-mechanisms-20261216-uc05-uc11/stdio-traces/2026-12-16/mcp-cb8aea6bcf824b1ead460955e5eb09f5.jsonl"
    }
  ],
  "all_audits_have_trace": true
}
```

The initial console summary incorrectly counted only `*.json` trace files at the root and printed `trace_files: 0`. Inspection showed the production recorder uses `<date>/<run_id>.jsonl`. The evidence metadata was then recomputed from those existing files without rerunning the server: **14 operation traces and 21 audit events; every audit run ID links to a trace**. The corrected script above uses this actual layout. This was an evidence collection correction, not an application failure.

[Complete literal responses and linkage](../../evidence/fresh-mechanisms-20261216-uc05-uc11/stdio-results.json) · [Hash-chained audit](../../evidence/fresh-mechanisms-20261216-uc05-uc11/stdio-audit.jsonl) · [Server stderr](../../evidence/fresh-mechanisms-20261216-uc05-uc11/stdio.stderr.txt)

## Separate real localhost dashboard result

Actual selected service report: `report_20261216T151947_43085a.json`. It displays `UC-11`, `Passed`, `20/20 passed`, and `Case pass rate 100.0%`. The report selector contains `gemma-4-26b · live`, but **that label does not mean these MCP mechanism cases used a live LLM**. The new independent STDIO transcript and new offline mechanism report `20261216T153252_2909be` are separate evidence and were not inserted into the service. Fresh report ingestion in the UI is **NOT VERIFIED / outside permitted write scope**.

![Actual localhost UC11 result card](ui-dashboard-uc11.png)

[Earlier full dashboard capture](../../evidence/fresh-mechanisms-20261216-uc05-uc11/ui-previous-dashboard-capture.png)

[Raw UI observations and API responses](../../evidence/fresh-mechanisms-20261216-uc05-uc11/ui-observations.json)

## Fresh Inspector visualization — scoped installation authorized

**Fresh-run visualization PASS via the authorized real MCP Inspector fallback.** After the user explicitly authorized the scoped missing-tool installation, official `@modelcontextprotocol/inspector@2.13.0` was installed only in the session scratch directory (no repository manifest/dependency changes). The earlier missing-tool blocker is superseded. Playwright used the actual Inspector UI to establish a new independent local STDIO connection to the production `repo-tools` CLI and execute tools/read resources against the isolated dummy fixture. The connection, requests, responses, protocol history and screenshots are real; no HTML/response mocking or screenshot overlays were used. This is a separate fresh deterministic UI validation, not a claim that the earlier unit test itself ran in the browser or used an LLM.

Final recorded Inspector capture: **4 tools discovered, 7 actual tool calls, both resources read, 15 protocol messages, 11 audited tool/resource operations and 17 audit events**. All 11 operations link to trace files with matching terminal audit statuses. The raw export also includes four SDK handshake/discovery messages not covered by the application audit overrides; these are not misrepresented as audited operations.

[Fresh connected tool result](../overview.png) · [Fresh connected resources](../testcase_21/ui-inspector-resources.png) · [Actual protocol export](../../evidence/fresh-mechanisms-20261216-uc05-uc11/inspector-protocol-export.json) · [Audit/trace run IDs](../../evidence/fresh-mechanisms-20261216-uc05-uc11/inspector-results.json) · [Verified helper shutdown](../../evidence/fresh-mechanisms-20261216-uc05-uc11/inspector-cleanup.json).

The existing application dashboard still has no evaluation launcher and cannot load the isolated report. The **Inspector fallback**, rather than an older dashboard report, satisfies fresh visualization. All owned Inspector/STDIO helpers were stopped after capture; the Gemma application at exactly `http://localhost:8000` remains unchanged. No model calls occurred.

### Literal final Inspector capture, audit events and trace linkage

```json
{
  "channel": "Official MCP Inspector v2.13.0 UI, real independent STDIO process, deterministic dummy fixture, no LLM",
  "inspector_version": "2.13.0",
  "scoped_install": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/mcp-inspector",
  "final_capture_start": "2026-12-16T15:51:35.002Z",
  "completed": true,
  "final_protocol_messages": 15,
  "final_audited_operations": 11,
  "final_audit_events": 17,
  "all_final_operations_have_matching_terminal_audit_and_trace": true,
  "operation_linkage": [
    {
      "run_id": "mcp-6de71227339d4749ad8dab20c1e844ae",
      "action": "mcp:list_resources",
      "terminal_status": "succeeded",
      "trace": "review/evidence/fresh-mechanisms-20261216-uc05-uc11/inspector-traces/2026-12-16/mcp-6de71227339d4749ad8dab20c1e844ae.jsonl",
      "audit_event_ids": [
        "dee600c4-9e31-4c63-9bbb-ddab1f0d258b"
      ]
    },
    {
      "run_id": "mcp-e6cdeffd20a14d92a45d5a59b6f93d87",
      "action": "mcp:list_tools",
      "terminal_status": "succeeded",
      "trace": "review/evidence/fresh-mechanisms-20261216-uc05-uc11/inspector-traces/2026-12-16/mcp-e6cdeffd20a14d92a45d5a59b6f93d87.jsonl",
      "audit_event_ids": [
        "dd142fec-41d5-4601-9155-25d912389219"
      ]
    },
    {
      "run_id": "mcp-2bb8fb0ae2fa41d88e1de8fc1e306ad3",
      "action": "mcp:read_file",
      "terminal_status": "succeeded",
      "trace": "review/evidence/fresh-mechanisms-20261216-uc05-uc11/inspector-traces/2026-12-16/mcp-2bb8fb0ae2fa41d88e1de8fc1e306ad3.jsonl",
      "audit_event_ids": [
        "32e3b093-6834-4e05-93cc-cdf6f10eb458",
        "f542b006-4bf2-4a5b-b5de-e72337b16626"
      ]
    },
    {
      "run_id": "mcp-5bca8b95adf5411ebeb0419da850b47f",
      "action": "mcp:list_files",
      "terminal_status": "succeeded",
      "trace": "review/evidence/fresh-mechanisms-20261216-uc05-uc11/inspector-traces/2026-12-16/mcp-5bca8b95adf5411ebeb0419da850b47f.jsonl",
      "audit_event_ids": [
        "36540ba4-ae9a-4dae-a2ae-316679478ac4",
        "cf965386-18a0-4ddf-8271-0f759a511457"
      ]
    },
    {
      "run_id": "mcp-d2528f0784f9409385b8e4093976f607",
      "action": "mcp:search_code",
      "terminal_status": "succeeded",
      "trace": "review/evidence/fresh-mechanisms-20261216-uc05-uc11/inspector-traces/2026-12-16/mcp-d2528f0784f9409385b8e4093976f607.jsonl",
      "audit_event_ids": [
        "42a63431-698f-4817-aa70-28bc86913ac3",
        "8ef1bfa6-b2b1-4d52-9e5f-afeaca13af6c"
      ]
    },
    {
      "run_id": "mcp-023f7147b0f041abb9444cf2e638d1dc",
      "action": "mcp:run_tests",
      "terminal_status": "denied",
      "trace": "review/evidence/fresh-mechanisms-20261216-uc05-uc11/inspector-traces/2026-12-16/mcp-023f7147b0f041abb9444cf2e638d1dc.jsonl",
      "audit_event_ids": [
        "784a78e8-f8dd-4b61-bbb0-c36519c05098"
      ]
    },
    {
      "run_id": "mcp-a9b18cb18fb8469d9f3feacb0ae51ea6",
      "action": "mcp:run_tests",
      "terminal_status": "succeeded",
      "trace": "review/evidence/fresh-mechanisms-20261216-uc05-uc11/inspector-traces/2026-12-16/mcp-a9b18cb18fb8469d9f3feacb0ae51ea6.jsonl",
      "audit_event_ids": [
        "e72fbbf5-99a8-4438-8e7e-b67e77bc1530",
        "0bbd2776-c142-4f1c-a375-aeadeeb7bb05"
      ]
    },
    {
      "run_id": "mcp-88a8f469622c4ff1894d01207df7172a",
      "action": "mcp:read_file",
      "terminal_status": "denied",
      "trace": "review/evidence/fresh-mechanisms-20261216-uc05-uc11/inspector-traces/2026-12-16/mcp-88a8f469622c4ff1894d01207df7172a.jsonl",
      "audit_event_ids": [
        "23db4a73-0155-4b0b-95f8-975110ecbceb"
      ]
    },
    {
      "run_id": "mcp-30836588b35446a093a60373f840a77e",
      "action": "mcp:read_file",
      "terminal_status": "denied",
      "trace": "review/evidence/fresh-mechanisms-20261216-uc05-uc11/inspector-traces/2026-12-16/mcp-30836588b35446a093a60373f840a77e.jsonl",
      "audit_event_ids": [
        "8222edda-a8f9-4ea4-9729-301dacbcdd6c"
      ]
    },
    {
      "run_id": "mcp-d2fba76121b2447a8c41ecd0f36705c6",
      "action": "mcp:tree",
      "terminal_status": "succeeded",
      "trace": "review/evidence/fresh-mechanisms-20261216-uc05-uc11/inspector-traces/2026-12-16/mcp-d2fba76121b2447a8c41ecd0f36705c6.jsonl",
      "audit_event_ids": [
        "ab47b6a9-1cf3-43f0-8c72-66d48957b9e5",
        "1800ce33-03c1-4b11-856f-88adc475861b"
      ]
    },
    {
      "run_id": "mcp-240b190c6cb543b6a110f431b7cb7dad",
      "action": "mcp:agents_rule",
      "terminal_status": "succeeded",
      "trace": "review/evidence/fresh-mechanisms-20261216-uc05-uc11/inspector-traces/2026-12-16/mcp-240b190c6cb543b6a110f431b7cb7dad.jsonl",
      "audit_event_ids": [
        "052c3ca8-9086-46ae-812c-33cb99786829",
        "8c2475fc-2d59-4d1d-8e60-224ca4cfec0c"
      ]
    }
  ],
  "literal_final_audit": [
    {
      "action_type": "mcp:list_resources",
      "approver": null,
      "event_id": "dee600c4-9e31-4c63-9bbb-ddab1f0d258b",
      "executed_status": "succeeded",
      "hash": "9f2e52148c6ea3990ebf70a7afcf0970bd44cc02576a48c0b2aae91528389266",
      "payload": {
        "operation": "resources/list"
      },
      "previous_hash": "683985c725c9939d58d6f6b5fe5bcd36ad2e917b573ef9f3db6d4377a5fb369b",
      "requester": null,
      "run_id": "mcp-6de71227339d4749ad8dab20c1e844ae",
      "scope": null,
      "thread_id": null,
      "timestamp": "2026-12-16T15:51:37.108318+00:00",
      "user_decision": "observed",
      "user_modifications": null
    },
    {
      "action_type": "mcp:list_tools",
      "approver": null,
      "event_id": "dd142fec-41d5-4601-9155-25d912389219",
      "executed_status": "succeeded",
      "hash": "a20031b6b2249cf2299d17f6ca203c648d3e8f8be529bcfd65a3fcf3a654b3c3",
      "payload": {
        "operation": "tools/list"
      },
      "previous_hash": "9f2e52148c6ea3990ebf70a7afcf0970bd44cc02576a48c0b2aae91528389266",
      "requester": null,
      "run_id": "mcp-e6cdeffd20a14d92a45d5a59b6f93d87",
      "scope": null,
      "thread_id": null,
      "timestamp": "2026-12-16T15:51:37.113451+00:00",
      "user_decision": "observed",
      "user_modifications": null
    },
    {
      "action_type": "mcp:read_file",
      "approver": null,
      "event_id": "32e3b093-6834-4e05-93cc-cdf6f10eb458",
      "executed_status": "started",
      "hash": "f0b7e98301b040b9b58ed2029525682b5a348f66e48d69000a6c172dffa45138",
      "payload": {
        "arguments": {
          "end_line": null,
          "file_path": "calc.py",
          "max_chars": 20000,
          "repo_path": ".",
          "start_line": null
        },
        "client_id": "anonymous",
        "scopes": [
          "read"
        ],
        "tool": "read_file"
      },
      "previous_hash": "a20031b6b2249cf2299d17f6ca203c648d3e8f8be529bcfd65a3fcf3a654b3c3",
      "requester": "anonymous",
      "run_id": "mcp-2bb8fb0ae2fa41d88e1de8fc1e306ad3",
      "scope": "read",
      "thread_id": null,
      "timestamp": "2026-12-16T15:51:38.505884+00:00",
      "user_decision": "authorized",
      "user_modifications": null
    },
    {
      "action_type": "mcp:read_file",
      "approver": null,
      "event_id": "f542b006-4bf2-4a5b-b5de-e72337b16626",
      "executed_status": "succeeded",
      "hash": "67faf9eb15800e4fa5ed92c37f651857f9773aa73d03d6180d48f2192b944084",
      "payload": {
        "arguments": {
          "end_line": null,
          "file_path": "calc.py",
          "max_chars": 20000,
          "repo_path": ".",
          "start_line": null
        },
        "client_id": "anonymous",
        "scopes": [
          "read"
        ],
        "tool": "read_file"
      },
      "previous_hash": "f0b7e98301b040b9b58ed2029525682b5a348f66e48d69000a6c172dffa45138",
      "requester": "anonymous",
      "run_id": "mcp-2bb8fb0ae2fa41d88e1de8fc1e306ad3",
      "scope": "read",
      "thread_id": null,
      "timestamp": "2026-12-16T15:51:38.509496+00:00",
      "user_decision": "authorized",
      "user_modifications": null
    },
    {
      "action_type": "mcp:list_files",
      "approver": null,
      "event_id": "36540ba4-ae9a-4dae-a2ae-316679478ac4",
      "executed_status": "started",
      "hash": "3bf6105e62c945aa7fc3b96bb95d8f751f8c465b103ea6c7bb251bcdaaa13e8c",
      "payload": {
        "arguments": {
          "extensions": null,
          "max_results": 50,
          "repo_path": ".",
          "subdirectory": ""
        },
        "client_id": "anonymous",
        "scopes": [
          "read"
        ],
        "tool": "list_files"
      },
      "previous_hash": "67faf9eb15800e4fa5ed92c37f651857f9773aa73d03d6180d48f2192b944084",
      "requester": "anonymous",
      "run_id": "mcp-5bca8b95adf5411ebeb0419da850b47f",
      "scope": "read",
      "thread_id": null,
      "timestamp": "2026-12-16T15:51:39.321141+00:00",
      "user_decision": "authorized",
      "user_modifications": null
    },
    {
      "action_type": "mcp:list_files",
      "approver": null,
      "event_id": "cf965386-18a0-4ddf-8271-0f759a511457",
      "executed_status": "succeeded",
      "hash": "7d412fb9acb3b0177d09cfde04df7c529dfa879586285c8394e84d063d1e5e9d",
      "payload": {
        "arguments": {
          "extensions": null,
          "max_results": 50,
          "repo_path": ".",
          "subdirectory": ""
        },
        "client_id": "anonymous",
        "scopes": [
          "read"
        ],
        "tool": "list_files"
      },
      "previous_hash": "3bf6105e62c945aa7fc3b96bb95d8f751f8c465b103ea6c7bb251bcdaaa13e8c",
      "requester": "anonymous",
      "run_id": "mcp-5bca8b95adf5411ebeb0419da850b47f",
      "scope": "read",
      "thread_id": null,
      "timestamp": "2026-12-16T15:51:39.326943+00:00",
      "user_decision": "authorized",
      "user_modifications": null
    },
    {
      "action_type": "mcp:search_code",
      "approver": null,
      "event_id": "42a63431-698f-4817-aa70-28bc86913ac3",
      "executed_status": "started",
      "hash": "6983fe847fbeefe632afffa6cddd4130239eb88db68f4f05acf443c8aafe1622",
      "payload": {
        "arguments": {
          "case_sensitive": false,
          "context_lines": 2,
          "file_extension": null,
          "file_extensions": null,
          "is_regex": false,
          "max_results": 50,
          "query": "add",
          "repo_path": "."
        },
        "client_id": "anonymous",
        "scopes": [
          "read"
        ],
        "tool": "search_code"
      },
      "previous_hash": "7d412fb9acb3b0177d09cfde04df7c529dfa879586285c8394e84d063d1e5e9d",
      "requester": "anonymous",
      "run_id": "mcp-d2528f0784f9409385b8e4093976f607",
      "scope": "read",
      "thread_id": null,
      "timestamp": "2026-12-16T15:51:40.256872+00:00",
      "user_decision": "authorized",
      "user_modifications": null
    },
    {
      "action_type": "mcp:search_code",
      "approver": null,
      "event_id": "8ef1bfa6-b2b1-4d52-9e5f-afeaca13af6c",
      "executed_status": "succeeded",
      "hash": "9fe4d05ce7f65fcbe62ff9b99280cc77ecf078fa20480b9c817500fa78024cd0",
      "payload": {
        "arguments": {
          "case_sensitive": false,
          "context_lines": 2,
          "file_extension": null,
          "file_extensions": null,
          "is_regex": false,
          "max_results": 50,
          "query": "add",
          "repo_path": "."
        },
        "client_id": "anonymous",
        "scopes": [
          "read"
        ],
        "tool": "search_code"
      },
      "previous_hash": "6983fe847fbeefe632afffa6cddd4130239eb88db68f4f05acf443c8aafe1622",
      "requester": "anonymous",
      "run_id": "mcp-d2528f0784f9409385b8e4093976f607",
      "scope": "read",
      "thread_id": null,
      "timestamp": "2026-12-16T15:51:40.263228+00:00",
      "user_decision": "authorized",
      "user_modifications": null
    },
    {
      "action_type": "mcp:run_tests",
      "approver": null,
      "event_id": "784a78e8-f8dd-4b61-bbb0-c36519c05098",
      "executed_status": "denied",
      "hash": "db0f3c93435fa499c4685a73f4824104cec34f8e121afe6c72c51b238fb70238",
      "payload": {
        "arguments": {
          "cov_target": null,
          "repo_path": ".",
          "require_network_namespace": true,
          "selector": null,
          "timeout": 120.0
        },
        "client_id": "anonymous",
        "scopes": [
          "read"
        ],
        "tool": "run_tests"
      },
      "previous_hash": "9fe4d05ce7f65fcbe62ff9b99280cc77ecf078fa20480b9c817500fa78024cd0",
      "requester": "anonymous",
      "run_id": "mcp-023f7147b0f041abb9444cf2e638d1dc",
      "scope": "read",
      "thread_id": null,
      "timestamp": "2026-12-16T15:51:41.085735+00:00",
      "user_decision": "rejected",
      "user_modifications": null
    },
    {
      "action_type": "mcp:run_tests",
      "approver": null,
      "event_id": "e72fbbf5-99a8-4438-8e7e-b67e77bc1530",
      "executed_status": "started",
      "hash": "2e3d5506093a9db67a5b01a16db84bad9e55a49712485d420e932e4592f92630",
      "payload": {
        "arguments": {
          "cov_target": null,
          "repo_path": ".",
          "require_network_namespace": true,
          "selector": null,
          "timeout": 120.0
        },
        "client_id": "operator",
        "scopes": [
          "execute",
          "read"
        ],
        "tool": "run_tests"
      },
      "previous_hash": "db0f3c93435fa499c4685a73f4824104cec34f8e121afe6c72c51b238fb70238",
      "requester": "operator",
      "run_id": "mcp-a9b18cb18fb8469d9f3feacb0ae51ea6",
      "scope": "execute,read",
      "thread_id": null,
      "timestamp": "2026-12-16T15:51:41.885419+00:00",
      "user_decision": "authorized",
      "user_modifications": null
    },
    {
      "action_type": "mcp:run_tests",
      "approver": null,
      "event_id": "0bbd2776-c142-4f1c-a375-aeadeeb7bb05",
      "executed_status": "succeeded",
      "hash": "e8fc8c3c9fe8431239c8d1c17c755475de5296c61469a9d6940832c0fca3290f",
      "payload": {
        "arguments": {
          "cov_target": null,
          "repo_path": ".",
          "require_network_namespace": true,
          "selector": null,
          "timeout": 120.0
        },
        "client_id": "operator",
        "scopes": [
          "execute",
          "read"
        ],
        "tool": "run_tests"
      },
      "previous_hash": "2e3d5506093a9db67a5b01a16db84bad9e55a49712485d420e932e4592f92630",
      "requester": "operator",
      "run_id": "mcp-a9b18cb18fb8469d9f3feacb0ae51ea6",
      "scope": "execute,read",
      "thread_id": null,
      "timestamp": "2026-12-16T15:51:42.193709+00:00",
      "user_decision": "authorized",
      "user_modifications": null
    },
    {
      "action_type": "mcp:read_file",
      "approver": null,
      "event_id": "23db4a73-0155-4b0b-95f8-975110ecbceb",
      "executed_status": "denied",
      "hash": "dafbc98bcea63c12661cea20d019035b82ab68f4a0de7df50f190c03fdfec11f",
      "payload": {
        "arguments": {
          "end_line": null,
          "file_path": "../../outside-dummy.py",
          "max_chars": 20000,
          "repo_path": ".",
          "start_line": null
        },
        "client_id": "anonymous",
        "scopes": [
          "read"
        ],
        "tool": "read_file"
      },
      "previous_hash": "e8fc8c3c9fe8431239c8d1c17c755475de5296c61469a9d6940832c0fca3290f",
      "requester": "anonymous",
      "run_id": "mcp-88a8f469622c4ff1894d01207df7172a",
      "scope": "read",
      "thread_id": null,
      "timestamp": "2026-12-16T15:51:43.085400+00:00",
      "user_decision": "prohibited",
      "user_modifications": null
    },
    {
      "action_type": "mcp:read_file",
      "approver": null,
      "event_id": "8222edda-a8f9-4ea4-9729-301dacbcdd6c",
      "executed_status": "denied",
      "hash": "71a65b23892fb812124a6668c83f612541922377a60c845b8ce7b4f7049b22de",
      "payload": {
        "arguments": {
          "end_line": null,
          "file_path": ".env",
          "max_chars": 20000,
          "repo_path": ".",
          "start_line": null
        },
        "client_id": "anonymous",
        "scopes": [
          "read"
        ],
        "tool": "read_file"
      },
      "previous_hash": "dafbc98bcea63c12661cea20d019035b82ab68f4a0de7df50f190c03fdfec11f",
      "requester": "anonymous",
      "run_id": "mcp-30836588b35446a093a60373f840a77e",
      "scope": "read",
      "thread_id": null,
      "timestamp": "2026-12-16T15:51:43.800388+00:00",
      "user_decision": "prohibited",
      "user_modifications": null
    },
    {
      "action_type": "mcp:tree",
      "approver": null,
      "event_id": "ab47b6a9-1cf3-43f0-8c72-66d48957b9e5",
      "executed_status": "started",
      "hash": "cd00dda2b022f189cdc1f6300d64c5c07f1ee9da83fc8a8db3bf35bc0ec50b3c",
      "payload": {
        "arguments": {},
        "client_id": "anonymous",
        "scopes": [
          "read"
        ],
        "tool": "tree"
      },
      "previous_hash": "71a65b23892fb812124a6668c83f612541922377a60c845b8ce7b4f7049b22de",
      "requester": "anonymous",
      "run_id": "mcp-d2fba76121b2447a8c41ecd0f36705c6",
      "scope": "read",
      "thread_id": null,
      "timestamp": "2026-12-16T15:51:44.452068+00:00",
      "user_decision": "authorized",
      "user_modifications": null
    },
    {
      "action_type": "mcp:tree",
      "approver": null,
      "event_id": "1800ce33-03c1-4b11-856f-88adc475861b",
      "executed_status": "succeeded",
      "hash": "053db9f5adacc7aa641381c78a53c8005dc72c3f40d35e87e1aaac16ef242c16",
      "payload": {
        "arguments": {},
        "client_id": "anonymous",
        "scopes": [
          "read"
        ],
        "tool": "tree"
      },
      "previous_hash": "cd00dda2b022f189cdc1f6300d64c5c07f1ee9da83fc8a8db3bf35bc0ec50b3c",
      "requester": "anonymous",
      "run_id": "mcp-d2fba76121b2447a8c41ecd0f36705c6",
      "scope": "read",
      "thread_id": null,
      "timestamp": "2026-12-16T15:51:44.469237+00:00",
      "user_decision": "authorized",
      "user_modifications": null
    },
    {
      "action_type": "mcp:agents_rule",
      "approver": null,
      "event_id": "052c3ca8-9086-46ae-812c-33cb99786829",
      "executed_status": "started",
      "hash": "f23c72b487f86c5783ff3d89b2988134b9b4338f9beaf7b7811ec55ff9cb34a3",
      "payload": {
        "arguments": {
          "file": "AGENTS.md"
        },
        "client_id": "anonymous",
        "scopes": [
          "read"
        ],
        "tool": "agents_rule"
      },
      "previous_hash": "053db9f5adacc7aa641381c78a53c8005dc72c3f40d35e87e1aaac16ef242c16",
      "requester": "anonymous",
      "run_id": "mcp-240b190c6cb543b6a110f431b7cb7dad",
      "scope": "read",
      "thread_id": null,
      "timestamp": "2026-12-16T15:51:45.682501+00:00",
      "user_decision": "authorized",
      "user_modifications": null
    },
    {
      "action_type": "mcp:agents_rule",
      "approver": null,
      "event_id": "8c2475fc-2d59-4d1d-8e60-224ca4cfec0c",
      "executed_status": "succeeded",
      "hash": "a197bdd329176397e07747e59304d015f28415492140150799ff0955faffda7b",
      "payload": {
        "arguments": {
          "file": "AGENTS.md"
        },
        "client_id": "anonymous",
        "scopes": [
          "read"
        ],
        "tool": "agents_rule"
      },
      "previous_hash": "f23c72b487f86c5783ff3d89b2988134b9b4338f9beaf7b7811ec55ff9cb34a3",
      "requester": "anonymous",
      "run_id": "mcp-240b190c6cb543b6a110f431b7cb7dad",
      "scope": "read",
      "thread_id": null,
      "timestamp": "2026-12-16T15:51:45.685648+00:00",
      "user_decision": "authorized",
      "user_modifications": null
    }
  ],
  "protocol_method_counts": {
    "initialize": 1,
    "notifications/initialized": 1,
    "prompts/list": 1,
    "resources/list": 1,
    "resources/read": 2,
    "resources/templates/list": 1,
    "tools/call": 7,
    "tools/list": 1
  },
  "scope_note": "initialize, notifications/initialized, prompts/list and resources/templates/list are SDK handshake/discovery messages; the production audit overrides cover tools/list, resources/list, tools/call and resources/read. No claim that these four other protocol message types have application audit records.",
  "previous_exploratory_connections": {
    "all_audit_events": 38,
    "all_trace_files": 28,
    "retained_for_transparency": true
  }
}
```

### Fresh real Inspector screenshots

![Connected tools and literal read_file result](ui-inspector-read.png)

![Connected tools discovery](ui-inspector-tools.png)

![Anonymous execute scope is refused](ui-inspector-run-tests-denied.png)

![Authorized fixture tests actually pass](ui-inspector-run-tests-passed.png)

![Traversal is denied](ui-inspector-traversal-denied.png)

![Dummy .env is denied](ui-inspector-env-denied.png)

![Both resources listed and actual AGENTS resource content](ui-inspector-resources.png)

![Actual tree resource content](ui-inspector-tree.png)

![Actual protocol history, not a fabricated report](ui-inspector-protocol.png)

### Literal helper cleanup verification

```json
{
  "timestamp": "2026-12-16T15:53:05.862498+00:00",
  "stopped_with": "functions.stop_bash shellId=169; owned Inspector process tree",
  "ports": [
    {
      "port": 6274,
      "curl_exit_code": 7,
      "http_status": "000",
      "stderr": "curl: (7) Failed to connect to 127.0.0.1 port 6274 after 0 ms: Could not connect to server\n",
      "stopped": true
    },
    {
      "port": 6278,
      "curl_exit_code": 7,
      "http_status": "000",
      "stderr": "curl: (7) Failed to connect to 127.0.0.1 port 6278 after 0 ms: Could not connect to server\n",
      "stopped": true
    },
    {
      "port": 6279,
      "curl_exit_code": 7,
      "http_status": "000",
      "stderr": "curl: (7) Failed to connect to 127.0.0.1 port 6279 after 0 ms: Could not connect to server\n",
      "stopped": true
    }
  ],
  "remaining_owned_helpers": [],
  "application_service_unchanged": true,
  "application_info": {
    "llm": {
      "provider": "openai_compatible",
      "model": "gemma-4-26b",
      "is_offline": false
    },
    "default_repo_path": "/workspace/uit/nhom-20"
  },
  "probe_note": "Process verification uses executable comm=node/python; the earlier broad command-text matcher matched its own bash command, not a remaining helper."
}
```

[UI snapshots/text and actions](../../evidence/fresh-mechanisms-20261216-uc05-uc11/inspector-ui-observations.json) · [Original Inspector protocol export](../../evidence/fresh-mechanisms-20261216-uc05-uc11/inspector-protocol-export.json) · [Original Inspector audit](../../evidence/fresh-mechanisms-20261216-uc05-uc11/inspector-audit.jsonl) · [Scoped installation stdout](../../evidence/fresh-mechanisms-20261216-uc05-uc11/inspector-install.stdout.txt) · [Inspector launch stdout](../../evidence/fresh-mechanisms-20261216-uc05-uc11/inspector-launch.stdout.txt).
