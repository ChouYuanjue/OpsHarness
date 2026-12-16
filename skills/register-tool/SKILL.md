---
name: register-tool
description: Decompose an external algorithm/tool and register it as staged, atomic OpsHarness tool templates
when_to_use: "Adding or integrating a new anomaly-detection / RCA algorithm (from a paper, repo, or code snippet) into the tool system"
---

# /register-tool — Register an External Algorithm as Staged Tool Templates

## Core Principle

OpsHarness tools are **atomic and organized by diagnosis stage**, and each tool is an
**algorithm idea card** — a natural-language `README.md` (core idea, procedure, I/O
contract) that the diagnosis agent reads and then implements itself. An external RCA
tool usually bundles several steps into one end-to-end script. Registering it means:
*understand the algorithm → find its natural seams → decompose it into one
dataset-agnostic idea card per (stage, algorithm).* You distil the algorithm into a card
faithful enough to reimplement; you do **not** ship runnable code. This skill is the
procedure, not a script.

**Scope — registration vs setup.** Registration produces only the **dataset-agnostic
idea cards** (`tools/<stage>/<algorithm>/README.md`). It does **not** produce
`template.py`, runnable code, or any `configs/<dataset>/` artifact. Setup binds schema per
dataset; per-dataset implementation and tuning are out of registration's scope. Keep
registration purely about the generic algorithm idea.

## Prerequisites — read first

1. `tools/MENU.md` — the current stage taxonomy and the algorithms already present.
2. The three **category READMEs** (`tools/<stage>/README.md`) — the **authoritative
   plain-dict I/O contract** for each stage. Your templates must conform to these.
3. [Contribution guidelines](../../CONTRIBUTING.md). Write cards in English,
   describe the procedure and keep it independent of any one dataset.
4. One existing algorithm card as a worked example — e.g. the BOCPD+RobustScorer
   pipeline, decomposed across `tools/anomaly_time_detection/bocpd/`,
   `tools/featurization/robust_scorer/`, and `tools/rank_candidates/max_feature/`. Study
   their `README.md` idea cards — a card of that depth (core idea + procedure with the
   essential math + I/O + params + interpretation) is exactly what you produce.

## The Stage Taxonomy (what you map onto)

| Stage | Directory | Output contract (plain dict) |
|-------|-----------|------------------------------|
| Anomaly time detection | `anomaly_time_detection/` | `AnomalyTime`: `{time_ranges:[{start_time,end_time,start_index,end_index}], primary_range, method, evidence}` |
| Featurization | `featurization/` | `Features`: `{features:{feature_name:{entity_id:value}}, method, evidence}` |
| Candidate ranking | `rank_candidates/` | `Candidate_RCs`: `[{component, metric, entity_id, score, rank, confidence, evidence}]` |

There is no `data_access` stage — the agent loads data itself. `entity_id` is
`"component:metric"` (metric-level tools) or just `"component"` (component-level
tools). Treat the category READMEs as the source of truth for these shapes.

---

## Process

### Phase 1 — Understand the algorithm

- Read the source / paper; run it if you can; trace its data flow end to end.
- Find the **natural seams** by asking, of each internal step: does it decide
  **WHEN** something is anomalous (→ time), **HOW MUCH** each entity changed
  (→ featurization), or **HOW** to rank entities (→ ranking)?
- Many tools already have these seams (separate functions/classes). Decompose along
  them; don't rewrite the math.

### Phase 2 — Map to stages

- Decide which stage(s) the algorithm contributes. **Not every tool has all three.**
  (Example: a multi-modal voting tool that takes the incident window as a given input
  has no time-detection stage — only featurization + ranking.)
- Decide whether each piece is a **new algorithm** in a stage, or a **variant that an
  existing generic tool already covers** (a plain "sort by one feature" ranker should
  reuse `rank_candidates/max_feature`, not spawn a near-duplicate).
- Name each algorithm folder by its **method**, not by the source tool.

### Phase 3 — Write the idea card

For each (stage, algorithm), create `tools/<stage>/<algorithm>/README.md` — an idea card
the diagnosis agent reads and reimplements. Use these sections:

