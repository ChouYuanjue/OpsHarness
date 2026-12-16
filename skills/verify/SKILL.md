---
name: verify
description: Freeze independent resolved history for OpsHarness self-evolution, run paired diagnosis baselines, verify a staged candidate, and promote or reject under the two accuracy and cost gates. Restricted to the verifier role.
---

# Verify a proposed evolution

Read `agents/verifier.md`. Work from the original repository with the active
dataset selected. Only the verifier handles B, including its tasks. Have the
orchestrator isolate role contexts and filesystem access. A directory convention
alone does not enforce permissions. Use separate sessions if needed. Never forward
B labels, task strings, paths, diagnoses, event traces or per-case feedback.

## Before any edits

1. Lock the explicit evaluated source list. Prefer `--source <a.json> <b.json> ...`
   for labeled trajectories with stable incident IDs or explicit time bounds. The
   first occurrence of a repeated task is retained. Conflicting scoring truths
   require review. Alternatively pass `--source-manifest` with a private JSON file containing
   a `cases` array. Each row contains `case_id`, `incident_id`, the exact original
   truth-free `task` without wrapper or answer schema, and `trajectory` pointing to
   its JSON with a matching sidecar. Paths resolve from the repository root.
   Preserve different questions for one incident. Collapse exact task repeats.
   Additional attempts may inform contrasts but cannot be counted as new incidents.
2. Select B from incidents resolved by the cutoff, stratified by fault family and
   resolution time. Exclude all questions about source incidents and final testbed T
   incidents, plus any held-out families. Record the seed and keep membership fixed
   through retries. For benchmark catalogs, use the [selector](../../evaluation/select_verification_bed.py)
   and [split audit](../../evaluation/audit_splits.py). Resolve the selected IDs
   against private truth records only in the verifier's workspace.
   Store `configs/<DS>/evolve/test_batch.json` with `dataset`, `required_incidents`
   (normally 10) and `cases`. Each B row needs an opaque `case_id`, `incident_id`,
   a truth-free `task` and private `truth_root_causes` or `truth`. Include time
   tolerance when nondefault. Never lower the intended cohort size to fit resources.
3. Create a pristine stage. Pin the agent, backbone and effort. Set `OPSHARNESS_MODEL` to the
   chosen model ID in your shell. Use the same configuration for every wave.

```bash
python evolve/run.py stage create
python evolve/run.py stage plan --stage <id> --source-manifest <source.json> \
  --agent-cli codex --model "${OPSHARNESS_MODEL:?set OPSHARNESS_MODEL}" --effort medium
python evolve/run.py stage replay --stage <id> --phase baseline
```

Each replay runs serially in the foreground. Use a long-running command session,
wait for completion and inspect the exit code. After interruption repeat the exact
command. Valid completed cases resume from disk. When a Codex turn fails during
workspace routing and the event stream confirms there was no model or tool
output, the runner preserves the failed events under that wave's `incomplete/`
and uses the existing bounded retry budget. Keep verifier archives private.
A terminal error object in place of a
diagnosis is archived under the affected wave's `incomplete/`. Check the failure
before resuming. Never use this path to reroll a wrong diagnosis or select the
cheapest successful attempt. Never edit a measurement to make
a gate pass. A changed plan, model, live baseline or control instruction requires
a fresh stage. The baseline command measures both cohorts before edits. Hand the
stage id, baseline source aggregate and **only source** evaluated trajectories to
the evolver. Keep all of B and the plan private.

## After the source gate passes

Inspect `stage diff`, the applied proposals, their source evidence and the actual
candidate text. Reject memorized answers, output suppression and label shortcuts.
Check that a new computation is reachable, bounded, tested against counterexamples
and safe when telemetry is missing. Then run

```bash
python evolve/run.py stage audit --stage <id>
python evolve/run.py stage replay --stage <id> --phase verify
```

Replay recomputes the strict source gate before spending on B. A B pass requires
nondecreasing Top-1 and an increase of at most `max(5% of mean baseline tokens, 1)`
in mean tokens. Only return the allowlisted verdict in `verifier_gate_r<N>.json`
to the orchestrator. On failure keep B fixed and withhold case-level explanations.
The evolver can run `stage refine` after the verdict. It links the public
aggregate to the source round for this candidate, even when an earlier source
attempt skipped B. Keep the rejected candidate in place while it prepares that
packet. An interrupted verification must resume before a new decision.

## Decision and audit

Only after a pass and a successful semantic audit run
`python evolve/run.py stage promote --stage <id>`. Promotion re-scores both
paired cohorts from their measurements. It refuses absent, changed or failed
evidence even if a summary claims success. The old knowledge is backed up.

Record the decision in the dataset ledger, archive proposal versions and note
the changed knowledge fingerprint. The next step selects a fresh B and takes
fresh baselines. If retries are exhausted, archive the rejection and keep live
knowledge unchanged. Destroy the finished stage with `stage destroy --stage <id>`
after review. Private measurements persist outside the stage in
`configs/<DS>/evolve/verification/<id>/`. Keep them local. Deny the evolver access to this folder and to `test_batch.json`.
Use the separate `configs/<DS>/evolve/source_reviews/<id>/` tree for the evolver.
Its plan contains only the sources and pinned pipeline. The subfolders
`baseline/source/evaluated/` and `evolver-<N>/source/evaluated/` hold source
trajectories and sidecars. The verifier cross-checks this projection against its
original private plan before admitting any update.
