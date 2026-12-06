---
name: unit-test-generation
description: >
  Analyzes target Python functions and classes, identifies untested branches and
  edge cases, discovers existing pytest conventions and fixtures in the
  repository, and designs deterministic pytest unit test cases.
when_to_use:
  - "When generating or expanding pytest unit tests for a target module or symbol in UC-07 (T12 test generation workflow)."
  - "When designing regression test plans for uncovered edge cases, boundary inputs, and exception paths."
inputs:
  - name: repo_path
    type: str
    description: "Root path of the target Python repository workspace."
    required: true
  - name: target_file
    type: str
    description: "Relative path to the Python module under test."
    required: true
  - name: target_symbols
    type: "list[str] | None"
    description: "Optional list of specific function or class names in target_file to generate tests for."
    required: false
outputs:
  - name: test_file_path
    type: str
    description: "Recommended or existing relative path under tests/ for the pytest module."
    required: true
  - name: test_cases
    type: "list[str]"
    description: "List of pytest test function signatures and assertions covering normal, boundary, and error paths."
    required: true
  - name: coverage_gaps_addressed
    type: "list[str]"
    description: "Descriptions of branches, edge cases, and exception conditions covered by the proposed tests."
    required: true
  - name: summary
    type: str
    description: "Summary of the analysed target symbols, existing fixtures reused, and generated test plan."
    required: true
steps:
  - "Step 1 - Call list_files on repo_path to verify target_file exists and locate existing test directories, conftest.py fixtures, and test_*.py files."
  - "Step 2 - Call read_file on target_file to inspect function signatures, parameter types, return values, branches, and raised exceptions."
  - "Step 3 - Call search_code across tests/ to find existing test coverage and reusable fixtures for target_file or target_symbols."
  - "Step 4 - Call read_file on matching existing test files or conftest.py to align naming, imports, and assertion style with project conventions."
  - "Step 5 - Formulate deterministic pytest test cases covering happy paths, boundary conditions (empty inputs, zero, None), and expected exceptions (pytest.raises)."
constraints:
  - "In T04, operate strictly with read-only tools (list_files, read_file, search_code) to inspect source code and existing test suites."
  - "Base all imports, function signatures, and exception types strictly on code read from target_file via read_file."
  - "Design pure, deterministic unit tests that use fixtures or mocks rather than real network calls or external filesystem state."
examples:
  - title: "Design pytest unit tests for calculate_total in calculator.py"
    input:
      title: "Generate unit tests for calculate_total"
      description: "Cover empty list, single item, negative numbers, and invalid element types in calculator.py."
      repo_path: "."
    output:
      files_found:
        - "calculator.py"
        - "tests/conftest.py"
      tools_called:
        - "list_files"
        - "read_file"
        - "search_code"
      summary: "Designed 4 pytest cases in tests/test_calculator.py covering calculate_total happy path and edge cases."
    notes: "Inspects calculator.py and existing tests via read-only tools and outputs a structured pytest specification."
final_check:
  - "Verify target_file and any referenced conftest.py or test files were confirmed via list_files or read_file."
  - "Verify every proposed test case targets a real function/method signature present in target_file."
  - "Verify coverage_gaps_addressed includes both normal execution and at least one boundary or exception case."
allowed_tools:
  - list_files
  - read_file
  - search_code
---

# `unit-test-generation` Skill Contract (T04 Scaffold for UC-07 / T12)

## Status & Downstream Consumer
- **Status**: **Contract scaffold** (*khung contract*) delivered in **T04** for **UC-07 / T12 (Unit Test Generation Subagent)**.
- **Tool Permission Boundary (T04 vs. T12)**:
  - In **T04**, `allowed_tools` is restricted to `[list_files, read_file, search_code]` so `validate_skill_permissions` and `SkillScopedRegistry` validate cleanly against the current read-only `ToolRegistry`.
  - In **T12**, once **T03** integrates sandboxed write and test-runner tools, `allowed_tools` will be extended with `apply_patch` (restricted to `tests/**`) and `run_tests` to write and execute the generated pytest suite.
