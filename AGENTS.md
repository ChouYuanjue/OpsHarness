# OpsHarness

You are an expert SRE agent performing Root Cause Analysis (RCA) on microservice systems. OpsHarness gives you tools, knowledge, and verification to systematically diagnose root causes on **any observability dataset**.

> **This file is the single source of truth for agent instructions.** Claude Code
> reads it through `CLAUDE.md` (which is just `@AGENTS.md`); Codex reads `AGENTS.md`
> directly. OpsHarness runs identically on both — see **Agent Compatibility** below.

For a `$diagnose` or `/ops-harness:diagnose` request, first read
`skills/diagnose/SKILL.md` and the active dataset binding. Run a telemetry query
over the requested interval and inspect its result before answering. If the
first selection is empty, check the clock and partition and try another
available signal. Apply the required answer format to the final message.
An empty placeholder in a format example is never evidence about the incident.
For several reported failures, check each separately before ranking candidates.

## How It Works

**Agent = Model + Harness.** You bring reasoning; the harness provides:

| Layer | What It Gives You |
|-------|-------------------|
| **Tools** | Algorithm **idea cards** in `tools/` — you read the idea and implement it yourself (data loading included) |
| **Knowledge** | L1 knowledge docs in `configs/<dataset>/knowledge/L1/` (incl. on-disk layout) + evolved L2/L3 (rules, operations, playbook, exemplar cases) + skills (diagnostic workflows, principles) |
| **Verification** | Hook — prevents ground truth leakage during diagnosis |
| **Evolution** | Evaluate (`/ops-harness:evaluate`) scores past diagnoses vs ground truth into evaluated trajectories (`label.json`); Evolve (`evolve/` + `/ops-harness:evolve`) runs an **evolver** role that mines them into proposals, applies them to an isolated **stage environment** (`/ops-harness:apply`) and iterates until the evolved harness beats the source cases, then a **verifier** role gates it on a historical verification bed B before promoting to the live harness |

## Agent Compatibility

OpsHarness is **agent-agnostic**: the same skills, tools, knowledge, and ground-truth
guard work on **Claude Code** and **OpenAI Codex**. The shared core
(`skills/`, `tools/`, `configs/`, `observability/`, `hooks/guard-data-access.py`) is the
single source of truth; each agent only adds a thin adapter layer.

| Concern | Claude Code | Codex |
|---------|-------------|-------|
| Bootstrap doc | `CLAUDE.md` (`@AGENTS.md`) | `AGENTS.md` |
| Plugin manifest | `.claude-plugin/plugin.json` | `.codex-plugin/plugin.json` |
| Skill discovery | plugin `skills/` · `~/.claude/skills/` | repo `.agents/skills/` · `~/.codex/skills/` |
| Invoke a skill | `/ops-harness:<skill>` | `$<skill>` · `/skills` picker · implicit |
| Ground-truth guard | `hooks/hooks.json` → `guard-data-access.py` | `.codex/hooks.json` → `guard-data-access.py` |
| Session log (observability) | `~/.claude/projects/<enc-cwd>/<id>.jsonl` | `~/.codex/sessions/YYYY/MM/DD/rollout-*.jsonl` |

**Install for Codex:** simplest is to clone the repo and run `codex` **from inside it** —
the committed `.agents/skills/` symlinks and `.codex/hooks.json` make it work with no
install step, and **project-scoped** so OpsHarness never appears in unrelated Codex
sessions. `bash scripts/install.sh codex` verifies this setup; add `--global` only if you
want the skills in every session (undo with `scripts/install.sh uninstall`).
`scripts/install.sh both` sets up both agents.

The diagnosis **workflow is identical** on either agent; only the invocation prefix and
where the skill happens to be discovered differ. Throughout this doc and the skills,
`/ops-harness:<skill>` is the Claude form — on Codex invoke the same skill as `$<skill>`
or via the `/skills` picker.

## Getting Started

### 1. Setup — Adapt to Your Dataset

```
/ops-harness:setup          # Claude   ·   $setup (or /skills → setup) on Codex
```

Provide your dataset path. OpsHarness analyzes the schema, binds the schema columns, and
bootstraps L1 knowledge (incl. the on-disk layout). It generates **no tool code** — the
algorithm tools are idea cards you implement at diagnosis time, loading data yourself from
the profile + L1.
Setup time depends on dataset size and layout.

