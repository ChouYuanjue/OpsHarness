# BOCPD — multivariate Bayesian online change-point onset

Finds the single most likely *system-wide* change point across a symptom-metric
matrix and returns the window from that onset to the end of the query range. It
models the data as a sequence of stationary segments and watches for the moment
the current segment "resets."

## Core idea

A persistent fault shifts the joint distribution of several correlated symptom
metrics at one instant. Bayesian Online Change-Point Detection (Adams & MacKay)
tracks, at every step, a posterior over the **run length** — how many steps have
elapsed since the last change. While the system is stationary the most-probable
run length grows by 1 each step; when a regime shift arrives the run-length
posterior collapses back toward 0. That collapse is the change point. Modelling
all metrics jointly (multivariate) gives one coherent onset instead of one per
series.

## Procedure

1. **Prepare the matrix.** Coerce to numeric, forward-fill/zero-fill gaps, drop
   constant columns, and min-max normalise each remaining column to `[0, 1]` so
   no single metric's scale dominates the joint likelihood. Optionally downsample
   long series to ~120 points (stride `ceil(n / target)`) so inference stays
   tractable; remember the stride to map indices back to real timestamps.
2. **Run-length recursion with a multivariate-t predictive.** Keep a matrix
   `P[r, t]` = probability that the run length is `r` at step `t` (start
   `P[0,0]=1`). For each new row `x_t`:
   - Compute the posterior-predictive density of `x_t` under each active run's
     model. Use a **multivariate Student-t** predictive (the marginal of a
     Normal–inverse-Wishart conjugate prior): each run `r` carries sufficient
     stats `(mu_r, kappa_r, nu_r, Psi_r)`; the predictive is multivariate-t with
     `df = nu_r - d + 1`, location `mu_r`, and shape
     `Psi_r * (kappa_r + 1) / (kappa_r * (nu_r - d + 1))` (use a pseudo-inverse /
     `allow_singular` for robustness in high dimensions).
   - Apply a **constant hazard** `H = 1/lambda` (geometric prior on segment
     length). Growth: `P[r+1, t+1] = P[r, t] * pred_r * (1 - H)`. Change:
     `P[0, t+1] = sum_r P[r, t] * pred_r * H`. Normalise the column; if it
     underflows to a non-finite total, reset mass to `P[0]=1`.
   - Update every run's sufficient stats with `x_t` (standard NIW updates:
     `kappa += 1`, `nu += 1`, `mu` shifts toward the new point, scatter added to
     `Psi`), and record `argmax_r P[r, t]` as the most-probable run length.
3. **Extract change points from run-length collapses.** Walk the most-probable
   run-length series; a step where it drops by more than `min_jump` is a
   candidate. Merge candidates closer than `min_distance` steps, keeping the
   larger collapse. The **first** surviving change point is the onset.
4. **Map onset → window.** The split index becomes `primary_range.start`; the end
   is the last sample of the (downsampled) query window — a placeholder onset is
   reliable, recovery is not (see Interpretation). Convert indices back to real
   timestamps through the downsample stride.

## Input / Output

- **Consumes**: a wide symptom-metric matrix (rows = timestamps, columns =
  `component:metric`) chosen in stage 1, or a single 1-D series, plus optional
  `timestamps`.
- **Returns**: the `AnomalyTime` plain dict defined in
  `tools/anomaly_time_detection/README.md` — `time_ranges` (here a single
  interval from onset to window end), `primary_range` pointing at that interval,
  `method`, and `evidence`. Put the detected change points (with collapse scores),
  the selected metrics, the downsample record, and any fallback marker in
  `evidence`. Populate both `start_index/end_index` and `start_time/end_time`
  when timestamps are available; downstream featurization splits the baseline
  vs. abnormal windows by **time**, not by raw index, so the timestamps must be
  honest about the (downsampled) positions.

## When to use / when not

- **Use** when you have several correlated symptom metrics and want one coherent
  system-wide onset plus a clean baseline/anomaly split — the strongest default
  for a persistent regime shift.
- **Prefer a sibling** when the fault is a brief transient that a global
  change-point smooths over: `stable_anomaly_recovery` for stable→jump→recovery
  bursts, `prepost_median_contrast` for a sharp local jump/dip, or `z_score` for
  a simple per-series threshold cross-check (especially zero-baseline counters).

## Key parameters

Adjustable guidance — start from these defaults and tune to the dataset.

| Parameter | Default | Meaning |
|-----------|---------|---------|
| `hazard_lambda` | 50.0 | Expected run length before a change; higher → fewer change points |
| `min_jump` | 1.0 | Minimum run-length collapse counted as a change point |
| `min_distance` | 5 | Merge change points closer than this many steps |
| `downsample_target_points` | 120 | Downsample long series to this many points (None = off) |
| `baseline_ratio` | 0.5 | Fallback split fraction when no change point is found |
| `fallback_robust_threshold` | 3.5 | Robust (MAD) deviation score that triggers the fallback onset scan |
| `fallback_min_baseline_points` | 3 | Minimum prefix baseline points before the fallback scan can fire |

## Interpretation

- `primary_range.start` is the onset; feed the whole `AnomalyTime` into a stage-3
  featurizer (e.g. `robust_scorer`) to rank the metrics that deviate.
- **`end_time` is a placeholder** at the window edge — BOCPD localises onset, not
  recovery. Refine it by reading the symptom series forward from the onset to the
  point it returns to baseline before splitting in featurization; an over-wide
  abnormal window dilutes the stage-3 signal.
- **Fallbacks** (record which one fired in `evidence`): with too little prepared
  data or no detected collapse, degrade gracefully — first try the earliest
  metric that deviates from its prefix baseline by more than
  `fallback_robust_threshold` (robust MAD z-score), else fall back to the input
  window start, else a plain `baseline_ratio` split. A `baseline_ratio` fallback
  means treat the timing as approximate.
- Constant or near-constant inputs are dropped before inference, so a matrix of
  flat metrics yields an empty result rather than a spurious change point.
