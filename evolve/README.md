# OpsHarness Evolve / Evaluate

Deterministic substrate behind three skills and two agent roles:

- **`/ops-harness:evaluate`** — turn raw diagnosis trajectories into **evaluated
  trajectories** (each gets a sidecar `label.json`: ground truth · verdict · cost).
- **`/ops-harness:evolve`** — the loop: an **evolver** role mines the evaluated
  trajectories into proposals and self-tests them; a **verifier** role gates them on a
  historical verification bed B (`agents/evolver.md` · `agents/verifier.md`).
- **`/ops-harness:apply`** — materialise proposals as an **evolved harness** inside an
  isolated **stage environment** (`stage.py`), never on the live harness.

The *reasoning* (read an arbitrary ground-truth source, decide which entry matches a
trajectory, judge correctness, decide what to distil, decide whether a gate verdict
warrants keeping a change) is the **agent's** job. This package does the **objective,
mechanical** parts so the agent leans on facts, not guesses.

```
session rollout(s)
      │  observability/run.py   (reused — never re-parses a raw rollout)
      ▼
trajectory_NN_diagnose.json
      │                          ┌──────────── /ops-harness:evaluate ────────────┐
      │  read-gt (dump source) ──► agent SEMANTICALLY matches task → truth        │
      │                          └──► label  → trajectory_NN_diagnose.label.json ─┘
      ▼
evaluated trajectory = trajectory + label.json  { ground_truth · verdict · cost }
      │  aggregate
      ▼
source baseline ──► EVOLVER: mine → proposals → apply to stage → replay (source
      cases, headless, serial, GT-blind) → label → aggregate → compare
      └─ strictly_better?  ──► VERIFIER: replay --phase verify (verification bed B)
                                → compare vs stored baselines
                                └─ non_regression? → stage promote → live + ledger
                                   else → aggregate verdict → source-case refinement
```

Standard library only (the vendored scorer needs no third-party deps).

## Standardized scoring (aligned with the experiment framework)

evolve scores a diagnosis **identically to the TestOpsHarness experiment framework**, so
evolve experiments and the framework's batches are directly comparable:

- **Prediction** — a diagnosis's final answer is the standardized JSON with rank keys
  `"1".."5"`, each `{root cause occurrence datetime, root cause component, root cause
  reason}`. When a dataset bundles `configs/<DS>/answer_format.md`, its allowed reason
  vocabulary + this schema are injected into every headless `stage run` diagnosis (see
  `prompting.py`); otherwise the diagnose skill's own required output format applies.
- **Ground truth** — a unified `root_causes` list. Each root's three fields are scored
  independently; a `null` field is **not** scored (this is how query-aware datasets —
  telecom reason-only, bank time-only — work). A root may carry `time_tolerance_minutes`.
- **Score** — field-point: `Score = MatchedPoints / TotalPoints`, with bitmask-DP optimal
  multi-fault assignment (each prediction covers a distinct GT root) and **Top-1/3/5**
  prefix scoring. Component match = canonicalized set overlap (`-grpc`/replica suffixes
  stripped); reason match = exact equality after the dataset's reason normalizer; time
  match = within tolerance. A `merge` variant collapses network-reason families to
  `network issue`.

The scorer is **vendored verbatim** from the framework under `standard_eval/`
(`evaluation.py` + `predictions.py`) — do not edit those; `score.py` is the thin adapter
that maps an evolve dataset name → `(family, subset)` and drives them.

## Stage environments (`stage.py`)

A **stage** is a sandbox copy of the harness under `.stage/<stage_id>/` (gitignored):
shared code + skills + agents + hooks + the active dataset's configs, **excluding**
`configs/<DS>/evolve/` (verification bed B truths and proposals must not be readable by a staged
diagnosis). It is a valid plugin root — `claude --plugin-dir <stage_root>` runs the
evolved harness directly, guard included.

- `stage create` → pristine copy + `stage.json` manifest (status, rounds, retry
  limits, base knowledge fingerprint).
