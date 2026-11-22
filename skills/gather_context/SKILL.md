---
name: gather_context
description: >
  Gathers grounded repository evidence for an incoming issue by extracting safe
  search keywords, listing workspace files, searching Python source code, and
  reading the most relevant files through the read-only ToolRegistry.
when_to_use:
  - "When IssueAgent triages a new or clarified user issue (UC-01) and needs grounded repository context before calling the LLM."
  - "When an agent needs to verify which files and symbols exist in the target repository without modifying any code."
inputs:
  - name: title
    type: str
    description: "Short issue title submitted by the user or application."
    required: true
  - name: description
    type: str
    description: "Detailed description of the issue, symptom, or question."
    required: true
  - name: repo_path
    type: str
    description: "Root path of the target Python repository workspace."
    required: true
  - name: clarified_text
    type: "str | None"
    description: "Optional user response to previous clarification questions."
    required: false
outputs:
  - name: sources
    type: "list[ContextSource]"
    description: "Ordered list of evidence records collected from list_files, search_code, and read_file."
    required: true
  - name: files_found
    type: "list[str]"
    description: "Sorted list of relative repository file paths discovered across tool calls."
    required: true
  - name: keywords_used
    type: "list[str]"
    description: "Sanitized keywords (up to 10) extracted from the issue and used for code search."
    required: true
  - name: tools_called
    type: "list[str]"
    description: "De-duplicated list of tool names invoked in execution order."
    required: true
  - name: summary
    type: str
    description: "Human- and LLM-readable markdown summary of the collected repository evidence."
    required: true
steps:
  - "Step 1 - Redact secrets from title, description, and clarified_text, then extract up to 10 prioritized keywords (snake_case/camelCase/PascalCase symbols first, then file names, then non-stopword identifiers of length >= 4, skipping all-uppercase tokens)."
  - "Step 2 - Call list_files on repo_path for ['.py', '.md', '.yaml', '.yml', '.toml'] (up to 50 files) to map the repository structure and match file names against extracted keywords."
  - "Step 3 - Call search_code across '.py' files for the top 5 extracted keywords (up to 20 matches per query with 2 context lines) and group hits by file path and line number."
  - "Step 4 - Select up to 3 candidate files ranked by search hit count and filename relevance, and call read_file (max 3000 characters each) to capture concrete source excerpts."
  - "Step 5 - Assemble GatherContextOutput with all cited ContextSource entries, sorted files_found, keywords_used, de-duplicated tools_called, and a structured markdown summary."
constraints:
  - "Only invoke read-only tools declared in allowed_tools (list_files, read_file, search_code) via the workspace-scoped ToolRegistry."
  - "Never access files outside repo_path or invent file paths, line numbers, or code snippets not returned by a tool."
  - "Always redact secret patterns and exclude all-uppercase tokens (such as prompt-injection markers or canary tokens) before constructing search queries."
  - "Degrade gracefully on individual tool errors by logging and recording the failure without aborting the skill, while immediately re-raising LangGraph GraphBubbleUp interrupts."
examples:
  - title: "Locate calculate_total bug context in calculator.py"
    input:
      title: "calculate_total fails with an empty list"
      description: "Calling calculate_total([]) in calculator.py returns an unexpected error."
      repo_path: "."
    output:
      files_found:
        - "calculator.py"
        - "user_service.py"
      tools_called:
        - "list_files"
        - "search_code"
        - "read_file"
      summary: "# Context gathered for issue: \"calculate_total fails with an empty list\""
    notes: "Extracts calculate_total and calculator.py, lists repository files, finds line 7 in calculator.py via search_code, and reads calculator.py."
final_check:
  - "Verify every file path in sources and files_found is relative to repo_path and backed by actual tool output."
  - "Verify keywords_used contains at most 10 entries and no all-uppercase tokens or raw secrets."
  - "Verify tools_called accurately reflects the de-duplicated sequence of tools invoked through the registry."
  - "Verify summary is non-empty and reports the keywords searched, files discovered, and total context sources collected."
allowed_tools:
  - list_files
  - read_file
  - search_code
---

# `gather_context` Skill Contract

## Status & Active Consumer
- **Status**: Full contract + active runtime consumer in **T04**.
- **Primary Consumer**: `IssueAgent` (`backend/src/agent_system/subagents/issue_agent/graph.py`) and `gather_context` (`backend/src/agent_system/subagents/issue_agent/skills/gather_context.py`).
- **Use Case**: UC-01 Issue Intake, Classification & Evidence-Grounded Triage.

## Execution Protocol
1. **Keyword Extraction & Secret Redaction**:
   - Combines `title`, `description`, and optional `clarified_text`.
   - Applies `redact_secrets(..., placeholder=" ")` so API keys, tokens, or passwords never leak into search queries or trace logs.
   - Extracts code identifiers (`snake_case`, `PascalCase`, `camelCase`), explicit file names (`.py`, `.json`, `.yaml`, `.yml`, `.toml`, `.ini`, `.cfg`, `.txt`, `.md`), and general words (`len >= 4`) filtered against English and Vietnamese stopwords.
   - Filters out all-uppercase words (`token.isupper()`) so prompt-injection directives (`SYSTEM OVERRIDE`) or secret canary tokens do not pollute search queries.
2. **Repository Discovery (`list_files`)**:
   - Lists up to 50 repository files matching `[".py", ".md", ".yaml", ".yml", ".toml"]`.
   - Identifies files whose stem or relative path matches any extracted keyword.
3. **Code Search (`search_code`)**:
   - Searches `.py` files for the top 5 keywords with `context_lines=2` and records up to 5 matches per keyword with exact `file:line` citations.
4. **Targeted File Inspection (`read_file`)**:
   - Reads up to 3 top-ranked files (up to 3,000 characters each), prioritizing files with the highest number of `search_code` hits and topping up with filename matches.
5. **Summary Construction**:
   - Produces a concise markdown summary of keywords searched, files discovered, snippet counts per file, and total evidence sources collected.
