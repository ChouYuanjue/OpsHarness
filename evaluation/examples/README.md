# Synthetic evaluation examples

The fixtures exercise the selection, audit, scoring, and statistics interfaces.
They use fictional incidents and are separate from the measured revision inputs
in [`results/revision/`](../../results/revision/).

| Files | Workflow |
|---|---|
| `selection_catalog.json`, `selection_history.json`, `selection_sources_*.json` | Shared query metadata and evolution sources |
| `testbed_queries.json` | Testbed T queries |
| `verification_bed_manifest_*.json` | Verification bed B membership across two evolution steps |
| `selection_novelty_test.json` | Seen/new failure family and template audit |
| `evaluation_truths.synthetic.jsonl`, `evaluation_predictions.synthetic.jsonl` | Five queries, four incidents, two systems, two methods, and three runs for scoring and paired statistics |

[`select_testbed.py`](../select_testbed.py) divides the shared synthetic catalog
into 24 historical queries and six testbed T queries using occurrence time.
[`select_verification_bed.py`](../select_verification_bed.py) separately selects
verification bed B from resolved history, with current sources and T excluded.
Use [audit_splits.py](../audit_splits.py) to check the resulting manifests.
[evaluate_predictions.py](../evaluate_predictions.py) scores the example
predictions and [analyze_runs.py](../analyze_runs.py) compares paired runs.
Each command accepts `--help`.
