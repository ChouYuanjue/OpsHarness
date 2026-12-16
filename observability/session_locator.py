# Copyright (c) 2026 ByteDance Ltd. and/or its affiliates
# SPDX-License-Identifier: MIT

"""Locate Claude Code session rollout files.

Claude Code stores one rollout JSONL per session under::

    ~/.claude/projects/<encoded-cwd>/<session-id>.jsonl

The project directory name is the absolute working directory with every
non-alphanumeric character replaced by ``-`` (so ``/example/.claude`` becomes
``-example--claude``). The *current* session is simply the most recently
written ``.jsonl`` in that directory — while an OpsHarness skill runs, its own
session is the one being appended to, hence the newest file.

This module is pure standard library so it can run anywhere the plugin lives.
"""

from __future__ import annotations

import os
import re
from pathlib import Path


def projects_root() -> Path:
    """Root that holds one sub-directory per project: ``~/.claude/projects``."""
    return Path.home() / ".claude" / "projects"


def encode_project_dir(cwd: str | os.PathLike) -> str:
    """Encode an absolute working dir into its ``~/.claude/projects`` folder name.

    Mirrors Claude Code's own encoding: every character that is not a letter or
    digit becomes ``-``. Example paths encode as follows:
    ``/example/project`` ->
    ``-example-project`` and
    ``/example/.claude/plugins`` -> ``-example--claude-plugins``.
    """
    return re.sub(r"[^A-Za-z0-9]", "-", str(cwd))


def find_project_dir(project: str | None = None, cwd: str | None = None) -> Path:
    """Resolve the project directory under ``~/.claude/projects``.

    ``project`` may be either an already-encoded folder name (``-example-...``) or
    a raw absolute path that will be encoded. When omitted, the current working
    directory (or ``cwd``) is used.
    """
    root = projects_root()
    if project:
        # Encode first (idempotent on already-encoded names, since those only
        # contain [A-Za-z0-9-]). Never do `root / project` — an absolute path
        # would override the join and could match an unrelated real directory.
        enc = encode_project_dir(project)
        exact = root / enc
        if exact.is_dir():
            return exact
        # Short name like "OpsHarness-test" → match the encoded folder that ends
        # with it (e.g. "-example-Workspace-OpsHarness-test").
        if root.is_dir():
            matches = [d for d in root.iterdir()
                       if d.is_dir() and (d.name == enc or d.name.endswith("-" + enc))]
            if len(matches) == 1:
                return matches[0]
            if len(matches) > 1:
                raise FileNotFoundError(
                    f"Ambiguous project {project!r} — matches: "
                    f"{sorted(d.name for d in matches)}. Pass the full path or "
                    "encoded folder name.")
        raise FileNotFoundError(
            f"No project directory for {project!r} under {root} "
            f"(looked for {enc!r} or a *-{enc} folder).")

    here = cwd or os.getcwd()
    encoded = root / encode_project_dir(here)
    if encoded.is_dir():
        return encoded
    raise FileNotFoundError(
        f"No project directory for cwd {here!r} under {root} "
        f"(expected {encoded.name!r}). Pass --project explicitly."
    )


def list_sessions(project_dir: Path) -> list[Path]:
    """All session rollout files in a project, newest first."""
    jsonls = [p for p in project_dir.glob("*.jsonl") if p.is_file()]
    return sorted(jsonls, key=lambda p: p.stat().st_mtime, reverse=True)


def current_session_id(project_dir: Path) -> str:
    """Most recently modified session in a project (the live one when running)."""
    sessions = list_sessions(project_dir)
    if not sessions:
        raise FileNotFoundError(f"No .jsonl sessions found in {project_dir}.")
    return sessions[0].stem


def resolve_session(
    session_id: str | None = None,
    project: str | None = None,
    cwd: str | None = None,
) -> tuple[Path, str, Path]:
    """Resolve a session to ``(jsonl_path, session_id, project_dir)``.

    Defaults to the current session in the current project. ``session_id`` and
    ``project`` override the defaults so any past diagnosis can be exported.
    """
    project_dir = find_project_dir(project=project, cwd=cwd)
    sid = session_id or current_session_id(project_dir)
    jsonl_path = project_dir / f"{sid}.jsonl"
    if not jsonl_path.is_file():
        raise FileNotFoundError(f"Session file not found: {jsonl_path}")
    return jsonl_path, sid, project_dir
