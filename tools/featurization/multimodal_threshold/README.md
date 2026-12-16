# multimodal_threshold — per-modality detector scores + voting candidate lists

Three independent threshold detectors (metrics, traces, logs) each score
per-component anomaly evidence over a baseline-vs-incident split and emit a ranked
top-k component list. The flat per-component score per modality becomes a feature;
the ranked lists ride in `evidence` for position-weighted voting downstream.

## Core idea

Different modalities catch different fault signatures: a metric threshold catches
resource saturation, a trace latency threshold catches slow spans, a log detector
catches error bursts or silenced services. Rather than fuse them into one number, run
each as an independent detector and keep its **ranked candidate list**; a component
flagged by several modalities — and ranked high in each — is a far stronger suspect
than one flagged by a single modality. This is the SimpleRCA / Nezha-style
component-level localisation pattern, and it pairs with position-weighted voting.

## Procedure

Work over pre-split baseline (normal) vs incident (abnormal) frames per modality.
Optionally restrict to a `components` allow-list. Run three detectors:

1. **Metric detector** — for each component, for each *recognized* metric (kind ∈
   {cpu, memory, latency, error} by name): `threshold = quantile(baseline,
   metric_quantile)`, `max_value = max(incident)`. Flag if `max_value >
   threshold_multiplier · threshold`; for cpu/memory additionally require crossing an
   absolute gate (`resource_absolute_threshold` for raw %, or
   `normalized_resource_threshold` when values are 0–1 normalised). The component's
   score is the top metric's `ratio = max_value / threshold`. **Fallback**: if no
   component clears the absolute test, switch to a *relative quantile shift* —
   `score = |incident_q − base_q| / max(|base_q|, std(baseline), 1e-8)` per metric —
   so wholly-relative anomalies still surface.
2. **Trace detector** — for each non-entry-layer component, convert span `duration`
   to ms (unit auto-detected from magnitude), take `p90`. Flag if `p90 >
   trace_latency_threshold_ms`; score = `p90`. When baseline traces exist, attach the
   baseline p90 and latency ratio as evidence.
3. **Log detector** — first detector that fires wins, in order: (a) **error-ratio
   increase** — per component, `abnormal_error_ratio > 1.5 · normal_error_ratio` with
   enough volume (score = the ratio delta); (b) **count reduction** — a service whose
   clean (INFO) log volume drops markedly (e.g. abnormal < 0.6 · normal on a busy
   service; score = reduction fraction) — i.e. a silenced/stuck service; (c) **simple
   error count** — top components by raw abnormal error-line count (entry-layer
   dropped).

Each detector sorts its candidates descending and keeps the top `top_k_per_modality`.

## Input / Output

- **Consumes**: baseline + incident DataFrames per modality
  (`normal_metrics`/`abnormal_metrics`, `…_traces`, `…_logs`). The adapted layer
  derives these two windows from the `time_range` + the stage-2 `AnomalyTime` by
  TIME, then passes the pre-split frames in (column names resolved via candidate
  lists, never hard-coded). An optional `metric_schema` names the metric
  long-format columns; an optional `components` list restricts the universe.
- **Returns** the `Features` plain dict (see `tools/featurization/README.md`):
  - `features = {"metric_detector_score": {component: score},
    "trace_detector_score": {...}, "log_detector_score": {...}}`.
  - `method = "multimodal_threshold_features"`
  - `evidence = {modality_candidates: {metrics: [...], traces: [...], logs: [...]},
    normal_rows, abnormal_rows}` — each candidate is `{component, score, evidence}`;
    the per-modality **ranked lists** are the handoff to weighted voting.
- **Entity level**: `component` (no per-metric key). Keys have no `":"`.

## When to use / when not

- Use when metrics **and** traces **and** logs are available and you want
  component-level localisation directly, plus cross-modality corroboration via voting.
- Prefer `causal_evidence` when you want a rich fixed evidence vector per service and
  topology-aware ranking (CERA). Prefer the metric-level featurizers
  (`robust_scorer` / `z_score` / `stable_anomaly_recovery`) when you only have
  metrics and want per-`component:metric` deviation.

## Key parameters

| Parameter | Default | Meaning |
|-----------|---------|---------|
| `threshold_multiplier` | 1.19 | Incident max must exceed this × baseline quantile to flag a metric. |
| `metric_quantile` | 0.95 | Baseline quantile used as the metric threshold. |
| `resource_absolute_threshold` | 80.0 | Absolute cpu/memory gate (raw %). |
| `normalized_resource_threshold` | 0.8 | cpu/memory gate when values are 0–1 normalised. |
| `trace_latency_threshold_ms` | 100.0 | p90 span-latency threshold (ms). |
| `top_k_per_modality` | 5 | Max candidates kept per detector. |
| `include_metric_relative_fallback` | True | Enable the relative-shift metric fallback. |
| `entry_layer_keywords` | None | Substrings marking entry-layer components to skip in traces/logs (e.g. `["frontend","gateway"]`). |
| `duration_unit` | "auto" | Trace duration unit (`auto`/`ms`/`us`/`ns`/`s`). |
| `downsample_target_points` / `max_rows_per_modality` | 120 / 10000 | Optional downsampling caps for large frames (engineering knob, not algorithmic). |

## Interpretation

- Feed the whole `Features` dict (scores **and** `evidence.modality_candidates`) to
  the `weighted_voting` ranker — the ranked lists, not just the scores, drive voting.
- A component appearing high in multiple modalities is a much stronger candidate than
  one appearing in a single modality.
- Scores are **not cross-modality comparable** in raw units (a metric ratio, a p90 in
  ms, and a log ratio delta live on different scales) — voting compares *rank
  position* within each modality, not raw magnitudes.
- Graceful degradation: any modality whose frames are absent simply contributes no
  candidates; the others still vote. The log detector also degrades through its three
  tiers when baseline logs or level fields are missing.
- Zero-baseline awareness: a metric whose baseline quantile is ≈ 0 is handled via the
  safe-ratio guard so a 0→nonzero incident still flags rather than dividing by zero.
