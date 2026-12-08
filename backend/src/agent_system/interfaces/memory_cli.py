"""CLI sub-commands for the repository memory: `memory list|set|delete|clear`."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from typing import Any

from agent_system.interfaces.adapter import (
    BackendExecutionError,
    InvalidInputError,
    NotFoundError,
    call_memory_delete,
    call_memory_list,
    call_memory_set,
)

MEMORY_COMMAND = "memory"

EXIT_SUCCESS = 0
EXIT_INPUT_ERROR = 1
EXIT_FAILED = 3


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="issue-agent memory", description="Show and edit the conventions the agent learned for a repository."
    )
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("list", help="List learned conventions")
    setter = commands.add_parser("set", help="Add or edit one convention")
    setter.add_argument("key")
    setter.add_argument("value")
    deleter = commands.add_parser("delete", help="Delete one convention")
    deleter.add_argument("key")
    commands.add_parser("clear", help="Delete every learned convention")
    for sub in commands.choices.values():
        sub.add_argument("-r", "--repo-path", default=".", help="Repository whose memory is used")
        sub.add_argument("--json", dest="json_mode", action="store_true", help="Print the raw JSON result")
    return parser


def render_entries(result: dict[str, Any]) -> str:
    entries = result.get("entries", [])
    if not entries:
        return f"No conventions learned for {result.get('repo_path')}."
    lines = [f"{len(entries)} conventions for {result.get('repo_path')}:"]
    for entry in entries:
        origin = entry.get("source_run_id") or "unknown run"
        lines.append(f"  {entry['key']}: {entry['value']}  (run {origin}, {entry.get('created_at') or 'unknown time'})")
    return "\n".join(lines)


def run_memory_command(args: Sequence[str]) -> int:
    try:
        parsed = _build_parser().parse_args(list(args))
    except SystemExit as exc:
        return EXIT_SUCCESS if exc.code in (0, None) else EXIT_INPUT_ERROR
    try:
        if parsed.action == "list":
            result = call_memory_list(parsed.repo_path)
        elif parsed.action == "set":
            result = call_memory_set(parsed.repo_path, parsed.key, parsed.value)
        elif parsed.action == "delete":
            result = call_memory_delete(parsed.repo_path, parsed.key)
        else:
            result = call_memory_delete(parsed.repo_path)
    except (InvalidInputError, NotFoundError) as exc:
        sys.stderr.write(f"Input error: {exc}\n")
        return EXIT_INPUT_ERROR
    except BackendExecutionError as exc:
        sys.stderr.write(f"Execution error: {exc}\n")
        return EXIT_FAILED
    if parsed.json_mode:
        sys.stdout.write(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    elif parsed.action == "list":
        print(render_entries(result))
    elif parsed.action == "set":
        print(f"Saved {result['entry']['key']}.")
    else:
        print(f"Deleted {result['deleted']} convention(s).")
    return EXIT_SUCCESS
