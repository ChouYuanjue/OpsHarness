#!/usr/bin/env python3
# Copyright (c) 2026 ByteDance Ltd. and/or its affiliates
# SPDX-License-Identifier: MIT

"""OpsHarness Observability — turn an agent session into RCA trajectories.

Works with both Claude Code and Codex (``--agent auto`` detects which produced the
session). Pipeline:
    1. locate the session rollout JSONL (current session by default)
    2. segment it into OpsHarness blocks (one per setup / diagnose / ...)
    3. write a structured trajectory JSON + a human-readable Markdown per block
    4. write OTLP/JSON traces locally and optionally send them to Jaeger

Run from the repo root:

    python observability/run.py                         # current session (auto agent)
    python observability/run.py --agent codex           # force the Codex backend
    python observability/run.py --session-id <id>       # a specific session
    python observability/run.py --project <path|folder> # a specific project / cwd
    python observability/run.py --all-turns             # Codex: every user turn, not
                                                        #   just $<skill> invocations
    python observability/run.py --no-push               # skip Jaeger push
    python observability/run.py --push --endpoint http://localhost:4318/v1/traces

A machine-readable JSON summary is printed last (between SUMMARY markers) so the
observability skill can read it and enrich the Markdown reports.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import agents  # noqa: E402
import jaeger  # noqa: E402
import markdown_report  # noqa: E402
import otel_export  # noqa: E402

_DEFAULT_ENDPOINT = "http://localhost:4318/v1/traces"
_JAEGER_UI = "http://localhost:16686"
_JAEGER_HINT = (
    "Jaeger not reachable — start it with:\n"
    "  docker run --rm -d --name jaeger -p 127.0.0.1:16686:16686 -p 127.0.0.1:4318:4318 "
    "jaegertracing/all-in-one:latest\n"
    "then re-run, or push the saved otel/*.otlp.json yourself."
)


def _default_out_dir() -> Path:
    return Path(__file__).resolve().parent / "output"


def run(
    session_id: str | None = None,
    project: str | None = None,
    cwd: str | None = None,
    out_dir: str | None = None,
    endpoint: str = _DEFAULT_ENDPOINT,
    push: bool = False,
    auto_start_jaeger: bool = True,
    lang: str | None = None,
    agent: str = "auto",
    all_turns: bool = False,
) -> dict:
    backend = agents.get_backend(
        agent, session_id=session_id, project=project, cwd=cwd)
    jsonl_path, sid, project_dir = backend.resolve_session(
        session_id=session_id, project=project, cwd=cwd)

    if backend.AGENT == "codex":
        trajs = backend.extract_trajectories(
            jsonl_path, sid, project_dir, include_all_turns=all_turns)
    else:
        trajs = backend.extract_trajectories(jsonl_path, sid, project_dir)

    base = Path(out_dir) if out_dir else _default_out_dir()
    session_out = base / sid
    otel_out = session_out / "otel"
    session_out.mkdir(parents=True, exist_ok=True)
    otel_out.mkdir(parents=True, exist_ok=True)

    written: list[dict] = []
    all_otlp_rs: list[dict] = []

    for traj in trajs:
        stem = f"trajectory_{traj['block_index']:02d}_{traj['skill']}"
        json_path = session_out / f"{stem}.json"
        md_path = session_out / f"{stem}.md"
        otlp_path = otel_out / f"{stem}.otlp.json"

        json_path.write_text(
            json.dumps(traj, ensure_ascii=False, indent=2), encoding="utf-8")
        md_path.write_text(
            markdown_report.render_markdown(traj, lang=lang), encoding="utf-8")

        rs = otel_export.trajectory_to_resource_spans(traj)
        all_otlp_rs.append(rs)
        otlp_path.write_text(
            json.dumps({"resourceSpans": [rs]}, ensure_ascii=False, indent=2),
            encoding="utf-8")

        written.append({
            "block_index": traj["block_index"],
            "skill": traj["skill"],
            "command": traj["command"],
            "language": traj["language"],
            "start_time": traj["start_time"],
            "end_time": traj["end_time"],
            "duration_ms": traj["duration_ms"],
            "stats": traj["stats"],
            "trace_id": otel_export._trace_id(traj["trajectory_id"]),
            "json": str(json_path),
            "markdown": str(md_path),
            "otlp": str(otlp_path),
        })

    # Ensure Jaeger is up (auto-start if needed), then push with file-fallback.
    push_result = {"attempted": False, "ok": False, "message": "skipped"}
    if push and trajs:
        jaeger_status = jaeger.ensure_jaeger(endpoint, auto_start=auto_start_jaeger)
        combined = {"resourceSpans": all_otlp_rs}
        ok, msg = otel_export.push_to_jaeger(combined, endpoint=endpoint)
        push_result = {"attempted": True, "ok": ok, "message": msg,
                       "endpoint": endpoint, "jaeger": jaeger_status}

    return {
        "agent": backend.AGENT,
        "session_id": sid,
        "project_dir": str(project_dir),
        "jsonl_path": str(jsonl_path),
        "n_trajectories": len(trajs),
        "output_dir": str(session_out),
        "trajectories": written,
        "push": push_result,
        "jaeger_ui": _JAEGER_UI,
    }


def _print_human(summary: dict) -> None:
    print(f"\nAgent     : {summary.get('agent', '?')}")
    print(f"Session   : {summary['session_id']}")
    print(f"Rollout   : {summary['jsonl_path']}")
    print(f"Output    : {summary['output_dir']}")
    print(f"Blocks    : {summary['n_trajectories']} OpsHarness trajectory(ies)\n")
    for w in summary["trajectories"]:
        st = w["stats"]
        print(f"  [{w['block_index']:02d}] {w['skill']:<12} "
              f"tools={st['n_tool_calls']:>3} think={st['n_thinking']:>3} "
              f"errs={st['n_tool_errors']:>2}  dur={(w['duration_ms'] or 0)//1000:>5}s")
        print(f"       json: {w['json']}")
        print(f"       md  : {w['markdown']}")
    p = summary["push"]
    print()
    jz = p.get("jaeger") or {}
    for step in jz.get("steps", []):
        print(f"Jaeger    · {step}")
    ui = jz.get("ui", summary["jaeger_ui"])
    if not p["attempted"]:
        print("Jaeger    : local files only")
    elif p["ok"]:
        verb = "auto-started + pushed" if jz.get("started") else "pushed"
        print(f"Jaeger    : {verb} OK ({p['message']}) → {ui}")
    else:
        print(f"Jaeger    : push failed ({p['message']}). "
              f"OTLP/JSON saved under {summary['output_dir']}/otel/")
        if jz.get("hint"):
            print("            " + jz["hint"].replace("\n", "\n            "))
        else:
            print("            " + _JAEGER_HINT.replace("\n", "\n            "))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="OpsHarness session → trajectories + OTel")
    ap.add_argument("--agent", choices=agents.AGENT_CHOICES, default="auto",
                    help="which agent produced the session (default: auto-detect)")
    ap.add_argument("--session-id", help="session id (default: current session)")
    ap.add_argument("--project",
                    help="project: a path/cwd (both agents) or a "
                         "~/.claude/projects folder name (Claude)")
    ap.add_argument("--cwd", help="working dir used to locate the session")
    ap.add_argument("--all-turns", action="store_true",
                    help="Codex: emit every user turn, not just $<skill> invocations")
    ap.add_argument("--out-dir", help="output root (default: observability/output)")
    ap.add_argument("--endpoint", default=_DEFAULT_ENDPOINT, help="OTLP HTTP endpoint")
    export = ap.add_mutually_exclusive_group()
    export.add_argument("--push", action="store_true", help="send recorded spans to Jaeger")
    export.add_argument("--no-push", dest="push", action="store_false", help="write files only (default)")
    ap.set_defaults(push=False)
    ap.add_argument("--no-auto-start-jaeger", action="store_true",
                    help="do not auto-start Jaeger if it is not running")
    ap.add_argument("--lang", choices=["zh", "en"], help="force summary language")
    ap.add_argument("--json", action="store_true", help="print only the JSON summary")
    args = ap.parse_args(argv)

    try:
        summary = run(
            session_id=args.session_id, project=args.project, cwd=args.cwd,
            out_dir=args.out_dir, endpoint=args.endpoint,
            push=args.push, auto_start_jaeger=not args.no_auto_start_jaeger,
            lang=args.lang, agent=args.agent, all_turns=args.all_turns,
        )
    except (FileNotFoundError, ValueError) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0

    _print_human(summary)
    print("\n===OPSHARNESS_OBSERVABILITY_SUMMARY===")
    print(json.dumps(summary, ensure_ascii=False))
    print("===END_SUMMARY===")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
