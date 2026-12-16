# Equal-history baseline execution

`python3 -m baselines.run` runs Raw-history, Persistent-memory or ExpeL-RCA for one
system, backbone and repetition. The execution interface specifies shared-history
inputs, method settings and recorded outputs. Revised measured arrays and statistics
are in [`results/revision/`](../results/revision/README.md).

| Method | Processing of the shared history |
|---|---|
| Raw-history | Full raw-case archive and search index; the agent chooses what to read |
| Persistent-memory | Update/merge/delete persistent summaries, then retrieve summaries |
| ExpeL-RCA | Contrast success/failure trajectories within one incident, extract successful-experience insights, maintain counted rules and retrieve successful cases |

The ExpeL adaptation and upstream commit are documented in the
[source header](../baselines/expel.py) and [third-party notices](../THIRD_PARTY_NOTICES.md).
Contrast pairs can span different queries of the same incident; preserve both tasks
and confirmed causes. Different incidents are never paired, and failure-only
incidents do not create a synthetic success. No extra private reflection runs are
collected by this runner.

## Inputs

History is JSON/JSONL with one resolved query per row. This is a **format example**:

```json
{
  "dataset": "rcaeval", "system": "ob",
  "incident_id": "history-001", "query_id": "component-reason",
  "task": "Investigate latency from 10:00 to 10:30.",
  "resolved_at": "2021-01-01T11:00:00Z", "fault_family": "CPU",
  "ground_truth": [{"root cause component": "cartservice", "root cause reason": "cpu"}],
  "trajectories": [
    {"trajectory_id": "trial-001", "success": false, "text": "Complete failed trajectory"},
    {"trajectory_id": "trial-002", "success": true, "text": "Complete successful trajectory"}
  ]
}
```

Supply complete confirmed incident causes and full trajectories. All queries of an
incident must agree on truth/family; IDs use the evaluator's dataset/system/incident/query
namespace. Preserve failed trials. `success` is feedback, not a replacement for the
scorer's A@1. Native evaluated trajectories can be exported with:

```sh
python3 -m baselines.history export \
  --manifest /campaign/native_history_manifest.json --output /campaign/history.jsonl
```

Each manifest row has the identity/task/time fields above and
`trajectories: [{"trajectory_path": "trajectory.json", "label_path": "label.json"}]`.
Paths are relative to the manifest. The exporter preserves full events and hashes;
query-scoped labels require explicit complete truth or `ground_truth_is_complete: true`.

Test tasks contain the four IDs and `task`, optionally `subset`/`history_cutoff`.
They contain **no labels or fault-family annotations**. Every incident in the entire
test task file is excluded from history, including its other queries. History must
resolve strictly before its cutoff. Fix that cutoff for frozen final testing; no
test result is added to memory. Keep the [selection metadata](../evaluation/examples/)
separate from the baseline task file. Only the evaluator needs the private catalog.

## Configuration and command

Save a configuration outside the repository; paths resolve relative to that file:

```json
{
  "schema_version": 1, "method": "ExpeL-RCA", "agent": "codex",
  "model": "REPLACE_WITH_PINNED_MODEL_ID", "effort": "high", "timeout": 2400,
  "run_id": "1", "seed": 2026,
  "history": "history.jsonl", "tasks": "test_tasks.json",
  "history_cutoff": "2021-01-02T00:00:00Z",
  "profile_dir": "/prepared/configs/rcaeval-ob",
  "telemetry_root": "/prepared/telemetry/rcaeval-ob",
  "output_dir": "runs/expel-ob-r1", "excluded_families": [],
  "parameters": {
    "retrieval_strategy": "semantic",
    "embedding_model": "sentence-transformers/all-mpnet-base-v2",
    "max_rules": 10, "success_batch_size": 8,
    "retrieval_k": 3, "retrieval_token_budget": 6000
  }
}
```

```sh
python3 -m pip install 'sentence-transformers>=2.2,<6'
python3 -m baselines.run --config /campaign/expel-ob-r1.json
# Resume only unchanged inputs/configuration/implementation:
python3 -m baselines.run --config /campaign/expel-ob-r1.json --resume
```

Use `agent: "claude"` for Claude. Change method and output directory for each
comparison; repeat with fresh directories for all five independent runs. Provider
routing and decoding budgets belong in the run configuration; inspect
[`backend.py`](../baselines/backend.py) for the allowed `extra_args`. A requested
model name alone does not verify the provider's resolved version. `seed` controls
extraction ordering, not agent decoding randomness.

Semantic retrieval uses the named encoder and may download it on first use. Freeze
its revision for a campaign. BM25 is an explicit alternative for tests/ablations,
never a silent fallback. Retrieval budgets conservatively use UTF-8 byte length;
whole examples must fit. A nonempty pool with no fitting entry stops visibly.
Persistent-memory defaults are 128 entries, 32000 memory budget, top-10 retrieval
and 6000 retrieved-content budget. ExpeL's ten-rule target is soft; all retained
insights are included. Record the selected implementation settings and align history, model,
scorer and inference budgets across Full and the controls.

Each agent workspace receives clean profile/L1 metadata and generic tool cards,
plus its own allowed context. It does not import evolved L2/L3 or other runs.
Use telemetry-only mounts and separate evaluator storage for actual access isolation.

## Outputs and evaluation

The run directory contains `manifest.json` (config and hashes), `state.json`, exact
prompts/CLI logs in `calls/`, per-diagnosis history/context manifests, and
`predictions.jsonl`. Diagnosis errors/timeouts are explicit failure rows. Nonempty
output directories require `--resume`; changed inputs or implementation cannot resume.
Learning failures stop the run. Raw usage and failed/retried calls remain available
for cost accounting; unknown costs are not zero.

```sh
python3 evaluation/evaluate_predictions.py \
  --truths /evaluator/test_truths.jsonl \
  --predictions /campaign/runs/expel-ob-r1/predictions.jsonl \
  --methods ExpeL-RCA --runs 1 --out-dir /evaluator/expel-ob-r1
```

Complete every planned system, method and run before aggregation. Use
[analyze_runs.py](../evaluation/analyze_runs.py) for paired comparisons.
