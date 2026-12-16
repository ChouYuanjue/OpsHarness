# Copyright (c) 2026 ByteDance Ltd. and/or its affiliates
# SPDX-License-Identifier: MIT

"""Claude Code observability backend.

Thin façade over the original Claude-specific modules so every backend exposes the
same interface to ``agents.get_backend``: ``resolve_session`` + ``extract_trajectories``.
The actual logic stays in ``session_locator`` (locate ``~/.claude/projects`` rollouts)
and ``extract`` (parse the Claude JSONL schema), unchanged.
"""

from __future__ import annotations

import sys
from pathlib import Path

# Make the sibling flat modules importable regardless of entry point.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from extract import extract_trajectories  # noqa: E402,F401  (re-export)
from session_locator import resolve_session  # noqa: E402,F401  (re-export)

AGENT = "claude"