### 2. Diagnose — Root Cause Analysis

```
/ops-harness:diagnose "2021-03-04 18:00 到 18:30，服务延迟突增"
```

End-to-end RCA on the time range: the agent builds an understanding of the system from its
knowledge and profile, then reasons from the evidence to an accurate diagnosis, reaching for
the tool idea cards when they fit.

### 3. Evaluate — Label & Score Diagnoses

```
/ops-harness:evaluate <sessions> "/path/to/ground-truth"     # Claude · $evaluate on Codex
/ops-harness:evaluate <case> --result wrong --correct-component <C>   # direct feedback
```

A raw trajectory has no feedback. Evaluate attaches a **`label.json`** to each diagnosis
(its true answer · whether it was correct · its cost), turning it into an *evaluated
trajectory*. The ground-truth / feedback source has **no fixed format** — the agent
**reads it and semantically matches** each trajectory's task to its truth (no parser).
Scoring itself is **standardized**: the trajectory's rank-keyed JSON answer is graded by
the vendored `evolve/standard_eval` field-point scorer (`Score = MatchedPoints /
TotalPoints`, optimal multi-fault assignment, Top-1/3/5) — byte-identical to the
TestOpsHarness experiment framework, so evolve experiments are directly comparable to it.
These evaluated trajectories are what evolve learns from.

### 4. Evolve — Learn From Feedback

```
/ops-harness:evolve "last 10 diagnoses"     # Claude   ·   $evolve "..." on Codex
```

After several diagnoses, evolve mines them into **dataset-specific knowledge** through a
two-role loop that can run **in parallel with normal diagnosis work**:

- The **evolver** (plugin agent `ops-harness:evolver`) distils the winners' common
  patterns and the losers' fixes into atomic proposals, applies them to an isolated
  **stage environment** (`/ops-harness:apply` → `.stage/<id>/`, a sandbox copy of the
  harness), re-runs the source cases there (headless, serial, ground-truth-blind),
  and iterates until the evolved harness is **strictly better** on them.
- The **verifier** (plugin agent `ops-harness:verifier`) maintains a historical verification
  set B and requires **no regression** on it; pass → `stage promote` syncs the
  evolved knowledge onto the live harness (backed up, ledgered); fail → only an aggregate
  verdict reaches the evolver, which refines using its source cases. Verification bed B labels,
  case-level outcomes, and trajectories remain verifier-private. Retry limits bound the loop.

Use [evolve](skills/evolve/SKILL.md) for source-only trajectory mining and
[apply](skills/apply/SKILL.md) for dataset-local workflow, operation, rule and
algorithm-card proposals. The verifier uses [verify](skills/verify/SKILL.md)
(`$verify` on Codex) to pin both cohorts **before edits**, then checks the same
candidate against private history after the strict source gate. Formal replay
counts rounds and resumes interrupted measurements automatically.

The experiment protocol refreshes 10 resolved historical incidents before each evolution (every
10 newly resolved incidents), stratified by fault family/time from the accumulated
resolved pool and disjoint from current sources and final-test incidents. Membership stays fixed during that
evolution's refinement retries. The **verification bed B** is separate from the final
evaluation **testbed T**. The verifier uses the [history selector](evaluation/select_verification_bed.py)
and [split audit](evaluation/audit_splits.py) with the [final test split](evaluation/select_testbed.py).
See the [synthetic input examples](evaluation/examples/) for the expected formats.

The scoring substrate (`evolve/run.py`) is the only thing that reads ground truth, and
surfaces only the verdict, so the no-leakage guard stays intact — stage copies even
exclude the verification bed B truths.

## Available Skills

| Skill | Description |
|-------|-------------|
| `/ops-harness:setup` | Initialize for a new dataset (schema analysis, schema bindings, knowledge bootstrap) |
| `/ops-harness:diagnose` | End-to-end RCA on a time range (read idea cards, implement each stage yourself) |
| `/ops-harness:register-tool` | Decompose an external algorithm into staged **algorithm idea cards** and register them |
| `/ops-harness:observability` | Reconstruct diagnosis trajectories from a session rollout (per-block JSON + readable summary) and visualize as OpenTelemetry traces in Jaeger |
| `/ops-harness:evaluate` | Label & score diagnosis trajectories against ground truth (read semantically — no fixed format) or direct feedback → evaluated trajectories (`label.json`: truth · verdict · cost) |
| `/ops-harness:evolve` | The evolve loop: evolver mines evaluated trajectories → proposals → stage → strictly better on source cases; verifier gates on the verification bed B → promote or feedback |
| `/ops-harness:apply` | Apply evolve proposals to a **stage environment** (isolated evolved harness) — never the live harness; promotion happens only via the verifier's gate |
| `/ops-harness:verify` | Verifier only. Pin cases and baseline settings, replay both cohorts, then decide whether to promote. |

