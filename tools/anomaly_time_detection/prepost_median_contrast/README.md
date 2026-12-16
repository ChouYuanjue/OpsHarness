# Pre/Post Median Contrast — robust local onset scan

For each candidate timestamp, compares the median of a preceding baseline window
with the median of a short following window, normalises that contrast by a robust
scale, and selects the strongest contrast across the series as the anomaly onset.

## Core idea

A local onset is the instant where the level *just before* a timestamp differs
sharply from the level *just after* it. Using **medians** (not means) on short
windows makes the contrast robust to outliers and a single-sample jump; dividing
by a **robust scale** (MAD-based) turns the raw jump into a unitless score
comparable across metrics and scales. The candidate index with the largest
aggregated score is the onset. Because each candidate only looks at a small local
neighbourhood, this catches sharp transient jumps/dips that a global,
regime-oriented detector (BOCPD) would treat as too small.

## Procedure

1. **Prepare.** Coerce the symptom metrics to a numeric wide matrix; forward/back-
   fill and zero-fill residual gaps. Require at least `min_pre_points +
   min_post_points` samples.
2. **Per-metric global scale.** For each column compute a global robust scale
   `1.4826 · MAD` (fall back to std if MAD≈0). This anchors a floor so a locally
   flat baseline cannot make the score explode.
3. **Scan candidates.** For each candidate index `t` (from 1 onward):
   - Pre-window = up to `pre_window_size` samples ending just before `t`;
     post-window = up to `post_window_size` samples from `t` forward. Skip if
     either has fewer than `min_pre_points` / `min_post_points` samples.
   - For each metric: `center = median(pre)`, `after = median(post)`,
     `scale = robust_scale(pre, center, floor = global_scale ·
     scale_floor_fraction)` where `robust_scale = max(1.4826·MAD(pre),
     |center|·relative_scale_floor, epsilon, floor)`.
   - Directional contrast: `delta` per `direction_mode` —
     `abs` → `|after − center|`; `increase` → `max(0, after − center)`;
     `decrease` → `max(0, center − after)`; `infer` → decide increase vs.
     decrease from the metric name (rate/success/availability-like names treat a
     *drop* as the anomaly). Score = `delta / max(scale, epsilon)`.
   - Aggregate the per-metric scores into the candidate score (`max` by default,
     or `sum`).
4. **Optional smoothing.** If `smooth_window_size > 1`, apply a centered
   moving average over the candidate-score series.
5. **Pick the peak.** `peak_index = argmax(scores)`; the peak score must be
   positive (and `≥ min_score` if set), else return an empty result. Optionally
   **backtrack**: if `backtrack_fraction` is set, walk left from the peak while
   scores stay `≥ backtrack_fraction · peak_score` to catch the true ramp start.
   That index is `primary_range.start`; the end is the last sample of the window.

## Input / Output

- **Consumes**: a wide symptom-metric matrix (rows = timestamps, columns =
  `component:metric`) or a single 1-D series, plus optional `timestamps`.
- **Returns**: the `AnomalyTime` plain dict from
  `tools/anomaly_time_detection/README.md` — a single `time_range` from the
  selected onset to the window end, `primary_range` pointing at it, `method`, and
  `evidence`. Put the peak index/score, the per-metric scores at the peak, the
  top candidate indices, and the selected metrics in `evidence`. Populate both
  index and timestamp fields when timestamps exist; downstream featurization
  splits by **time**, not index.

## When to use / when not

- **Use** for short incident windows where the signal is a sharp local jump, dip,
  or spike, and when several symptom metrics should contribute to one coherent
  onset. A good alternative when `bocpd` is too conservative because the anomaly
  is transient rather than a sustained regime shift.
- **Prefer a sibling** for a genuine persistent regime shift (`bocpd`), a
  burst that must also *recover* to a quiet level
  (`stable_anomaly_recovery`), or a simple per-series threshold / zero-baseline
  counter (`z_score`).

## Key parameters

Adjustable guidance — start from these defaults and tune to the dataset.

| Parameter | Default | Meaning |
|-----------|---------|---------|
| `pre_window_size` | 8 | Samples before a candidate used as local baseline |
| `post_window_size` | 3 | Samples from the candidate forward used as the local abnormal window |
| `min_pre_points` | 2 | Minimum pre-window points required to score a candidate |
| `min_post_points` | 1 | Minimum post-window points required to score a candidate |
| `scale_floor_fraction` | 0.5 | Fraction of each metric's global robust scale used as a floor |
| `relative_scale_floor` | 0.02 | Extra scale floor relative to the local center |
| `epsilon` | 1e-6 | Absolute numerical scale floor |
| `direction_mode` | `abs` | `abs`, `increase`, `decrease`, or `infer` direction handling |
| `score_aggregation` | `max` | Aggregate per-metric scores by `max` or `sum` |
| `smooth_window_size` | 1 | Centered moving-average smoothing over candidate scores (1 = off) |
| `backtrack_fraction` | None | Walk left from the peak while scores stay ≥ this fraction of the peak (None = off) |
| `min_score` | None | Minimum peak score; lower peaks return no range (None = off) |
| `top_scores_limit` | 5 | Number of peak candidates surfaced in evidence |

## Interpretation

- `primary_range.start` is the strongest local onset; `evidence.peak_score` is its
  contrast score and `evidence.peak_metric_scores` shows which metrics drove it.
- `evidence.top_scores` lists the strongest candidate indices — useful for manual
  review when several onsets compete or to spot a secondary cascade.
- An empty result (`evidence.fallback` set to `insufficient_data`, `no_scores`,
  `no_positive_contrast`, or `score_below_min_score`) means no candidate showed a
  meaningful jump; loosen `min_score`, widen the window, or try another detector.
- **`end_time` is a placeholder** at the window edge — this scan localises onset,
  not recovery. Refine `end_time` to the confirmed recovery point before
  featurization splits on it.
- `direction_mode = infer` keys off metric names; on datasets with neutral or
  unusual naming prefer an explicit `increase` / `decrease` / `abs` to avoid a
  wrong-direction miss.
