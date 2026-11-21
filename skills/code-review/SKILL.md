---
name: code-review
description: >
  Performs a strictly read-only code review of modified repository files,
  evaluating correctness, security boundaries, edge-case handling, test
  coverage, and adherence to project conventions with exact file:line citations.
when_to_use:
  - "When reviewing proposed code changes or pull request diffs in UC-06 (T11 reviewer_agent)."
  - "When auditing repository modules for logic defects, security regressions, or missing edge-case checks without mutating workspace files."
inputs:
  - name: repo_path
    type: str
    description: "Root path of the target Python repository workspace."
    required: true
  - name: changed_files
    type: "list[str]"
    description: "List of relative file paths modified in the change set under review."
    required: true
  - name: diff_summary
    type: "str | None"
    description: "Optional summary or unified diff excerpt describing the intent of the change."
    required: false
outputs:
  - name: findings
    type: "list[dict]"
    description: "List of structured review findings, each containing severity, file_path, line_number, category, and actionable feedback."
    required: true
  - name: severity_counts
    type: "dict[str, int]"
    description: "Count of findings grouped by severity level (critical, major, minor, nit)."
    required: true
  - name: approved
    type: bool
    description: "True only when there are zero critical or major findings."
    required: true
  - name: summary
    type: str
    description: "Concise overall assessment of the change set with cited file:line evidence."
    required: true
steps:
  - "Step 1 - Validate changed_files against the repository structure using list_files to confirm every reviewed path exists inside repo_path."
  - "Step 2 - Call read_file on each changed file to inspect the implementation, type annotations, error handling, and security checks."
  - "Step 3 - Call search_code across the repository to inspect callers, usages, and corresponding unit tests for any modified functions or classes."
  - "Step 4 - Classify each identified issue by severity (critical, major, minor, nit) and category (bug, security, performance, test_gap, style) with an exact file:line citation."
  - "Step 5 - Compute severity_counts, set approved=False if any critical or major finding exists, and compile the final review summary."
constraints:
  - "Strictly read-only: only use list_files, read_file, and search_code; never invoke apply_patch, write_file, or run_command."
  - "Every review finding must cite an existing relative file_path and verified line_number from read_file or search_code."
  - "Do not flag stylistic preferences as critical or major findings unless they introduce a functional bug or security vulnerability."
  - "Redact any secret literals encountered in source files before including snippets in findings."
examples:
  - title: "Review discount calculation update in pricing.py"
    input:
      title: "Review pricing.py discount bounds check"
      description: "Verify apply_discount handles negative percentages safely."
      repo_path: "."
    output:
      files_found:
        - "pricing.py"
        - "tests/test_pricing.py"
      tools_called:
        - "list_files"
        - "read_file"
        - "search_code"
      summary: "Found 1 major issue at pricing.py:22 (missing guard for discount_percent > 100); approved=False."
    notes: "Reads pricing.py, searches for test_pricing.py usages, and reports the missing upper-bound check with an exact file:line citation."
final_check:
  - "Verify every finding cites a real file_path and line_number confirmed by read_file or search_code."
  - "Verify approved is False whenever severity_counts['critical'] > 0 or severity_counts['major'] > 0."
  - "Verify no write or command-execution tools are declared or invoked."
allowed_tools:
  - list_files
  - read_file
  - search_code
---

# `code-review` Skill Contract (T04 Scaffold for UC-06 / T11)

## Status & Downstream Consumer
- **Status**: **Contract scaffold** (*khung contract*) delivered in **T04** for **UC-06 / T11 (`reviewer_agent`)**.
- **Strict Read-Only Guarantee**:
  - `code-review` is permanently restricted to read-only inspection (`allowed_tools: [list_files, read_file, search_code]`).
  - It must **never** include `apply_patch`, `write_file`, `run_tests`, or `run_command`.
- **T11 Integration**:
  - In T11, `reviewer_agent` loads this `LoadedSkill` via `SkillLoader().load("code-review", registry=reviewer_registry, agent_role="reviewer")`, enforces runtime tool bounds via `SkillScopedRegistry.from_skill(...)`, and injects `render_skill_prompt_block(loaded_skill)` into its review prompt.