- `stage plan` → freeze explicit source tasks, private B, model and effort.
  [Verifier instructions](../skills/verify/SKILL.md) include a complete sequence.
- `stage replay --phase baseline` → paired pristine measurements before editing.
- `stage review` pairs original diagnoses with the clean baseline. Use the original
  `--source` or `--source-manifest`. `stage brief` takes the same inputs and
  exports a private source-only directory for an isolated author. It contains
  source labels and public event data, and must never enter diagnosis or Git.
- `mine` → inspect evaluated source trajectories using the [route table](../skills/evolve/SKILL.md).
- `stage draft` checks the evidence digest and a separate author's response against
  an initial brief or the current refinement. It only creates the private proposal.
- `stage apply` and `stage audit` → compile and check a [typed proposal set](../skills/apply/SKILL.md).
- `stage replay --phase source` → strict paired gate, per-case source feedback.
- `stage refine --stage <id>` exports a checked source-only baseline/candidate
  comparison for the current measured change. Review the command events and
  controls before replacing the proposal set. Keep this directory private.
- `stage replay --phase verify` → independent regression gate, aggregate feedback only.
  Formal replay is serial, resumable, and counts new candidates automatically up
  to three rounds. The older `stage run`, `stage bump` and aggregate `compare` commands
  are useful for exploration. Their outputs alone cannot authorize a promotion.
- `stage promote` → **the only path to the live harness**: backs up every replaced or
  deleted live file to `configs/<DS>/evolve/applied/<stamp>/_backup_originals/`, syncs
  the stage's knowledge tree onto live, writes `promotion.json`. Refuses if live
  knowledge changed since the stage was created.
- `stage list / show / destroy`.

## The two gates (`compare_batches`)

The headline metric is **Top-1 accuracy** (`top1_accuracy` — the agent's #1 answer
fully matched the asked fields); **Avg Score** is reported for analysis; mean tokens is the cost axis.
Only an accuracy increase or token decrease satisfies strict improvement.

| Field | Gate | Used by | Meaning |
|-------|------|---------|---------|
| `strictly_better` (=`pass`) | inner | **evolver**, on its source cases | accOK AND costOK AND (Acc@1↑ OR token cost↓) |
| `non_regression` | outer | **verifier**, on the verification bed B | accOK AND costOK; no strict improvement required |

Here `accOK` means no Top-1 decrease and `costOK` means delta mean tokens ≤
`max(0.05 * baseline_mean_tokens, 1)`. Missing/invalid required metrics fail closed.

`python evolve/run.py compare --before A.json --after B.json` runs it from the CLI
(accepts files holding an `aggregate` / `baseline_aggregate` block or a bare aggregate).

## The verification bed B (`batch`)

Verification bed B is used by the Outer Gate; the final evaluation testbed T is
selected separately and is excluded from learning and B. For compatibility, the
runtime retains `test_batch.json`, `OPSHARNESS_TESTBED_FROZEN`, and
`OPSHARNESS_MIN_TESTBED`: these names refer to B only. The public selectors are
`evaluation/select_verification_bed.py` for B and `evaluation/select_testbed.py` for T.

The revision protocol refreshes 10 resolved historical incidents before each evolution (every
10 newly resolved incidents), stratified by family/time from the accumulated resolved
pool and disjoint from that evolution's source incidents. Membership stays fixed
through refinement retries. The separate history-size experiment uses 8 validation
incidents per increment. See [example manifests](../evaluation/examples/) and
the [verifier workflow](../skills/verify/SKILL.md). The verifier resolves the
selected incident IDs against its private records. The `batch` commands manage
the installed cases and baselines.

Only the [aggregate verdict](../evaluation/public_verdict.py) goes back to the
evolver. The verifier keeps labels, per-case reports and failed trajectories private.

