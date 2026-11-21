---
name: release-note-generation
description: >
  Generates structured release notes, Keep-a-Changelog entries, and pull request
  descriptions by inspecting repository documentation, configuration metadata,
  and affected modules for a set of changes.
when_to_use:
  - "When generating release notes, CHANGELOG.md sections, or pull request summaries in UC-09 (T14 Release Note & PR Description Subagent)."
  - "When summarizing user-visible features, bug fixes, and breaking changes across modified repository files."
inputs:
  - name: repo_path
    type: str
    description: "Root path of the target Python repository workspace."
    required: true
  - name: version_tag
    type: str
    description: "Target release version or milestone identifier (e.g., 'v0.4.0')."
    required: true
  - name: change_list
    type: "list[str]"
    description: "List of commit summaries, merged ticket titles, or modified file paths to include in the release."
    required: true
outputs:
  - name: changelog_markdown
    type: str
    description: "Formatted Keep-a-Changelog markdown section grouped by Added, Changed, Fixed, and Security."
    required: true
  - name: pr_description
    type: str
    description: "Structured pull request description with Overview, Key Changes, Verification, and Affected Files."
    required: true
  - name: breaking_changes
    type: "list[str]"
    description: "Explicit list of backward-incompatible API, schema, or configuration changes (empty if none)."
    required: true
  - name: summary
    type: str
    description: "Short executive summary of the release suitable for release tags or announcements."
    required: true
steps:
  - "Step 1 - Call list_files on repo_path to locate existing CHANGELOG.md, README.md, pyproject.toml, and the modules referenced in change_list."
  - "Step 2 - Call read_file on pyproject.toml, README.md, or existing changelog files to match repository versioning and formatting conventions."
  - "Step 3 - Call search_code and read_file on the modules referenced in change_list to verify public API signatures, contract changes, and user-facing behavior."
  - "Step 4 - Categorize each verified change into Keep-a-Changelog sections (Added, Changed, Fixed, Security) and identify any breaking_changes."
  - "Step 5 - Render changelog_markdown, pr_description, breaking_changes, and summary citing only verified repository files and changes."
constraints:
  - "In T04, only invoke read-only workspace tools in allowed_tools (list_files, read_file, search_code)."
  - "Never invent features, bug fixes, file paths, or migration steps that are not supported by change_list and repository evidence."
  - "Ensure all internal secrets, tokens, or local environment paths are redacted from generated release notes."
examples:
  - title: "Generate v0.4.0 release notes for Skills Framework"
    input:
      title: "Prepare v0.4.0 release notes"
      description: "Summarize T04 Skills Framework parser, registry, and 6 skill contracts."
      repo_path: "."
    output:
      files_found:
        - "README.md"
        - "pyproject.toml"
      tools_called:
        - "list_files"
        - "read_file"
        - "search_code"
      summary: "Generated v0.4.0 Keep-a-Changelog section and PR summary covering the Skills Framework."
    notes: "Reads repository metadata and referenced modules to produce a grounded changelog and PR description."
final_check:
  - "Verify every file path mentioned in pr_description or changelog_markdown exists in the repository."
  - "Verify changelog_markdown follows Keep-a-Changelog section headings (Added, Changed, Fixed, Security)."
  - "Verify breaking_changes accurately reflects any public contract modifications."
allowed_tools:
  - list_files
  - read_file
  - search_code
---

# `release-note-generation` Skill Contract (T04 Scaffold for UC-09 / T14)

## Status & Downstream Consumer
- **Status**: **Contract scaffold** (*khung contract*) delivered in **T04** for **UC-09 / T14 (Release Note & PR Description Subagent)**.
- **Tool Permission Boundary (T04 vs. T14)**:
  - In **T04**, `allowed_tools` is `[list_files, read_file, search_code]`, validated against the current read-only `ToolRegistry`.
  - In **T14**, once **T03** provides read-only Git history inspection tools (`git_log`, `git_diff`), `allowed_tools` will be extended with `git_log` and `git_diff` to automatically extract commit ranges and diffs between tags.