```
# <algorithm> — <one-line essence>

<1–2 sentence intro: what it does + its approach>

## Core idea          — the key insight / why it works
## Procedure          — numbered steps; fold in the ESSENTIAL math as light pseudocode or
                        formulas so an agent can faithfully reimplement, without
                        transcribing every defensive branch
## Input / Output     — what it consumes + the stage's plain-dict contract it returns
                        (reference the category README as the authoritative shape; note
                        entity level "component" vs "component:metric")
## When to use / not  — selection guidance vs sibling algorithms in the stage
## Key parameters     — table of important tunables with sensible DEFAULT values, framed
                        as adjustable guidance, not a rigid contract
## Interpretation     — how to read the result; degraded/fallback modes; pitfalls
```

Card-writing rules:

- **Faithful but not over-specified** — capture the real algorithm (its math, the seam's
  exact contract) so a reimplementation matches; leave incidental engineering free.
- **Dataset-agnostic** — describe the algorithm, never a specific dataset's component or
  metric names. Column-name *candidates* may appear as neutral schema-level defaults.
- **No code to import** — do not ship `template.py`, `TEMPLATE_CLASS`, `DEFAULT_PARAMETERS`,
  or any `from tools...import`. The reader implements the card themselves.
- **Self-contained algorithm** — the procedure should stand alone for its stage (it
  depends only on the stage's input contract + standard numeric libs, not on another
  stage's logic).

Then add the algorithm to its stage's category README (`tools/<stage>/README.md`)
"available algorithms" table so the stage's catalog stays complete.

> Do **not** create any `configs/<dataset>/` artifact here — per-dataset implementation is
> out of registration's scope (setup binds schema).

### Phase 4 — Honor the cross-cutting invariants

- **Plain-dict contracts only** between stages — no custom shared types. State the exact
  shape in the card's Input/Output section.
- **Self-contained algorithm** — the procedure stands alone for its stage; it consumes
  only that stage's input contract, never another stage's logic.
- **TIME over INDEX for cross-stage handoff.** Stages load data independently and may
  downsample, so a stage-2 `start_index` is meaningless in a stage-3 frame. The card
  should tell the implementer to resolve the split/ranges by `start_time` against the
  featurization frame's **own** timestamps, falling back to a `baseline_ratio` split.
- **Generic cards** — dataset-specific knowledge lives in the dataset's profile / L1 /
  `configs/<dataset>/_config.json`, never baked into the card.

### Phase 5 — Register in the catalog

- Place the `README.md` idea card under `tools/<stage>/<algorithm>/` (no `template.py`).
- Update `tools/MENU.md`: add the algorithm to its stage table and to "typical chains"
  if it composes into a useful pipeline. This is how setup and diagnose discover it.
- (The category README table was updated in Phase 3.)

Per-dataset tuning (`configs/<dataset>/_config.json`) is out of registration's scope — the
card only states sensible **default** parameter values as guidance.

### Phase 6 — Verify the card is implementable

The card is docs, so "verify" means confirm it is faithful and complete enough to
reimplement:

- **Throwaway reference check** (not committed): from the card alone, write a quick
  implementation, feed it a small hand-built array/frame with a planted anomaly, and
  confirm the output **shape** matches the stage contract and it **finds the planted
  signal**. Chain stages by hand (pass one's plain-dict output to the next) to confirm
  the contracts compose. If you had to invent logic the card didn't state, the card is
  underspecified — fold it back in and recheck. Discard the throwaway — registration ships
  only the idea card.

### Phase 7 — Conversion doc (for review)

Write a local review in `docs/tool_refactor_<source>.md` in the user's language.
Explain the algorithm, the stage mapping, differences from the original,
the resulting cards and how to combine them. Keep the review out of commits.

---

## Anti-patterns

- Coupling stages — a card whose procedure depends on another stage's internals, or a
  shared contract module. → keep plain-dict + self-contained.
- Shipping runnable code — `template.py`, `TEMPLATE_CLASS`, importable helpers. → the
  card is natural language; the agent implements it.
- Hardcoding dataset specifics (component/metric names, magic column filters) in a
  card. → describe generically with neutral defaults.
- Index-based cross-stage handoff. → resolve by time.
- Forcing all three stages when the algorithm only has one or two.
- Spawning a near-duplicate ranker/featurizer when a generic one already fits.

## File layout each algorithm produces

```
tools/<stage>/<algorithm>/
└── README.md              # the algorithm idea card (only file)
```

## Reference

- Worked example: BOCPD+RobustScorer cards across `anomaly_time_detection/bocpd/`,
  `featurization/robust_scorer/`, `rank_candidates/max_feature/`.
- Contract authority: the three `tools/<stage>/README.md` category READMEs.
- [Contribution guidelines](../../CONTRIBUTING.md).
