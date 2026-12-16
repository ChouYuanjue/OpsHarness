---
name: observability
description: Reconstruct OpsHarness diagnosis trajectories from an agent session (Claude Code or Codex) — extract setup/diagnose blocks, write trajectory JSON + a human-readable summary, and visualize as OpenTelemetry traces in Jaeger
when_to_use: "After running setup/diagnose, when you want to inspect, profile, or archive how a diagnosis session actually unfolded (tool calls, reasoning, results, timings)"
---

# /ops-harness:observability — Diagnosis Trajectory Observability

## Core Principle

Your agent records each session as a rollout JSONL — Claude Code under
`~/.claude/projects/<project>/<session-id>.jsonl`, Codex under
`~/.codex/sessions/YYYY/MM/DD/rollout-*.jsonl`. This skill turns that raw log
into **per-activity trajectories**: it isolates each OpsHarness block (one
`setup`, each `diagnose`, etc.), reconstructs the full agent logic inside it
(commands, reasoning, tool calls + their results, text output, timings), and
makes it inspectable as files **and** as OpenTelemetry traces in Jaeger.

The deterministic work — detecting which agent produced the session, locating it,
parsing the JSONL (each agent's schema handled by its own backend), segmenting
blocks, building OTLP spans, pushing to Jaeger — is done by
`observability/run.py` (`--agent auto` by default). **Your job is the part that
needs judgment:** read each reconstructed trajectory and write a faithful,
readable narrative of what the diagnosis actually did and concluded, in the
user's language.

## What a trajectory is

One **block** = one continuous OpsHarness activity. On Claude Code a block runs
from a `/ops-harness:<skill>` command to the user's next command; on Codex a block
is the user turn that invokes a skill (`$<skill>`) up to the next user turn (use
`--all-turns` to capture every turn, not just skill invocations). Each block
becomes one trajectory with:

- a **JSON file** (`trajectory_NN_<skill>.json`) — the complete, structured
  record: every event (`user_command`, `thinking`, `text`, `tool_call`,
  `user_message`, `system`) with timestamps, durations, full tool inputs and
  full tool outputs, token usage, and per-tool counts.
- a **Markdown file** (`trajectory_NN_<skill>.md`) — a human-readable, detailed
  report (overview, tool breakdown, full timeline, final output) in the user's
  language. You enrich this with a narrative (below).
- an **OTLP/JSON trace** (`otel/trajectory_NN_<skill>.otlp.json`) — optionally sent to
  Jaeger. The trace is the block; spans are the individual tool calls, reasoning
  steps, and tool outputs, each with a start time and duration.

## Input

```
/ops-harness:observability                       # the current session (default)
/ops-harness:observability <session-id>          # a specific session
/ops-harness:observability <session-id> <project>  # also override the project
```

On Codex invoke the same skill as `$observability` (or via `/skills`). `<project>`
may be an absolute path/cwd (both agents) or an encoded `~/.claude/projects` folder
name (Claude). With no arguments, the **current** session in the **current**
project is used — the runner picks the most recently written rollout, which is this
session, and auto-detects whether Claude Code or Codex produced it.

## Process

### Phase 1 — Run the reconstruction

From the repo root, run the runner. Pass through any session/project the user
named; otherwise let it default to the current session. `--agent` defaults to
`auto` (detects Claude vs Codex); force it if needed.

```bash
python observability/run.py                       # current session, auto agent
python observability/run.py --agent codex         # force the Codex backend
python observability/run.py --session-id <id>     # specific session
python observability/run.py --session-id <id> --project <path-or-folder>
python observability/run.py --all-turns           # Codex: every user turn
```

Keep traces local by default. They may contain commands and sensitive tool output.
Add `--push` only for a requested Jaeger export to an authorized endpoint.
The runner writes artifacts under `observability/output/<session-id>/` and prints a
machine-readable JSON block between `===OPSHARNESS_OBSERVABILITY_SUMMARY===` and
`===END_SUMMARY===`. **Parse that JSON** — it lists every trajectory with its
skill, time range, stats, file paths, `trace_id`, and the push result.

If the user gave no block worth tracking (the session has no setup/diagnose),
the runner reports zero trajectories — say so and stop.

### Phase 2 — Read each trajectory and write its narrative

For each trajectory in the summary, read its JSON file (the full record). Then
**enrich its Markdown report** by inserting a narrative section near the top
(after the title, before `## Overview`) — use Edit to add a section such as:

- **执行摘要 / Executive Summary** — what this block set out to do (from
  `command_args`) and what it concluded (`final_text` and the last text events).
- **诊断叙事 / How it unfolded** — walk the real logic: which tools were chained
  in which order, what each key step found, how the reasoning progressed through
  the stages, where tool errors occurred and how the agent recovered. Ground
  every claim in concrete events (tool names, inputs, output numbers, timings)
  from the JSON — do not invent steps.
- For a **diagnose** block, surface the RCA outcome (root-cause component, fault
  type, confidence, key evidence) if present in the events.
- For a **setup** block, surface what was configured (dataset, schema bindings,
  on-disk layout, knowledge bootstrapped).

Write the narrative in the trajectory's `language` (the runner detects it; the
user's language). Keep it faithful and specific — this document is how a human
reviews the diagnosis without replaying the whole session.

Note honestly when data is missing: extended-thinking plaintext is **not**
persisted in either agent's rollout — Claude Code keeps only the thinking
signature, and Codex stores reasoning as `encrypted_content` — so `thinking`
events carry `content_recorded: false`. Reconstruct reasoning from the visible
text events and the tool sequence, not from the model's hidden chain-of-thought.
Don't fabricate hidden reasoning.

### Phase 3 — Report visualization status

When `push.attempted` is false, report the local files and skip Jaeger setup.
With `--push`, `run.py` checks Jaeger before sending traces: if the OTLP endpoint is local
and unreachable, it starts the Docker daemon (macOS, via Docker Desktop) and the
Jaeger all-in-one container, waits for the receiver, then pushes. You don't tell
the user to start Jaeger by hand unless the runner reports it could not.

Read `push.ok` and `push.jaeger` (`{status, started, steps, hint, ui}`) from the
summary:

- **`push.ok` true** → traces are live in Jaeger at `push.jaeger.ui`
  (default `http://localhost:16686`), service `opsharness`, one trace per block.
  If `push.jaeger.started` is true, mention OpsHarness started Jaeger for them.
  Point out they can profile per-tool-call / per-reasoning-step durations there.
- **`push.ok` false** → auto-start could not finish; `push.jaeger.status` says
  why (`no_docker_cli`, `no_docker_daemon`, `port_conflict`, `container_failed`,
  `timeout`, `remote_unreachable`). Relay `push.jaeger.hint` verbatim. The
  OTLP/JSON files are saved under `output/<session-id>/otel/` and can be pushed
  later by simply re-running. Only ask the user to act when OpsHarness genuinely
  cannot (e.g. Docker Desktop needs an interactive login, or a non-macOS daemon
  needs privileges).

Pass `--no-auto-start-jaeger` to disable auto-start (e.g. in CI), or `--no-push`
to skip Jaeger entirely and only produce files.

### Phase 4 — Summarize the deliverables

List, per block, the trajectory JSON + Markdown paths, the headline stats (tool
calls, errors, duration), and the Jaeger trace link if export succeeded. Keep it scannable.

## Constraints

- **Read-only on the source.** Never modify the rollout JSONL or anything under
  `~/.claude/projects/` or `~/.codex/sessions/`. All output goes under
  `observability/output/`.
- **Faithful reconstruction.** The trajectory must reflect what actually
  happened — every tool call and result, no omitted turns within a block. If you
  summarize, summarize on top of the complete JSON, never instead of it.
- **No ground-truth leakage concerns here** — observability runs *after* a
  diagnosis and only reorganizes what the agent already did; it does not read
  the dataset's ground truth.
- **User's language** for the narrative and human-readable summary.

## Reference

- `observability/README.md` — module architecture, the trajectory schema, the
  OTLP span model, and Jaeger setup.
