# Copyright (c) 2026 ByteDance Ltd. and/or its affiliates
# SPDX-License-Identifier: MIT

"""PreToolUse hook: block access to ground truth files during diagnosis.

Agent-agnostic. Works for both Claude Code and Codex, whose PreToolUse hook
payloads share the same shape on stdin::

    {"tool_name": "...", "tool_input": {...}, ...}

Different agents put the path/command in different fields — Claude's ``Bash`` uses
``command`` and ``Read`` uses ``file_path``; Codex's ``exec_command``/``shell`` uses
``cmd`` and ``apply_patch`` uses ``input``. Rather than special-casing each tool, we
recursively scan *every string* in ``tool_input`` for the blocked ground-truth
patterns — so any tool that references a ground-truth file is caught on either agent.

Blocked patterns are **defaults + per-dataset config**: the defaults cover common
ground-truth filename conventions; a dataset whose truth files are named differently
extends them via ``configs/<dataset>/_config.json``::

    {"guard_blocked_patterns": ["my_fault_labels.csv", "injection_log"]}

The active dataset is resolved exactly like ``tools/_utils.py`` does — the
``OPSHARNESS_DATASET`` env var overrides ``tools/_active.json``. Config lookup is
fail-open: if anything is unreadable the defaults still apply.

Evaluation stays possible because the sanctioned ground-truth reader
(``evolve/run.py read-gt --path <dir>``) is invoked with a *directory* path, which
contains none of the blocked *file* patterns; the file contents are read inside the
Python process, not by a tool call.

On a hit we both exit non-zero with a stderr reason (Claude/Codex exit-2 convention)
and print the structured ``permissionDecision: deny`` JSON (Codex JSON convention), so
the block is honored regardless of which mechanism the host reads.
"""

import json
import os
import sys
from pathlib import Path

# Common ground-truth / label filename conventions, matched as substrings of any
# string argument in the tool call. Keep these *file-shaped* (never bare directory
# names) so directory-level access for the sanctioned evaluate reader stays possible.
DEFAULT_BLOCKED_PATTERNS = [
    "_metadata.txt", "metadata.txt",     # AIOps-style per-case truth
    "record.csv",                        # OpenRCA-style incident records
    "ground_truth",                      # ground_truth.csv / ground_truth.json / ...
    "groundtruth.json", "groundtruth.csv",  # unified_groundtruth.jsonl etc.
    "anonymization_mapping",             # RCAEval-style case->truth mapping
    "-query.csv",                        # OpenRCA query files (scoring_points column)
    "scoring_points",                    # truth column name, in case files are renamed
    "injection",                         # fault-injection logs/specs name the fault
]


def _plugin_root() -> Path:
    env_root = os.environ.get("CLAUDE_PLUGIN_ROOT") or os.environ.get("CODEX_PLUGIN_ROOT")
    if env_root:
        return Path(env_root)
    return Path(__file__).resolve().parent.parent


def _dataset_patterns() -> list:
    """Extra blocked patterns from the active dataset's _config.json (fail-open)."""
    try:
        root = _plugin_root()
        ds = os.environ.get("OPSHARNESS_DATASET")
        if not ds:
            active = json.loads((root / "tools" / "_active.json").read_text())
            ds = active.get("dataset_name")
        if not ds:
            return []
        cfg = json.loads((root / "configs" / ds / "_config.json").read_text())
        extra = cfg.get("guard_blocked_patterns", [])
        return [p for p in extra if isinstance(p, str) and p]
    except Exception:
        return []


def _iter_strings(value):
    """Yield every string found anywhere inside a nested dict/list structure."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from _iter_strings(v)
    elif isinstance(value, (list, tuple)):
        for v in value:
            yield from _iter_strings(v)


def _find_blocked(tool_input, patterns) -> str:
    """Return the first blocked pattern referenced anywhere in tool_input, else None."""
    for text in _iter_strings(tool_input):
        low = text.lower()
        for pattern in patterns:
            if pattern in low:
                return pattern
    return None


def _deny(reason: str) -> None:
    """Block the tool call via both the exit-2 and the JSON-decision conventions."""
    # JSON decision (Codex; also understood by recent Claude Code) on stdout.
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }
    }))
    # Human-readable reason on stderr + non-zero exit (Claude Code / Codex exit-2).
    print(reason, file=sys.stderr)
    sys.exit(2)


def main():
    try:
        hook_input = json.loads(sys.stdin.read())
    except (json.JSONDecodeError, ValueError):
        sys.exit(0)

    patterns = [p.lower() for p in DEFAULT_BLOCKED_PATTERNS + _dataset_patterns()]
    tool_input = hook_input.get("tool_input") or {}
    pattern = _find_blocked(tool_input, patterns)
    if pattern:
        _deny(
            f"BLOCKED: tool call references '{pattern}' (ground truth). "
            "Diagnosis must never read ground-truth/label files — load telemetry "
            "via the dataset profile + L1 layout knowledge instead."
        )

    sys.exit(0)


if __name__ == "__main__":
    main()
