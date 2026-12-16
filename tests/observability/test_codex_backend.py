# Copyright (c) 2026 ByteDance Ltd. and/or its affiliates
# SPDX-License-Identifier: MIT

"""Tests for the Codex observability backend.

Uses a tiny synthetic Codex rollout JSONL (the real ~/.codex/sessions schema) to
verify: block segmentation (tracked-only vs --all-turns), call_id tool pairing,
exit-code → is_error mapping, encrypted-reasoning handling, and trajectory schema
parity with the Claude backend's contract.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

# observability/ is a flat-module dir (no package) — put it on the path.
_OBS = Path(__file__).resolve().parents[2] / "observability"
sys.path.insert(0, str(_OBS))

import codex_backend as cb  # noqa: E402


def _row(ts: str, rtype: str, payload: dict) -> dict:
    return {"timestamp": ts, "type": rtype, "payload": payload}


# A minimal but representative Codex rollout: one tracked turn ($diagnose) with
# reasoning + assistant text + two exec_command calls (one ok, one failing) + one
# apply_patch, then a second, non-tracked user turn.
_ROLLOUT = [
    _row("2026-06-01T00:00:00.000Z", "session_meta",
         {"id": "sess-abc", "cwd": "/tmp/proj", "cli_version": "0.130.0",
          "model_provider": "openai"}),
    _row("2026-06-01T00:00:00.500Z", "response_item",
         {"type": "message", "role": "developer",
          "content": [{"type": "input_text", "text": "<permissions instructions>…"}]}),
    _row("2026-06-01T00:00:01.000Z", "event_msg",
         {"type": "user_message",
          "message": "$diagnose 2021-03-04 18:00 to 18:30, latency spike"}),
    _row("2026-06-01T00:00:03.000Z", "response_item",
         {"type": "reasoning", "summary": [], "content": None,
          "encrypted_content": "gAAAA…"}),
    _row("2026-06-01T00:00:05.000Z", "response_item",
         {"type": "message", "role": "assistant",
          "content": [{"type": "output_text", "text": "Checking success_rate."}]}),
    _row("2026-06-01T00:00:06.000Z", "response_item",
         {"type": "function_call", "name": "exec_command",
          "arguments": json.dumps({"cmd": "python tools/_utils.py"}),
          "call_id": "call_1"}),
    _row("2026-06-01T00:00:08.000Z", "response_item",
         {"type": "function_call_output", "call_id": "call_1", "output": "ok"}),
    _row("2026-06-01T00:00:08.100Z", "event_msg",
         {"type": "exec_command_end", "call_id": "call_1", "exit_code": 0}),
    _row("2026-06-01T00:00:09.000Z", "response_item",
         {"type": "function_call", "name": "exec_command",
          "arguments": json.dumps({"cmd": "false"}), "call_id": "call_2"}),
    _row("2026-06-01T00:00:10.000Z", "response_item",
         {"type": "function_call_output", "call_id": "call_2", "output": "boom"}),
    _row("2026-06-01T00:00:10.100Z", "event_msg",
         {"type": "exec_command_end", "call_id": "call_2", "exit_code": 1}),
    _row("2026-06-01T00:00:11.000Z", "response_item",
         {"type": "custom_tool_call", "status": "completed", "name": "apply_patch",
          "input": "*** Begin Patch\n*** Add File: a.txt\n+x", "call_id": "call_3"}),
    _row("2026-06-01T00:00:12.000Z", "response_item",
         {"type": "custom_tool_call_output", "call_id": "call_3",
          "output": json.dumps({"output": "Success"})}),
    # Second, non-tracked user turn.
    _row("2026-06-01T00:00:20.000Z", "event_msg",
         {"type": "user_message", "message": "thanks, what's next?"}),
    _row("2026-06-01T00:00:22.000Z", "response_item",
         {"type": "message", "role": "assistant",
          "content": [{"type": "output_text", "text": "Next steps…"}]}),
]


@pytest.fixture
def rollout_file(tmp_path: Path) -> Path:
    p = tmp_path / "rollout-2026-06-01T00-00-00-sess-abc.jsonl"
    p.write_text("\n".join(json.dumps(r) for r in _ROLLOUT), encoding="utf-8")
    return p


_SCHEMA_KEYS = {
    "schema_version", "trajectory_id", "session_id", "project_dir", "block_index",
    "skill", "command", "command_args", "language", "model", "start_time",
    "end_time", "duration_ms", "stats", "final_text", "events",
}


def test_tracked_only_segmentation(rollout_file: Path) -> None:
    trajs = cb.extract_trajectories(rollout_file, "sess-abc", "/tmp/proj")
    # Only the $diagnose turn opens a block by default.
    assert len(trajs) == 1
    assert trajs[0]["skill"] == "diagnose"
    assert trajs[0]["command"] == "$diagnose"


def test_schema_parity(rollout_file: Path) -> None:
    t = cb.extract_trajectories(rollout_file, "sess-abc", "/tmp/proj")[0]
    assert _SCHEMA_KEYS <= set(t.keys())
    assert t["agent"] == "codex"
    kinds = [e["kind"] for e in t["events"]]
    assert kinds[0] == "user_command"
    assert "thinking" in kinds and "text" in kinds and "tool_call" in kinds


def test_tool_pairing_and_error_mapping(rollout_file: Path) -> None:
    t = cb.extract_trajectories(rollout_file, "sess-abc", "/tmp/proj")[0]
    calls = {e["tool_use_id"]: e for e in t["events"] if e["kind"] == "tool_call"}
    assert set(calls) == {"call_1", "call_2", "call_3"}
    # Outputs paired by call_id.
    assert calls["call_1"]["output"] == "ok"
    assert calls["call_3"]["output"] == json.dumps({"output": "Success"})
    # exit_code drives is_error.
    assert calls["call_1"]["is_error"] is False
    assert calls["call_2"]["is_error"] is True
    assert calls["call_3"]["is_error"] is False  # no exec_command_end → not an error
    # Tool-call duration spans function_call → its output row.
    assert calls["call_1"]["duration_ms"] == 2000


def test_encrypted_reasoning_not_recorded(rollout_file: Path) -> None:
    t = cb.extract_trajectories(rollout_file, "sess-abc", "/tmp/proj")[0]
    think = next(e for e in t["events"] if e["kind"] == "thinking")
    assert think["content_recorded"] is False
    assert think["text"] == ""


def test_stats(rollout_file: Path) -> None:
    t = cb.extract_trajectories(rollout_file, "sess-abc", "/tmp/proj")[0]
    s = t["stats"]
    assert s["n_tool_calls"] == 3
    assert s["n_tool_errors"] == 1
    assert s["n_thinking"] == 1
    assert s["n_text"] >= 1
    assert s["tool_counts"] == {"exec_command": 2, "apply_patch": 1}


def test_all_turns_includes_untracked(rollout_file: Path) -> None:
    trajs = cb.extract_trajectories(
        rollout_file, "sess-abc", "/tmp/proj", include_all_turns=True)
    assert len(trajs) == 2
    assert trajs[0]["skill"] == "diagnose"
    assert trajs[1]["skill"] == "turn"


def test_resolve_session_by_cwd(tmp_path: Path, monkeypatch) -> None:
    # Lay out ~/.codex/sessions/<date>/rollout-*.jsonl and resolve by cwd.
    root = tmp_path / "sessions"
    day = root / "2026" / "06" / "01"
    day.mkdir(parents=True)
    f = day / "rollout-2026-06-01T00-00-00-sess-abc.jsonl"
    f.write_text("\n".join(json.dumps(r) for r in _ROLLOUT), encoding="utf-8")

    monkeypatch.setattr(cb, "sessions_root", lambda: root)

    jsonl_path, sid, project_dir = cb.resolve_session(cwd="/tmp/proj")
    assert jsonl_path == f
    assert sid == "sess-abc"
    assert str(project_dir) == "/tmp/proj"

    # By session id, too.
    jsonl_path2, sid2, _ = cb.resolve_session(session_id="sess-abc")
    assert jsonl_path2 == f and sid2 == "sess-abc"

    with pytest.raises(FileNotFoundError):
        cb.resolve_session(cwd="/no/such/dir")


@pytest.mark.parametrize("option", [[], ["--no-push"], ["--push"]])
def test_export_is_opt_in(option, monkeypatch, tmp_path, rollout_file, capsys):
    from observability import run as runner

    calls = []
    monkeypatch.setattr(runner.agents, "get_backend", lambda *a, **kw: cb)
    monkeypatch.setattr(cb, "resolve_session", lambda **kw: (rollout_file, "demo", tmp_path))
    monkeypatch.setattr(runner.jaeger, "ensure_jaeger",
                        lambda *a, **kw: calls.append("ensure") or {})
    monkeypatch.setattr(runner.otel_export, "push_to_jaeger",
                        lambda *a, **kw: calls.append("push") or (True, "ok"))
    args = ["--agent", "codex", "--out-dir", str(tmp_path), "--json", *option]
    assert runner.main(args) == 0
    summary = json.loads(capsys.readouterr().out)
    assert list((tmp_path / "demo" / "otel").glob("*.otlp.json"))
    assert summary["push"]["attempted"] == (option == ["--push"])
    assert calls == (["ensure", "push"] if option == ["--push"] else [])
