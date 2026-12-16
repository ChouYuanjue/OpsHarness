# Featurization

Given an `AnomalyTime` (from an anomaly-time detector) and telemetry, split it into a
**normal** window and an **abnormal** window (by time) and compute features that
**surface the anomalous entities** — quantifying *how much* each entity changed. The
core job is anomaly-finding via feature computation; the **entity granularity is yours
to choose**: a **component** (which service/host/container is anomalous) or a
**component:metric** (which specific metric is anomalous). Both are first-class outputs.

Each algorithm lives in its own subfolder (`featurization/<algorithm>/`) as an
**algorithm idea card** (`README.md`) you read and then implement yourself in Python
against the dataset's schema — there is no importable template. Whatever you implement
should stay self-contained and **return the `Features` plain dict
below** so the ranker can consume it.

## Input

- `anomaly_time`: the `AnomalyTime` dict from an anomaly-time detector — it supplies the **time
  split** within the authorized query `[start, end)`. Use an unaffected
  pre-event interval or a confirmed recovery interval inside those limits.
  Exclude other bursts. If neither is available, use comparable peers or
  report a missing baseline. Pre-processing inside the tool derives
  `NormalData` and `AbnormalData` from it **by time**.
- the telemetry for the window — metrics, and/or traces/logs. **The scope is your
  choice, not fixed to "everything"**: featurize the whole system for a coarse first
  pass, or pass a deliberately narrowed slice — only the components that survived an
  earlier ranking, only the symptom-relevant metrics, or only the modalities you trust
  here. Build the input matrix/frames from exactly the entities your investigation needs
  (this is the top-down funnel in action — coarse over all, fine over the few).

## Output — `Features` (plain dict)

```python
{
    "features": {
        "<feature_name>": {            # e.g. "metric_max_shift"
            "<component:metric>": <float>,   # e.g. "os_001:cpu_usage": 50.0
            ...
        },
        ...
    },
    "method": "<algorithm name>",
    "evidence": { ... }                # baseline/anomaly point counts, raw detector hits, ...
}
```

- `features` maps `feature_name -> {entity_id: value}`.
- `entity_id` encodes the granularity **you chose**: `"component:metric"` to pinpoint an
  anomalous metric, or just `"component"` to flag an anomalous component. Both are valid
  outputs — pick what the goal needs. The two aren't locked: you can roll
  metric-level features up to a component (max/mean over its metrics), or run a
  component-level featurizer over a metric subset. The downstream ranker splits on `":"`,
  so `metric` is `None`/empty for component-level entities.
- A tool may emit several feature families (e.g. severity, peak, duration). The
  ranker decides which one(s) drive the score.

### Cross-metric comparability

Feature values are only meaningful **across metrics** if they are dimensionless.
Some families are scale-free by construction (z-scores, robust z-scores, change
ratios); others carry the metric's own units (raw peak value, absolute jump, byte
counts). When you compare or rank entities spanning different metrics, do **not**
compare raw-unit values directly — a bytes metric will always dwarf a percent
metric. Either rank on a dimensionless family, or let the ranker normalise per metric
(`max_feature` does this by default via `cross_metric_normalize`). Watch for
degenerate baselines (≈0 variance): a flat baseline can make a "z-score" collapse
back onto raw units — `robust_scorer` guards against this, but check any featurizer
you trust for cross-metric ranking.

## How downstream uses it

`rank_candidates` consumes `Features`, fuses/sorts the feature values,
and emits ranked root-cause candidates.

## Available algorithms

| Algorithm | Entity level | Features produced |
|-----------|--------------|-------------------|
| `robust_scorer` | `component:metric` | `metric_max_shift` — robust (median/IQR) deviation of the abnormal window vs baseline. |
| `z_score` | `component:metric` | `zscore_abs_severity`, `zscore_peak_value`, `zscore_duration` per anomaly event. |
| [boundary_wait](boundary_wait/) | `component` | Compare matched waits across receivers, peers and directions. |
| [synchronous_waits](synchronous_waits/) | `component` | Check whether rare waits recur at the same time from different callers. |
| [replica_interruption](replica_interruption/) | `component` | Time a local interruption with log counts and compare connection changes across replicas. |
| `multimodal_threshold` | `component` | `metric_detector_score`, `trace_detector_score`, `log_detector_score` — per-modality threshold hits; carries ranked per-modality candidate lists in `evidence` for weighted voting. |
| `causal_evidence` | `component` | Fixed multi-modal "causal evidence" vocabulary per service (metric/trace/log z-scores, deltas, distribution shifts, error rates, topology degree); carries trace-topology edges in `evidence`. Pairs with `role_alignment` (= CERA). |

The **Entity level** column is each algorithm's *natural* output granularity, not a hard
limit — metric-level features can be aggregated to a component, and a component-level
featurizer can be scoped to a metric subset. Choose the algorithm by the granularity your
goal needs (locate an anomalous component vs pinpoint an anomalous metric), then feed it
the input scope you decided on above. You're free to DIY a featurizer too — as long as it
returns the `Features` shape, any ranker that fits its output can consume it.