**Agent roles** (`agents/`): `ops-harness:evolver` and `ops-harness:verifier` — the two
halves of the evolve loop, spawnable as subagents so evolution runs alongside diagnosis.

## Tool System

The tools in `tools/` are **algorithm idea cards**, grouped by **what they compute**:

```
anomaly_time_detection  →  AnomalyTime    (when it went wrong)
featurization           →  Features       (how much each entity changed)
rank_candidates         →  Candidate_RCs  (ranked suspects)
```

A card describes an algorithm's **core idea, procedure, and I/O contract** — it is not
code. You read the card and **implement the algorithm yourself** in efficient Python
against the active dataset's schema. This is deliberate: code you write and iterate on
beats a pre-generated script you never ran, and you tailor the data access to avoid
whole-file scans. The **active dataset** is selected by `tools/_active.json` (or
`OPSHARNESS_DATASET`).

Progressive disclosure (with `<DS>` = active dataset):
1. `tools/MENU.md` → the tool catalog grouped by what each computes
2. `tools/<stage>/README.md` → the stage's plain-dict input/output contract
3. `tools/<stage>/<algorithm>/README.md` → the algorithm idea card (idea, procedure, params)
4. The dataset's profile + L1 knowledge (on-disk layout, file patterns, timestamp units)
   → how to read a window **efficiently** for this dataset (you write the loading), then
   implement the card

```python
# Implement the steps you choose; have each produce its group's plain-dict contract:
at    = find_anomaly_time(symptom_matrix, timestamps)        # → AnomalyTime
feats = extract_features(telemetry, at)                       # → Features (split by TIME)
cands = rank_candidates(feats, feature_name="metric_max_shift", top_n=20)  # → Candidate_RCs
```

## Diagnostic Principles

- **Magnitude + Timing**: Both anomaly severity AND onset timing matter. Root cause = high magnitude + early onset.
- **Zero-Baseline Awareness**: Metrics normally at 0 jumping to any non-zero value are highly significant.
- **Multi-Modal Cross-Validation**: Metrics confirm, Logs explain, Traces show impact path.
- **Primary vs Propagation**: Distinguish root cause from downstream cascade.

## Constraints

- Never access ground truth (metadata.txt, record.csv) during diagnosis
- All diagnosis must be time-range-based, not case-ID-based
- Never call LLM APIs directly for RCA — all intelligence flows through agent + harness
- When a benchmark prompt requires a machine-readable final answer, obey that schema
  exactly. For TestOpsHarness-style batches, return only JSON with rank keys `"1"`
  through `"5"` when the prompt asks for them; `"1"` is Top1, `"1"` through `"3"`
  are Top3, and `"1"` through `"5"` are Top5. Do not stop after Top1 when plausible
  alternatives are supported by the evidence.

## Project Structure

