---
name: evaluate
description: Label and score diagnosis trajectories against ground truth or user feedback — turn raw rollouts into evaluated trajectories (each gets a label.json recording its true answer, whether it was correct, and its cost). Produces the evaluated trajectories that /ops-harness:evolve learns from.
when_to_use: "After one or more diagnoses, when you have ground truth (a label file) or feedback and want to score those runs — for a quick accuracy/cost report, or to prepare evaluated trajectories for evolve"
---

# /ops-harness:evaluate — Label & Score Diagnosis Trajectories

## Core Principle

A raw trajectory carries **no feedback** — it records what the agent did, not whether it
was right. Evaluate attaches that judgment: for each diagnosis it writes a sidecar
**`label.json`** (an *evaluated trajectory*) recording

1. the **ground truth** — the real answer as a unified `root_causes` list (each root is
   `{root cause occurrence datetime, root cause component, root cause reason}` with an
   optional `time_tolerance_minutes`; a `None`/empty axis is simply **not scored**),
2. the **score** — the **standardized field-point score** (identical to the experiment
   framework): `Score = MatchedPoints / TotalPoints` with Top-1/3/5 prefix scoring and
   bitmask-DP multi-fault assignment; `verdict.final_correct` defaults to **Top-1**
   correctness (the agent's #1 answer fully matched the asked fields),
3. the **cost** — tokens, time, rounds, tool-errors, and a normalized `cost_score`.

> **Scoring is the same ruler everywhere.** The diagnosis's final answer is the
> standardized JSON (rank keys `"1".."5"`); scoring runs through the vendored
> `evolve/standard_eval/` core (copied verbatim from the experiment framework), so an
> evolve evaluation and a framework batch evaluation produce byte-identical verdicts.

To score a batch of exported predictions, use [evaluate_predictions.py](../../evaluation/evaluate_predictions.py)
with the [example input formats](../../evaluation/examples/). Keep source,
verification and final-test membership with each run's records.

**The ground-truth / feedback source has no fixed format** — it may be a CSV of fault
injections, a task rubric, a free-text report, a one-line user correction. So there is
**no parser** here: *you* read the source and **semantically** decide which entry
corresponds to each trajectory's task, then extract the truth. The deterministic substrate
(`evolve/run.py`) does only the objective, mechanical parts — surfacing the source's raw
content, parsing the RCA prediction, computing the verdict and cost, and persisting the
label. The matching judgment is yours; that is the whole point (a brittle column-parser
would break on the next dataset).

Evaluation is **post-hoc and legitimately sees ground truth** — this is separate from
diagnosis, which never does. The guard still blocks ground-truth filenames in tool
commands; you read the source through the substrate's reader by pointing at its
**directory**, so no blocked filename ever appears in a command (details below).

## Prerequisites

Resolve the **active dataset** as in diagnose (`OPSHARNESS_DATASET` env var first, else `tools/_active.json`) → `<DS>`. No setup
beyond a completed diagnosis session (or trajectory JSON) to score, plus a ground-truth /
feedback source (a file/dir) *or* a direct user assertion.

## Input

```
/ops-harness:evaluate <sessions|trajectories> [<ground-truth path>]
/ops-harness:evaluate <case|session> --result correct
/ops-harness:evaluate <case|session> --result wrong --correct-component <C> --correct-reason <R>
```

`<sessions>` may be session id(s) (add the project if they were run elsewhere) or
trajectory JSON path(s). The ground truth may be a **file or its directory** (agent reads
it), or supplied inline as a **direct correction** (`--result` / `--correct-*`).

---

## Process

### Phase 1 — Reconstruct trajectories

Materialise the diagnose trajectories from the session(s) via observability (Evolve/
Evaluate never re-parse a raw rollout):

```bash
python evolve/run.py materialise --session-id <id> [--project <path-or-folder>]
```

Parse the `===OPSHARNESS_EVOLVE_SUMMARY===` JSON for each diagnose trajectory's `json`
path and its `command_args` (the task it was asked to do). For trajectory paths the user
gave directly, skip this. For headless **stage runs** (`stage run`, see
`skills/evolve/SKILL.md`), the session's cwd was the stage root — pass
`--project <stage_root>` along with the run's `session_id`.

### Phase 2 — Obtain the ground truth per trajectory

**A. Ground-truth / feedback file.** Dump its content (no parsing) and read it:

```bash
python evolve/run.py read-gt --path "<the source's DIRECTORY>"
```

> **Point `--path` at the containing directory** (or any path *not* containing a blocked
> filename like `record.csv` / `metadata.txt`). The reader opens the file(s) inside, so
> the guard permits the command. Never put the blocked filename in a tool call.

Then, for **each trajectory**, reason over the dumped content:

- Identify the trajectory's **task** — its diagnosed time window and what was asked (from
  `command_args` and the report's `Time Range`).
- **Semantically match** that task to the right ground-truth entry. The robust key is
  usually **time**: find the injection/event whose timestamp falls in the task window
  (read whichever column actually carries a human time — don't assume a name). Cross-check
  with any task description.
- Extract the **truth**: root-cause `component`, `reason`/fault-type, and `time` if given.
- If the source includes a **scoring rubric** (e.g. a `scoring_points` / instruction field
  stating "the only root cause reason is X" or "time within 1 min of Y"), note it — it
  defines what *correct* means for that task, which may differ from a plain
  component+reason match.

**B. Direct user feedback.** If the user asserted the result inline (`--result correct`,
or `--result wrong --correct-component <C> --correct-reason <R>`), take that as the truth /
verdict directly — no file to read.

### Phase 3 — Label each trajectory

Attach the truth and let the substrate compute the objective verdict + cost and persist
the sidecar `label.json`:

```bash
# single-fault truth (each axis you omit is left unscored):
python evolve/run.py --dataset <DS> label --trajectory <traj.json> \
  --component "<truth component>" --reason "<truth reason>" [--rc-time "<truth time>"] \
  [--time-tolerance-minutes 1] \
  --gt-source "<source>" --match-note "<why this entry matches this task>" \
  [--correct auto|yes|no] [--notes "<rubric-based rationale>"]

# multi-fault truth — pass the standardized root_causes list directly:
python evolve/run.py --dataset <DS> label --trajectory <traj.json> \
  --root-causes '[{"root cause component":"frontend-0","root cause reason":"cpu",
                   "root cause occurrence datetime":"","time_tolerance_minutes":1}]' \
  --gt-source "<source>" --match-note "..."
```

- Pass `--dataset <DS>` (or set `OPSHARNESS_DATASET`) so the right per-dataset reason
  normalizer applies. The substrate parses the trajectory's standardized prediction
  (rank `"1".."5"`), scores it against your truth via the shared `standard_eval` ruler
  (component set-overlap + per-dataset reason match + time tolerance, field-point +
  Top-1/3/5), and writes `<traj>.label.json` next to the trajectory.
- **Judge against the rubric, override when needed.** The deterministic verdict is a
  baseline. If the task's rubric makes it right or wrong in a way the plain match misses
  (e.g. only the *reason* is scored; or two component names denote the same entity across
  modalities), set `--correct yes|no` with a `--notes` rationale. Be honest and specific.
- For **direct feedback** mode, pass the user's correction as `--component/--reason` and
  `--correct yes|no`.

### Phase 4 — Report

Roll the labels up into an accuracy + cost report:

```bash
python evolve/run.py aggregate <traj.json ...>        # or --session-id <id> [--project P]
```

Report to the user, per trajectory and in aggregate, the **standard metrics**:
**Acc@1 / Acc@3 / Acc@5** (Top-K accuracy), **Partial Acc@1**, **Avg Score**, and
**average cost** (`Avg Tokens` / `Avg Elapsed Seconds` / `cost_score`), plus any
trajectory left `unlabeled`. The `summary` field carries the full per-dataset/subset
breakdown (same shape as the framework's `eval_summary`). Top-1 is the headline (the
agent's #1 answer); Avg Score additionally rewards partial matches and good ranking.

## Output

**Evaluated trajectories** — each trajectory JSON now has a sibling `*.label.json`
(`ground_truth.root_causes` · `prediction.root_causes` · `score` + `score_merged` (full
per-case standard score) · `verdict` incl. `final_correct` / `top1_correct` /
`top3_correct` · `cost` · `cost_score`) under `observability/output/<sid>/`. These are
exactly what **`/ops-harness:evolve`** consumes: positives (Top-1 correct, cheap) → distil
success patterns; negatives → diff vs truth → fixes.

## Constraints

### NEVER
- **Never parse the ground-truth source with assumed columns / a fixed schema.** Read it
  and match semantically — the format is not fixed.
- **Never type a blocked ground-truth filename** (`record.csv` / `metadata.txt`) into a
  tool command — point `read-gt` at the directory instead.
- **Never let evaluation truth leak into a diagnosis.** Evaluate is post-hoc; it does not
  run diagnosis, and the truth it surfaces stays in the labels.
- **Never invent a match.** If no ground-truth entry plausibly corresponds to a
  trajectory's task, leave it unlabeled and say so.

### ALWAYS
- Reuse observability for trajectories and `evolve/run.py` for the objective scoring.
- Match primarily by the **task time window**; corroborate with the description / rubric.
- Record **why** each match holds (`--match-note`) and any rubric-based override
  (`--correct` + `--notes`), so a human can audit the label.
- Surface accuracy **and** cost — a correct-but-expensive run is not a clean win.

## Reference

- Substrate: `evolve/README.md` (reader, scoring model, label.json schema).
- Trajectory source: `skills/observability/SKILL.md`.
- What consumes the labels: `skills/evolve/SKILL.md`.
