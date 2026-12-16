# z_score — per-event severity / peak / duration features

For each metric and each anomaly range, measures how strongly the abnormal window
departs from the few points just before it, emitting three separate, fusable feature
families: change severity, peak intensity, and persistence (duration).

## Core idea

A single deviation number conflates *how big*, *how intense*, and *how long*. Keeping
them as three families lets the ranker weight them independently — a brief sharp
spike (high peak, short duration) reads differently from a sustained drift (moderate
severity, long duration). Severity is expressed as a **change rate** vs a local
pre-window mean, which is comparable within a metric type even when absolute scales
differ; peak and duration carry the metric's own units / timestamp units.

## Procedure

For every metric column and every range `[start, end]` resolved from the
`AnomalyTime` (see Input/Output):

1. `event_vals` = finite values in `[start, end]`; skip if empty.
2. `pre = values[max(0, start − pre_window) : start]` (finite); if empty, fall back
   to using the event values for the baseline.
3. `pre_mean = mean(pre)`, `post_mean = mean(event_vals)`, `peak = max(|event_vals|)`.
4. `change = post_mean − pre_mean`;
   `change_rate = change / |pre_mean|` (or `±inf` when `|pre_mean| ≈ 0`);
   `severity = |change_rate|`, falling back to `|change|` when the rate is infinite.
5. `duration = timestamp(end) − timestamp(start)` (in timestamp units; e.g. seconds
   after datetime subtraction). With no timestamps, `duration = end − start + 1`
   (point count).
6. Emit per entity, **max-aggregated** across that entity's ranges:
   - `zscore_abs_severity = severity`
   - `zscore_peak_value   = |peak|`
   - `zscore_duration     = duration`

## Input / Output

- **Consumes**: the `AnomalyTime` dict and a metric matrix + timestamps. Ranges are
  derived by TIME — for each range, resolve `start_time`/`end_time` against this
  frame's timestamps (`start` = first index with `ts ≥ start_time`, `end` = last
  index with `ts ≤ end_time`); fall back to raw `start_index`/`end_index` only when
  no timestamps are present; an unresolved `end` defaults to the last row.
- **Returns** the `Features` plain dict (see `tools/featurization/README.md`):
  - `features = {"zscore_abs_severity": {...}, "zscore_peak_value": {...},
    "zscore_duration": {...}}`, each `{component:metric: value}`.
  - `method = "z_score_features"`
  - `evidence = {events: [{entity_id, start_index, end_index, features:{...raw
    stats...}}], fallback?}` — one entry per per-entity event with its raw
    `abs_severity / change_rate / peak_value / duration / pre_mean / post_mean`.
- **Entity level**: `component:metric` (metric-level).

## When to use / when not

- Pairs with the `z_score` time detector for a uniform z-score pipeline.
- Use when you want magnitude, intensity, and persistence as separate signals the
  ranker can fuse (e.g. weight severity + peak + duration).
- Prefer `robust_scorer` when you want one robust, fully scale-free deviation per
  metric; prefer `stable_anomaly_recovery` for transient bursts where absolute jump
  magnitude (not just rate) is the point.

## Key parameters

| Parameter | Default | Meaning |
|-----------|---------|---------|
| `pre_window` | 3 | Number of points just before each range used as the local baseline for `pre_mean`. |

A larger `pre_window` smooths the local baseline; keep it small relative to the
anomaly window.

## Interpretation

- Rank with the per-feature ranker using `zscore_abs_severity`, or fuse
  severity + peak + duration via feature weights.
- `zscore_abs_severity` is a change *rate* — comparable **within** a metric type,
  less so across types. `zscore_peak_value` is in the metric's **raw units** (not
  cross-metric comparable); let the ranker normalise per metric before mixing
  different metrics. `zscore_duration` is in timestamp units.
- Zero-baseline awareness: when `pre_mean ≈ 0` the rate is undefined, so severity
  degrades gracefully to the absolute change — a 0→nonzero jump still scores.
- Pitfall: with only a couple of pre-window points the local baseline is noisy;
  check `evidence.events` for the raw `pre_mean`/`post_mean`.
