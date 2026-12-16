# stable_anomaly_recovery — transient jump magnitude over burst windows

For each metric and each transient burst window, measures the jump from the stable
stretch just before the burst to the burst itself, emitting absolute jump, change
severity, and peak intensity.

## Core idea

Transient faults look like a stable→jump→recovery burst: the signal is calm, spikes
during the incident, then returns. The diagnostic quantity is the **magnitude of the
jump** relative to the immediately preceding stable level — not a long-window
deviation. Crucially this featurizer keeps the **absolute jump** (`sar_abs_jump`)
alongside the rate, because for many transient faults the raw size of the excursion
is what distinguishes the culprit, even when the relative change rate is modest.

## Procedure

For every metric column and every burst range `[start, end]` from the `AnomalyTime`:

1. `burst` = finite values in `[start, end]`; skip if empty.
2. `stable = values[max(0, start − stable_window_size) : start]` (finite); if empty,
   fall back to the burst values for the baseline.
3. `stable_mean = mean(stable)`, `anomaly_mean = mean(burst)`.
4. `change = anomaly_mean − stable_mean`;
   `change_rate = change / |stable_mean|` (or `±inf` when `|stable_mean| ≈ 0`);
   `severity = |change_rate|`, falling back to `|change|` when the rate is infinite.
5. Emit per entity, **max-aggregated** across that entity's bursts:
   - `sar_abs_jump     = |change|`        (absolute mean jump)
   - `sar_abs_severity = severity`        (change rate vs the stable mean)
   - `sar_peak_value   = max(|burst|)`    (peak absolute value in the burst)

## Input / Output

- **Consumes**: the `AnomalyTime` dict (burst ranges) and a metric matrix +
  timestamps. Ranges are derived by TIME: resolve each `start_time`/`end_time`
  against this frame's timestamps; fall back to raw `start_index`/`end_index` only
  when no timestamps are present; an unresolved `end` defaults to the last row.
- **Returns** the `Features` plain dict (see `tools/featurization/README.md`):
  - `features = {"sar_abs_severity": {...}, "sar_abs_jump": {...},
    "sar_peak_value": {...}}`, each `{component:metric: value}`.
  - `method = "stable_anomaly_recovery_features"`
  - `evidence = {events: [{entity_id, start_index, end_index, features:{abs_severity,
    abs_jump, peak_value, stable_mean, anomaly_mean}}], fallback?}`.
- **Entity level**: `component:metric` (metric-level).

## When to use / when not

- Pairs with the `stable_anomaly_recovery` time detector for transient,
  burst-shaped faults.
- Use when absolute jump magnitude (not just rate) matters, or when faults are short
  spikes against a quiet baseline.
- Prefer `z_score` for general anomaly-window severity/peak/duration; prefer
  `robust_scorer` when you want a single fully scale-free deviation.

## Key parameters

| Parameter | Default | Meaning |
|-----------|---------|---------|
| `stable_window_size` | 5 | Points immediately before the burst used as the stable baseline. |

Widen it for slow-moving metrics; keep it short enough to stay inside the truly
"stable" stretch before the burst.

## Interpretation

- Rank with the per-feature ranker using `sar_abs_severity` (rate) or `sar_abs_jump`
  (absolute magnitude), depending on whether relative or raw excursion is the signal.
- `sar_abs_severity` is dimensionless (within a metric type). `sar_abs_jump` and
  `sar_peak_value` are in the metric's **raw units** — do not compare them directly
  across heterogeneous metrics; let the ranker normalise per metric.
- Zero-baseline awareness: when the stable mean is ≈ 0 the rate is undefined and
  severity degrades to the absolute jump, so a 0→nonzero burst still scores.