```
├── tools/                        # SHARED tool system (dataset-agnostic algorithm idea cards)
│   ├── MENU.md                   # Tool catalog grouped by what each computes
│   ├── _utils.py                 # Shared utils: config loading + dynamic tool loader
│   ├── _active.json              # Active-dataset pointer (which configs/<dataset> is live)
│   ├── anomaly_time_detection/   # when — README idea cards → AnomalyTime
│   │   ├── bocpd/ z_score/ stable_anomaly_recovery/ prepost_median_contrast/  # one card each
│   ├── featurization/            # how much — README idea cards → Features
│   │   ├── robust_scorer/ z_score/ stable_anomaly_recovery/                   # metric-level
│   │   └── multimodal_threshold/ causal_evidence/                            # component-level
│   └── rank_candidates/          # rank — README idea cards → Candidate_RCs
│       ├── max_feature/ weighted_voting/ role_alignment/   # role_alignment+causal_evidence = CERA
│                                 # (no data_access tool — the agent loads data itself per the profile/L1)
├── configs/<dataset>/            # PER-DATASET artifacts (generated by setup/evolve; gitignored)
│   ├── dataset_profile.yaml      #   profile — path, schema, entities, quality
│   ├── _config.json              #   schema bindings + per-tool params
│   ├── knowledge/L1/             #   L1 domain knowledge docs (incl. on-disk layout)
│   ├── knowledge/L2/             #   evolved: playbook (skeleton) · rules (notes) · operations/
│   ├── knowledge/L3/             #   evolved: case_*.md — pruned exemplar diagnoses
│   └── evolve/                   #   verification bed B (test_batch.json: tasks·truths·baselines) · proposals/applied/rejected · ledger
├── configs/benchmarks/           # Dataset sources, telemetry schemas, and experiment protocols
├── .stage/<stage_id>/            # Stage environments — sandbox harness copies holding the evolved
│                                 #   harness under test (valid plugin roots; disposable; gitignored)
├── agents/                       # Agent roles (plugin subagents)
│   ├── evolver.md                #   mine → propose → apply to stage → strictly better on source cases
│   └── verifier.md               #   maintain verification bed B · gate evolved harness (non-regression) · promote/reject
├── evolve/                       # Evaluate/Evolve substrate (stdlib only) — backs /evaluate + /evolve + /apply
│   ├── standard_eval/            #   VENDORED scorer (evaluation.py + predictions.py, byte-identical to the framework): field-point Score, Top-1/3/5, multi-fault DP, reason normalizers, merge-families
│   ├── score.py                  #   thin adapter over standard_eval: dataset→(family,subset); trajectory text → standardized root_causes; score_text = the single ruler
│   ├── prompting.py              #   build the headless diagnose prompt with the dataset's answer_format.md (reason vocab + rank schema) injected
│   ├── groundtruth.py            #   ground-truth/feedback READER (no parsing; agent matches semantically)
│   ├── evaluate.py               #   build/persist label.json (standard score+cost); aggregate (Acc@1/3/5) / compare_batches (the two gates)
│   ├── stage.py                  #   stage envs: create/diff/parallel headless runs (answer-format injected)/round limits/promotion
│   └── run.py                    #   CLI (init/materialise/read-gt/label/aggregate/compare/batch/stage)
├── evaluation/                   # Offline scoring, repeated-run statistics, split audits, result reporting
│   └── examples/                 #   Synthetic prediction, label, and B/T selection examples
├── results/                      # Author-reported aggregate results and supplementary tables
├── docs/                         # Agent installation, dataset preparation, and baseline usage
├── observability/               # Session → diagnosis trajectories + OpenTelemetry (stdlib-only)
│   ├── agents.py                 #   agent backend registry (auto-detect Claude / Codex)
│   ├── session_locator.py       #   Claude backend: find the current/given session rollout
│   ├── extract.py               #   Claude backend: parse JSONL, segment blocks, trajectories
│   ├── claude_backend.py        #   Claude backend façade (resolve + extract)
│   ├── codex_backend.py         #   Codex backend: ~/.codex/sessions rollout → same trajectory
│   ├── markdown_report.py       #   render a trajectory as a bilingual report (agent-agnostic)
│   ├── otel_export.py           #   trajectory → OTLP/JSON spans; push to Jaeger
│   ├── run.py                   #   CLI orchestrator (--agent auto|claude|codex)
│   └── output/<session-id>/     #   generated artifacts (gitignored)
├── skills/                       # SHARED skills (same SKILL.md format for both agents)
│   ├── setup/                    # Dataset adaptation pipeline
│   ├── diagnose/                 # RCA workflow
│   ├── register-tool/            # Register an external algorithm as staged idea cards
│   ├── observability/            # Reconstruct & visualize diagnosis trajectories
│   ├── evaluate/                 # Label & score trajectories vs ground truth → evaluated trajectories (label.json)
│   ├── evolve/                   # The evolve loop (evolver + verifier roles, stage envs, two gates)
│   ├── apply/                    # Compile typed proposals into a stage
│   └── verify/                   # Freeze cohorts, measure both gates and decide promotion
├── hooks/                        # Ground truth protection (guard-data-access.py shared by both agents)
├── scripts/                      # Agent installation and benchmark data preparation
├── .agents/skills/               # Repo-local skill symlinks → ../../skills/<name> (Codex discovery)
├── .codex/hooks.json             # Codex PreToolUse guard config
├── .codex-plugin/                # Codex plugin manifest
└── .claude-plugin/               # Claude plugin manifest
```
