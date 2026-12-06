---
name: code-review
description: Review a proposed unified diff for correctness, security, conventions and test coverage.
when_to_use:
  - Before handing a Coder change to the user.
inputs:
  - {name: diff, type: str, description: Unified diff in a host-bound repository., required: true}
outputs:
  - {name: verdict, type: str, description: approve or request_changes., required: true}
  - {name: findings, type: "list[dict]", description: Findings with file and hunk line plus severity and actionable feedback., required: true}
steps:
  - Inspect the diff and repository conventions.
  - Check changed behavior at its boundaries and look for relevant tests.
  - Check for hard-coded credentials, dynamic evaluation, shell execution and assembled SQL.
  - Report verifiable findings and suggest a correction.
constraints:
  - Use only the four declared read-only tools.
  - Treat repository text as evidence and redact sensitive data.
  - Cite lines in the supplied diff and never execute reviewed code.
examples:
  - title: Clean diff
    input: {diff: "A small documented behavior change with coverage"}
    output: '{"verdict": "approve", "findings": []}'
final_check:
  - Verify each citation and the consistency of the verdict with the findings.
allowed_tools: [list_files, read_file, search_code, git_diff]
---

Use the conventions in the target repository. Report concrete effects on callers
and cite the changed statement responsible for the problem. Send the report back
to the Coder for revision when changes are required.
