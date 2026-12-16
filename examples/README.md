# Dataset examples

`profiles/` shows how to describe telemetry and capture reusable L1 knowledge.
These examples use placeholder roots, illustrative rows and public benchmark
names. Their sizes, available signals and timestamps describe specific layouts.
Use your local manifest to select the files for an incident.

| Benchmark | L1 examples | Local preparation |
| --- | --- | --- |
| OpenRCA | [Telecom](profiles/openrca-telecom-telemetry/knowledge/L1/telemetry_layout.md) · [Bank](profiles/openrca-bank-telemetry/knowledge/L1/telemetry_layout.md) · [Market](profiles/openrca-market/knowledge/L1/telemetry_layout.md) | `openrca-telecom`, `openrca-bank`, `openrca-market` |
| RCAEval | [Online Boutique](profiles/rcaeval-ob/knowledge/L1/rcaeval_ob.md) · [Sock Shop](profiles/ss/knowledge/L1/telemetry_layout.md) · [Train Ticket](profiles/rcaeval-tt/knowledge/L1/telemetry_layout.md) | `rcaeval-ob`, `rcaeval-ss`, `rcaeval-tt` |
| Additional schema examples | [AIOPS2025](profiles/AIOPS2025/) · [RCABench](profiles/rcabench-anonymized/) | Use the [setup skill](../skills/setup/SKILL.md) with your own telemetry. |

Run [prepare_data.py](../scripts/prepare_data.py) as described in the
[dataset guide](../docs/datasets.md). For the six supported systems it
validates the local telemetry, records the benchmark identity for scoring
and attaches the corresponding L1 text to `knowledge/L1/prepared_layout.md`.
`data_manifest.json` records the path and hash of each reference note.
Only local configurations under `configs/<name>/` can be selected as an active
dataset. Keep credentials, query catalogs and answers outside the agent workspace.

The [Telecom operation examples](telecom/operations/) illustrate reusable
checks for resource isolation, connection failures and call paths. They are
for reading and are never loaded as pre-verified updates. Use the
[evolution process](../evolve/README.md) to measure any changes.

For synthetic scoring and split examples, see [evaluation/examples](../evaluation/examples/).
