"""Local, synchronous SQLite checkpoints for the orchestrator."""

from __future__ import annotations

import os
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.checkpoint.sqlite import SqliteSaver

from agent_system.core.config import config
from agent_system.core.contracts import (
    IssueRequest,
    IssueResult,
    IssueTicket,
    ListFilesOutput,
    ReadFileOutput,
    SearchCodeOutput,
    ToolOutput,
    ValidationResult,
)
from agent_system.core.llm.client import LLMMessage


def thread_config(thread_id: str) -> RunnableConfig:
    if not thread_id.strip():
        raise ValueError("thread_id must not be empty")
    return {"configurable": {"thread_id": thread_id}}


@contextmanager
def open_checkpointer(path: str | Path | None = None) -> Iterator[SqliteSaver]:
    """Open a saver for one invocation and close its connection on exit."""
    if path is None:
        path = os.environ.get("AGENT_CHECKPOINT_DB") or config.PROJECT_ROOT / ".agent_memory" / "checkpoints.db"
    path = Path(path).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)
    state_types = (
        IssueRequest, IssueResult, IssueTicket, ValidationResult, LLMMessage,
        ToolOutput, ListFilesOutput, ReadFileOutput, SearchCodeOutput,
    )
    serde = JsonPlusSerializer(
        allowed_msgpack_modules=[(cls.__module__, cls.__name__) for cls in state_types],
    )
    with closing(sqlite3.connect(path, check_same_thread=False)) as connection:
        yield SqliteSaver(connection, serde=serde)
