# Copyright (c) 2026 ByteDance Ltd. and/or its affiliates
# SPDX-License-Identifier: MIT

"""Agent backend registry for OpsHarness observability.

Each backend module exposes the same interface — ``AGENT``, ``resolve_session`` and
``extract_trajectories`` — so the orchestrator (``run.py``) is agent-agnostic:

    backend = agents.get_backend("auto")        # or "claude" / "codex"
    jsonl, sid, project_dir = backend.resolve_session(...)
    trajs = backend.extract_trajectories(jsonl, sid, project_dir)

``auto`` probes both backends and picks the one whose matching session is newest —
so observability "just works" whether the session was produced by Claude Code or Codex.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import claude_backend  # noqa: E402
import codex_backend  # noqa: E402

_BACKENDS = {
    claude_backend.AGENT: claude_backend,
    codex_backend.AGENT: codex_backend,
}

AGENT_CHOICES = ["auto", *sorted(_BACKENDS)]


def get_backend(name: str = "auto",
                session_id: str | None = None,
                project: str | None = None,
                cwd: str | None = None):
    """Return the backend module for ``name`` (``auto`` → detect)."""
    if name == "auto":
        name = detect_agent(session_id=session_id, project=project, cwd=cwd)
    try:
        return _BACKENDS[name]
    except KeyError:
        raise ValueError(
            f"Unknown agent {name!r}. Choose one of: {', '.join(AGENT_CHOICES)}.")


def detect_agent(session_id: str | None = None,
                 project: str | None = None,
                 cwd: str | None = None) -> str:
    """Pick the backend whose matching session is the most recent.

    Probes each backend's ``resolve_session``; among those that find a session, the
    one with the newest rollout mtime wins. Raises if none can locate a session.
    """
    candidates: list[tuple[float, str]] = []
    errors: list[str] = []
    for name, backend in _BACKENDS.items():
        try:
            jsonl_path, _, _ = backend.resolve_session(
                session_id=session_id, project=project, cwd=cwd)
            candidates.append((Path(jsonl_path).stat().st_mtime, name))
        except (FileNotFoundError, ValueError, OSError) as e:
            errors.append(f"  {name}: {e}")

    if not candidates:
        raise FileNotFoundError(
            "Could not locate a session for any agent.\n" + "\n".join(errors))
    candidates.sort(reverse=True)  # newest mtime first
    return candidates[0][1]
