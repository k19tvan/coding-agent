"""Environment-based configuration for the issue agent."""

from __future__ import annotations

import json
import os
from pathlib import Path

# USD per 1M tokens (prompt, completion). Override or extend with LLM_PRICING, e.g.
# LLM_PRICING='{"my-model": {"prompt": 0.5, "completion": 1.5}}'.
_DEFAULT_PRICING: dict[str, tuple[float, float]] = {
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.50, 10.00),
    "gpt-4.1-mini": (0.40, 1.60),
    "gpt-4.1": (2.00, 8.00),
}


def _load_pricing() -> dict[str, tuple[float, float]]:
    table = dict(_DEFAULT_PRICING)
    raw = os.getenv("LLM_PRICING", "").strip()
    if raw:
        try:
            for model, price in json.loads(raw).items():
                table[str(model)] = (float(price["prompt"]), float(price["completion"]))
        except (ValueError, KeyError, TypeError, AttributeError):
            pass  # a malformed override must not break runs; defaults stay in place
    return table


class Config:
    """Settings read from environment variables."""

    LLM_PROVIDER: str = os.getenv("LLM_PROVIDER", "fake")
    LLM_MODEL: str = os.getenv("LLM_MODEL", "gpt-4o-mini")
    LLM_API_KEY: str = os.getenv("LLM_API_KEY", "")

    DEFAULT_REPO_PATH: str = os.getenv("DEFAULT_REPO_PATH", ".")

    LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")
    LOG_FORMAT: str = os.getenv("LOG_FORMAT", "json")  # json | text

    LIST_FILES_MAX_RESULTS: int = int(os.getenv("LIST_FILES_MAX_RESULTS", "100"))
    READ_FILE_MAX_CHARS: int = int(os.getenv("READ_FILE_MAX_CHARS", "10000"))
    SEARCH_CODE_MAX_RESULTS: int = int(os.getenv("SEARCH_CODE_MAX_RESULTS", "50"))

    MAX_RETRY_ATTEMPTS: int = int(os.getenv("MAX_RETRY_ATTEMPTS", "2"))  # 2 retries = 3 generation attempts

    LLM_PRICING: dict[str, tuple[float, float]] = _load_pricing()
    TOOLS_TRANSPORT: str = os.getenv("TOOLS_TRANSPORT", "direct")  # "direct" | "mcp"

    PROJECT_ROOT: Path = Path(__file__).parent.parent.parent.parent


config = Config()


def reload_config() -> Config:
    """Refresh runtime Config attributes from current os.environ values."""
    config.LLM_PROVIDER = os.getenv("LLM_PROVIDER", "fake")
    config.LLM_MODEL = os.getenv("LLM_MODEL", "gpt-4o-mini")
    config.LLM_API_KEY = os.getenv("LLM_API_KEY", "")
    config.DEFAULT_REPO_PATH = os.getenv("DEFAULT_REPO_PATH", ".")
    config.LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
    config.LOG_FORMAT = os.getenv("LOG_FORMAT", "json")
    config.TOOLS_TRANSPORT = os.getenv("TOOLS_TRANSPORT", "direct")
    return config
