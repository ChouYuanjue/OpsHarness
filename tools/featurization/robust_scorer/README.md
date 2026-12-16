# robust_scorer — robust (median/IQR) deviation per metric

Splits each metric series at the anomaly onset into a baseline (normal) window and
an anomaly (abnormal) window, then scores how far the abnormal window drifts from
its own baseline as a robust z-score. The deviation is emitted as the
`metric_max_shift` feature, one value per `component:metric`.

## Core idea

A robust z-score — `|x − median_baseline| / IQR_baseline` — is dimensionless, so
deviations are comparable **across metrics** with different units. Using median/IQR
instead of mean/std keeps the score from being dominated by a few baseline
outliers. The one trap: when the baseline is flat (IQR ≈ 0) the robust z collapses
back onto the metric's raw units, letting a large-unit metric falsely dominate
ranking. The fix is a graduated scale fallback that preserves scale-freeness, and a
hard 0 for a metric that is effectively constant.

## Procedure

1. **Derive windows by TIME.** From the `AnomalyTime`, take `primary_range` (or the
   first of `time_ranges`). Resolve its `start_time` against *this* frame's
   timestamps (`split = first index where ts ≥ start_time`) — the reliable
   cross-stage anchor. Only fall back to a raw `start_index` when no timestamp is
   available. If neither resolves, use a ratio split: `split = clamp(round(n ·
   baseline_ratio), 1, n−1)`. Everything before `split` is baseline; from `split`
   on is the anomaly window.
2. For each metric column, take the finite (non-NaN/inf) baseline and anomaly
   values. Skip a metric with too few points in either window.
3. **Robust deviation** for the metric:
   - `median = median(baseline)`
   - `scale = IQR(baseline) = percentile(baseline, 75) − percentile(baseline, 25)`
   - If `scale ≤ eps` (flat baseline): recompute `scale = IQR(baseline ∪ anomaly)`;
     if still `≤ eps`, `scale = std(baseline ∪ anomaly)`; if *still* `≤ eps` the
     metric is constant → emit `0.0`.
   - `metric_max_shift = max(|anomaly − median|) / scale`
4. Emit `metric_max_shift[component:metric] = value`.

## Input / Output

- **Consumes**: the `AnomalyTime` dict (stage 2) and a metric matrix (rows =
  timestamps, columns = `component:metric`), plus the timestamps. It derives the
  normal vs abnormal windows itself, by time.
- **Returns** the `Features` plain dict (see `tools/featurization/README.md` for the
  authoritative shape):
  - `features = {"metric_max_shift": {"<component:metric>": <float>, ...}}`
  - `method = "robust_scorer"`
  - `evidence = {node_names, baseline_points, anomaly_points, split_index,
    normal_rows, abnormal_rows, fallback}` — per-entity window point counts and the
    resolved split, plus a `fallback` reason if the time split could not be used.
- **Entity level**: `component:metric` (metric-level). The downstream ranker splits
  the key on `":"`.

## When to use / when not

- Pairs naturally with the `bocpd` time detector — BOCPD finds *when*, robust_scorer
  ranks *what* (the classic two-stage pipeline).
- Use whenever you have a clean baseline/anomaly split and want one dimensionless
  per-metric deviation that is safe to rank across heterogeneous metrics.
- Prefer `z_score` when you want severity, peak, and duration as separate fusable
  families; prefer `causal_evidence`/`multimodal_threshold` when you need
  component-level, multi-modal evidence rather than a single metric deviation.

## Key parameters

| Parameter | Default | Meaning |
|-----------|---------|---------|
| `min_baseline_points` | 1 | Skip a metric with fewer finite baseline points. |
| `min_anomaly_points` | 1 | Skip a metric with fewer finite anomaly points. |
| `baseline_ratio` | 0.5 | Fraction used for the fallback split when the `AnomalyTime` gives no usable time/index. |

These are sensible defaults, not a rigid contract — raise the minimums for noisy
short windows.

## Interpretation

- Higher `metric_max_shift` = larger robust deviation from baseline. It is
  **scale-free**, so values are directly comparable across metrics.
- The flat-baseline fallback is what guarantees scale-freeness; without it a
  near-constant baseline would inflate raw-unit metrics. If you reimplement, do not
  skip it.
- Zero-baseline awareness: a metric that sits at a constant value and then jumps is
  exactly the case the fallback handles — it still yields a finite, comparable score
  rather than an infinity.
- A high score on a naturally noisy metric (I/O, queue length) may be variance, not
  a fault — cross-check the baseline spread / point counts in `evidence`.
