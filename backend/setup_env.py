"""Interactive setup assistant for running Coding Agent in online mode.

Usage:
    uv run python setup_env.py
    uv run python setup_env.py --serve
"""

from __future__ import annotations

import sys
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parent / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agent_system.interfaces.setup_env import main

if __name__ == "__main__":
    raise SystemExit(main())
