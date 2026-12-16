# Copyright (c) 2026 ByteDance Ltd. and/or its affiliates
# SPDX-License-Identifier: MIT

"""Reconstruct one measured diagnosis from a headless agent's public output."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path


def routing_session(lines):
    """Identify a failed Codex route only when the entire turn has no model or tool output."""
    allowed = ("workspace routing discovery failed", "workspace routing discovery timed out")
    try:
        rows = [json.loads(line) for line in lines if line.strip()]
    except ValueError:
        return None
    if len(rows) < 3 or not all(isinstance(r, dict) for r in rows):
        return None
    sid = rows[0].get("thread_id")
    if (
        not isinstance(sid, str)
        or not sid
        or rows[0] != {"type": "thread.started", "thread_id": sid}
        or rows[1] != {"type": "turn.started"}
        or not any(rows[-1] == {"type": "turn.failed", "error": {"message": m}} for m in allowed)
    ):
        return None
    for row in rows[2:-1]:
        err = row.get("item") if row.get("type") == "item.completed" else row
        if (
            not isinstance(err, dict)
            or err.get("type") != "error"
            or not isinstance(err.get("message"), str)
            or not any(m in err["message"] for m in allowed)
        ):
            return None
    return sid


def terminal_error(traj):
    """Explicit runner failure envelopes are not scored negative diagnoses."""
    if traj.get("is_error") or traj.get("error"):
        return True
    try:
        payload = json.loads(traj.get("final_text") or "")
    except (ValueError, TypeError):
        return False
    return (
        isinstance(payload, dict)
        and "1" not in payload
        and bool(
            payload.get("error")
            or payload.get("is_error")
            or payload.get("status") in ("failed", "error")
        )
    )


def checked_usage(usage):
    if not isinstance(usage, dict) or any(
        type(usage.get(k)) is not int or usage[k] <= 0 for k in ("input_tokens", "output_tokens")
    ):
        raise ValueError("incomplete token usage")
    return {
        k: usage[k]
        for k in ("input_tokens", "output_tokens", "cached_input_tokens", "reasoning_output_tokens")
        if k in usage
    }


def _trajectory(agent, task, model, duration, sid, usage, final, events):
    if not sid or not isinstance(final, str) or not final.strip():
        raise ValueError("missing session or final answer")
    for i, event in enumerate(events, 1):
        event["index"] = i
    tools = [e for e in events if e["kind"] == "tool_call"]
    return dict(
        schema_version="1.0",
        trajectory_id=f"{sid}__b01_diagnose",
        session_id=sid,
        skill="diagnose",
        agent=agent,
        command_args=task,
        model=model,
        duration_ms=duration,
        final_text=final,
        events=events,
        stats=dict(
            n_events=len(events),
            n_tool_calls=len(tools),
            n_tool_errors=sum(e["is_error"] for e in tools),
            tool_counts=dict(Counter(e["tool"] for e in tools)),
            **checked_usage(usage),
        ),
    )


def codex_trajectory(rows, task, model, duration):
    """Codex already includes cached and reasoning tokens in its input/output totals."""
    sessions = []
    completed = []
    events = []
    final = None
    for row in rows:
        kind = row["type"]
        if kind == "thread.started":
            sessions.append(row.get("thread_id"))
        elif kind == "turn.completed":
            completed.append(row.get("usage"))
        elif kind == "turn.failed":
            raise ValueError("failed Codex turn")
        elif kind == "item.completed":
            item = row["item"]
            if item["type"] == "command_execution":
                events.append(
                    dict(
                        kind="tool_call",
                        tool="exec_command",
                        tool_use_id=item.get("id"),
                        input={"cmd": item.get("command", "")},
                        output=item.get("aggregated_output", ""),
                        exit_code=item.get("exit_code"),
                        is_error=item.get("exit_code") != 0 or item.get("status") == "failed",
                    )
                )
            elif item["type"] == "agent_message":
                text = item.get("text", "")
                events.append(dict(kind="text", text=text))
                if item.get("phase", "final_answer") == "final_answer":
                    final = text
    if len(sessions) != 1 or len(completed) != 1:
        raise ValueError("expected one completed Codex session")
    return _trajectory("codex", task, model, duration, sessions[0], completed[0], final, events)


def save_trajectory(runs_dir, case, traj):
    folder = Path(runs_dir) / "trajectories"
    folder.mkdir(exist_ok=True)
    (folder / (case["case_id"] + ".json")).write_text(json.dumps(traj, ensure_ascii=False))
