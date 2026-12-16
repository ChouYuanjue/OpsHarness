# Dataset access and local preparation

Obtain raw telemetry from the dataset authors and keep downloads and ground truth
outside the repository. Generated configurations describe your local data copy. The
machine-readable source registry is [`configs/benchmarks/datasets.json`](../configs/benchmarks/datasets.json).
The OpenRCA download link and RCAEval RE2 archive checksums were checked against
the author-maintained sources on 2026-11-18.

## Official sources

| Dataset | Author-maintained source | Download |
| --- | --- | --- |
| OpenRCA | [Microsoft OpenRCA](https://github.com/microsoft/OpenRCA) | [Google Drive folder linked by its README](https://drive.google.com/drive/folders/1wGiEnu4OkWrjPxfx5ZTROnU37-5UDoPM) |
| RCAEval | [RCAEval repository](https://github.com/phamquiluan/RCAEval) | [Versioned Zenodo record 14590730](https://zenodo.org/records/14590730) |

For RCAEval RE2, download only the system(s) needed:
[RE2-OB.zip](https://zenodo.org/records/14590730/files/RE2-OB.zip?download=1),
[RE2-SS.zip](https://zenodo.org/records/14590730/files/RE2-SS.zip?download=1), or
[RE2-TT.zip](https://zenodo.org/records/14590730/files/RE2-TT.zip?download=1).
The registry records the publisher's MD5 checksums for archive integrity checks.
Compare those with `md5sum RE2-OB.zip` (Linux) or `md5 RE2-OB.zip` (macOS) before
extracting. Uncompressed files require substantially more space than the archive.

The newer author-maintained [Hugging Face mirror](https://huggingface.co/datasets/phamquiluan/RCAEval)
uses Parquet, which requires a separate adapter. Its case index contains root-cause
labels and must remain with the evaluator. See the
[official data-format documentation](https://github.com/phamquiluan/RCAEval#available-datasets).
Follow the upstream terms and citation instructions when using or redistributing data.

## What the helper prepares

Run commands from the repository root with Python 3.11 or newer. No third-party
packages are needed by `prepare_data.py`. It never downloads data or reads
`query.csv`, `record.csv`, `metadata.txt`, `inject_time.txt`, or label tables.

| `--dataset` | `--data-root` in normalized mode | Bundled preparation schema |
| --- | --- | --- |
| `openrca-bank` | `Bank/telemetry` | [`openrca-bank.json`](../configs/benchmarks/schemas/openrca-bank.json) |
| `openrca-telecom` | `Telecom/telemetry` | [`openrca-telecom.json`](../configs/benchmarks/schemas/openrca-telecom.json) |
| `openrca-market` | `Market`, containing `cloudbed-*/telemetry` | [`openrca-market.json`](../configs/benchmarks/schemas/openrca-market.json) |
| `rcaeval-ob` | `ob`, containing `RCAEval-Incident-*/metrics.json` | [`rcaeval-ob.json`](../configs/benchmarks/schemas/rcaeval-ob.json) |
| `rcaeval-ss` | `ss`, containing `RCAEval-Incident-*/metrics.json` | [`rcaeval-ss.json`](../configs/benchmarks/schemas/rcaeval-ss.json) |
| `rcaeval-tt` | `tt`, containing `RCAEval-Incident-*/metrics.json` | [`rcaeval-tt.json`](../configs/benchmarks/schemas/rcaeval-tt.json) |

For example, substitute your own local path. The configuration name and directory
must match so that OpsHarness can resolve the dataset:

```sh
python3 scripts/prepare_data.py \
  --dataset openrca-bank --data-root /path/to/OpenRCA/Bank/telemetry \
  --name openrca-bank-prepared --output configs/openrca-bank-prepared --dry-run

python3 scripts/prepare_data.py \
  --dataset openrca-bank --data-root /path/to/OpenRCA/Bank/telemetry \
  --name openrca-bank-prepared --output configs/openrca-bank-prepared --sha256
```

Output contains `dataset_profile.yaml` (JSON syntax, valid YAML),
`_config.json`, `knowledge/L1/prepared_layout.md`, and `data_manifest.json`.
The manifest has relative telemetry paths, observed sizes, validation results,
preparation-script and schema-template SHA-256, missing-source warnings, and optional file SHA-256.
RCAEval JSON entries also include actual telemetry time ranges for window-based
partition selection. The manifest can travel with the matching data; it embeds
no machine-specific data root. Schema bindings also contain no local paths. The
profile records your absolute telemetry root in `dataset.path`; regenerate
it on another machine and keep local configurations out of published run archives.

The [example profiles](../examples/README.md) illustrate schema and domain
knowledge. The helper adds the corresponding L1 guidance to the prepared layout
and records the benchmark family and subset even if you use a custom name.
The observed bindings and time ranges in your manifest take precedence over
examples. Keep each campaign in a fresh configuration. For a controlled
comparison, audit the initial knowledge and record its hash for every method.

## Connect prepared data to OpsHarness

The generated directory follows the native `configs/<dataset_name>/` layout.
Select it in the shell used to launch your coding agent:

```sh
export OPSHARNESS_DATASET=openrca-bank-prepared

# Launch either supported agent from the repository root.
codex
# or: claude --plugin-dir .
```

Follow the [installation instructions](../README.md#installation) for agent setup.
The preparation helper leaves `tools/_active.json` unchanged;
`OPSHARNESS_DATASET` selects the configuration for subsequent diagnoses. The default
name is `<dataset>-prepared`. If you use `--name`, write to the matching
`configs/<name>/` directory. An output stored elsewhere must be placed at that
location before the harness can load it.

The profile follows [`configs/template.yaml`](../configs/template.yaml), including
`dataset.path`, `dataset.organization`, and `sources`. Each modality includes its
observed `layout_variants`; when one variant is present, its bindings are also
exposed directly under `sources.metrics`, `sources.logs`, or `sources.traces`.
The `_config.json` file contains the common metric `schema`, per-modality
`source_schemas`, and `tool_parameters`. JSON series bindings describe indexes and
key expressions, while CSV bindings describe actual column names.

OpsHarness uses algorithm idea cards: the diagnosis agent implements data loading
and algorithms against these bindings. The helper supplies the local layout in
`knowledge/L1/prepared_layout.md`. To enrich the dataset profile and L1 domain
knowledge, invoke the [setup workflow](../skills/setup/SKILL.md) and provide
`configs/openrca-bank-prepared/dataset_profile.yaml` as the existing profile.
Evolved L2/L3 knowledge is managed by the harness's evolution workflow.

Existing generated config files require `--force` to replace. Other files are left
alone. CSV validation reads each matching header; it does not scan all log/trace
rows or infer timestamp units. JSON validation checks every metric sample, with a
128 MiB per-file limit. The resulting inventory reports modality coverage for
comparison with the experiment's dataset and case manifest.

## RCAEval: converting the public ZIP to the normalized layout

The bundled RCAEval schemas describe the normalized telemetry layout. In the
[Zenodo RE2-OB archive preview](https://zenodo.org/records/14590730/preview/RE2-OB.zip?include_deleted=0),
the legacy layout is `RE2-OB/<service_fault>/<numeric repetition>/`, including
`simple_metrics.csv`, `logs.csv`, and `traces.csv`. These original names themselves
reveal labels. The [upstream runner](https://github.com/phamquiluan/RCAEval/blob/main/main.py)
uses the wide `simple_metrics.csv` series.

For this layout, the helper can create a separate telemetry-only tree:

```sh
python3 scripts/prepare_data.py \
  --dataset rcaeval-ob --layout re2-legacy \
  --data-root /path/to/extracted/RE2-OB \
  --stage-root /path/to/diagnosis-data/ob \
  --private-map /path/to/evaluator-only/ob-case-map.json \
  --name rcaeval-ob-prepared --output configs/rcaeval-ob-prepared --seed 0 --dry-run
```

Remove `--dry-run` to materialize. Each numeric repetition is assigned a shuffled
`RCAEval-Incident-NNN` directory. The private map preserves original relative case
directories and the shuffle seed for evaluator alignment; never expose it to the
diagnosis agent. Only these telemetry files are staged:

- `simple_metrics.csv` becomes `metrics.json`: `time` and each `component_metric`
  column become `[timestamp, value]` pairs. No interpolation, resampling, metric
  removal, or timestamp shift is performed. Blank/NaN/null/NA values become JSON
  `null`; infinities and unknown layouts fail validation.
- Existing `logs.csv` and `traces.csv` are copied only if their headers match the
  repository's schema bindings. Missing files are reported by the final inventory.
- Label files, query indexes, archive files, and precomputed anomaly series are
  never copied. Locally derived Bank `network_anomalies.csv` and datetime-enriched
  logs are also excluded from normalized preparation.

The stage root and private map must be new, even with `--force`. Default copying
requires extra disk space. `--stage-mode hardlink` avoids duplicate log/trace bytes
on the same filesystem; keep both source and staged files read-only afterwards,
because edits would affect both. Symlinks are rejected. The helper's deterministic
renaming is storage hygiene, **not a security boundary**: run diagnosis in an
environment that cannot access the original download or evaluator files.

This adapter performs the telemetry conversion described above; experimental
case order and splits are supplied separately through run manifests. It rejects
unsupported headers. For other releases or schema variants, use the repository's
setup workflow against a telemetry-only copy and record the new bindings and
transformation provenance.

## Evaluation and leakage boundary

Keep upstream labels and query tables in evaluator-only storage. A separate
evaluation process supplies time-window task text and scores the saved prediction
after diagnosis completes. Never derive a diagnosis from case IDs, fault-bearing
source names, injection timestamps, or labels. The helper intentionally does not
generate incident questions or reconstruct ground truth. Existing hooks are
defence in depth; filesystem/process isolation enforces access separation.

For reproducibility, retain archive checksums, the relative manifest, script and
schema-template revisions, conversion options, and the private alignment map,
together with the experiment's task/split manifests and run outputs.