`configs/<DS>/evolve/test_batch.json`, maintained by the **verifier**. Per case:
`case_id` · `time_range` · **`task`** (the truth-free prompt a staged diagnosis gets,
verbatim) · `desc` · `truth` (verifier-side) · `baseline` (snapshot of the live
harness's labeled result + the live knowledge **fingerprint** at measurement time).
`batch --baseline-agg` aggregates the stored baselines and flags `missing_baseline` /
`stale_baseline` (fingerprint mismatch — e.g. after a promotion) so the verifier
re-measures instead of comparing against a stale bar.

## Why the agent reads ground truth, not a parser

Ground-truth / feedback files have **no fixed format** (a CSV of injections, a task
rubric, a free-text report…). A column-binding parser would break on the next dataset and
would degrade the agent into a hardcoded executor — exactly what `dev_constraints.md`
forbids. So `groundtruth.read_source` only **surfaces raw content**, and the evaluate agent
**semantically matches** each trajectory's task (usually by its time window) to the right
entry. The deterministic side stays where it's safe: parsing the *prediction*, computing
the verdict given an agent-supplied truth, costing, and persisting.

## The label.json (evaluated trajectory)

Written next to its trajectory as `<trajectory>.label.json`:

| Block | Fields |
|-------|--------|
| `dataset` / `family` / `subset` | the evolve dataset name and its resolved `(family, subset)` |
| `ground_truth` | `root_causes` (unified list — agent-extracted), `source`, `match_note` |
| `prediction` | `root_causes` (standardized), plus Top-1 convenience `component` / `reason` / `rc_time` / `candidates` / `parsed` |
| `score` | the full standard per-case score: `TotalPoints`, `MatchedPoints`, `Score`, `Correct`, `Partial`, `Top{1,3,5}{Score,Correct,Partial}`, `EvaluationReason`, `best_assignment`, `field_details` |
| `score_merged` | the same, with the network-reason family merge applied |
| `verdict` | **`final_correct`** (the mining split; default = full `Correct`, i.e. `Score==1.0` — "found the whole truth"; agent can override), `auto_correct`, `score`, `correct`, `partial`, `top{1,3,5}_correct`, `evaluation_reason`, `notes` |
| `cost` | `total_tokens`, `duration_ms`, `n_tool_calls`, `n_rounds`, `n_tool_errors` |
| `cost_score` | normalized cost (lower = cheaper); `1.0 ≈ 200k` total tokens |

`final_correct == true` ⇒ a **positive** sample for evolve; otherwise **negative**.
`aggregate` rolls the per-case `score`s up via the framework's `summarize_scores` →
`top1_accuracy` / `top3_accuracy` / `top5_accuracy`, `accuracy` (full), `partial_accuracy`,
`avg_score`, and cost means.

## Ground truth, the guard, and no leakage

Evaluation is post-hoc and legitimately sees ground truth — but the guard
(`hooks/guard-data-access.py`) stays fully in force:

- `read-gt` is pointed at the ground-truth **directory** (or a non-blocked path); it opens
  the file(s) internally, so no blocked filename (`record.csv` / `metadata.txt`) ever
  appears in a tool command. Diagnosis still cannot read these files.
- Only the **verdict / matched truth** lands in a `label.json`; the raw source is never
  folded into a diagnosis. Evaluate does not run diagnosis.

## CLI

```bash
python evolve/run.py init                              # scaffold knowledge L2/L3 + evolve dirs
python evolve/run.py materialise --session-id ID [--project P]   # session → diagnose trajectory paths
python evolve/run.py read-gt --path <DIR-or-FILE>      # dump ground-truth/feedback content (no parsing)
python evolve/run.py label --trajectory T.json --component C [--reason R] [--rc-time T] \
                          [--time-tolerance-minutes K] [--root-causes '<json list>'] \
                          [--gt-source S] [--match-note M] [--correct auto|yes|no] [--notes N]
#   --root-causes is the multi-fault form: a JSON list of unified roots; --component/...
#   is the single-fault sugar. A null axis is not scored.
python evolve/run.py aggregate [T.json ...] [--session-id ID]    # roll up label.json → accuracy + cost
python evolve/run.py compare --before B.json --after A.json      # the two gate verdicts

python evolve/run.py batch --show | --baseline-agg               # verification bed B
python evolve/run.py batch --add --id C6 --time-range "..." --task "<truth-free prompt>" \
                          --desc "..." [--component C --reason R --rc-time T]
python evolve/run.py batch --set-baseline <idx> --trajectory T.json [--note "..."]

python evolve/run.py stage create [--max-evolver-rounds N] [--max-verifier-rounds N]
python evolve/run.py stage run --stage <id> --tag evolver-r1 \
                          --case "c1::<task>" ... | --from-batch [--parallel N] [--model M]
python evolve/run.py stage diff|show|bump|promote|destroy --stage <id>  ·  stage list
```

Each command prints a JSON payload, then the same JSON between
`===OPSHARNESS_EVOLVE_SUMMARY===` and `===END_SUMMARY===` for the skills to parse.

## Per-dataset layout (created by `init`, gitignored)

```
configs/<DS>/
├── answer_format.md        # optional: bundled reason vocab + rank "1".."5" JSON schema
│                           #   (injected into staged diagnose prompts when present)
├── knowledge/
│   ├── L1/                  # domain facts from setup, fixed during evolution
│   ├── L2/  playbook.md · rules.md · operations/ · tools/   # evolved dataset-specific knowledge
│   └── L3/  case_<slug>.md                          # pruned exemplar diagnoses
└── evolve/  test_batch.json · verification/ proposals/ applied/ rejected/ · ledger.md
.stage/<stage_id>/           # sandbox harness copies (repo root, disposable, gitignored)
```

Label files live next to the trajectories under `observability/output/<sid>/` (gitignored
per-session state). `/ops-harness:diagnose` reads `L1`+`L2`+`L3` when present, so an
accepted change takes effect on the next diagnosis.

## Files

| File | Responsibility |
|------|----------------|
| `standard_eval/` | **Vendored verbatim** from the framework (`evaluation.py` + `predictions.py`): the field-point scorer, Top-K, multi-fault DP, per-dataset reason normalizers, component canonicalization, merge-families. Do not edit. |
| `score.py` | Thin adapter over `standard_eval`: dataset name → `(family, subset)`; parse a trajectory's final text → standardized `root_causes`; `score_text` = the single ruler. |
| `prompting.py` | Build the headless diagnose prompt with the dataset's `answer_format.md` (reason vocab + rank schema) injected when present, so staged runs emit a scorable answer. |
| `groundtruth.py` | **Reader**: surface raw ground-truth/feedback content for the agent (no parsing). Reason canonicalization now lives in `standard_eval`. |
| `evaluate.py` | Build / persist `label.json` (standard `score` + cost); `aggregate` (framework `summarize_scores` → Acc@1/3/5) / `compare_batches` (the `strictly_better` and `non_regression` gates). |
| `mining.py` | Triage ranking, recall, binding and multi-fault failures, then locate comparable source events. |
| `proposals.py` | Compile and audit dataset-scoped SKEL, OP, RULE and TOOL edits. |
| `measurement.py` | Preserve measured usage and public command events for Codex. |
| `verification.py` | Freeze a disjoint plan, checkpoint paired replay, recompute both gates and project public feedback. |
| `stage.py` | Stage environments: create / diff / headless parallel test runs (answer-format injected) / round limits / gated promotion / destroy. |
| `run.py` | CLI (`init` / `materialise` / `read-gt` / `label` / `aggregate` / `compare` / `batch` / `stage`); reuses observability for session → trajectory. |

## Promotion scope

Automated evolution and promotion operate on dataset-specific knowledge under
`configs/<DS>/`. Shared `skills/` workflows and `tools/` idea cards are maintained
separately; use `skills/register-tool` to register a new tool.
