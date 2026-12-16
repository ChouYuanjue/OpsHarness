# Stable-Anomaly-Recovery (SAR) — transient burst onset

Detects transient faults with a `stable → jump → recovery` shape: a quiet window,
a short burst whose mean jumps far from the stable level, then a return to a quiet
level. Good for short-lived spikes that a global change-point detector smooths
over.

## Core idea

Some faults are brief: a metric sits flat, spikes for a handful of samples, then
settles again. A persistent change-point detector averages such a burst away,
and a point-threshold may miss it if the burst's individual points are not
extreme relative to the *whole* series. SAR instead looks for the **temporal
shape** directly — a low-variance "before" window, a short window whose mean is
many stable-σ away, and a low-variance "after" window. Requiring both a quiet
lead-in and a quiet recovery makes the detector specific to genuine transients
rather than ramps or sustained shifts.

## Procedure

1. **Prepare.** Coerce to numeric; downsample long series to ~240 points (evenly
   spaced indices via `linspace`) so the sliding scan stays cheap, remembering
   the mapping back to real timestamps. Require at least
   `stable_window_size + anomaly_window_min + recovery_window_size` samples.
2. **O(1) window stats.** Build prefix-sum arrays of `values` and `values²` so any
   window's mean and std come out in constant time:
   `mean(a,b) = (P[b]−P[a])/(b−a)`,
   `std(a,b) = sqrt(max((Psq[b]−Psq[a])/(b−a) − mean², 0))`.
3. **Slide and match.** For each start index `i`:
   - Take the stable window `[i, i+stable_window_size)`; require its
     `std ≤ stable_std_threshold` (else advance `i`).
   - Try burst lengths `a_len` from `anomaly_window_min` to `anomaly_window_max`.
     For the burst window starting right after the stable window, require its mean
     to jump: `|anomaly_mean − stable_mean| ≥ jump_threshold_factor · stable_std`.
   - Require the following recovery window
     `[anomaly_end, anomaly_end+recovery_window_size)` to be quiet:
     `std ≤ recovery_std_threshold`.
   - On the first burst length that satisfies all three, record the burst window
     `[anomaly_start, anomaly_end−1]` as a range (plus the stable/anomaly/recovery
     boundaries and means as evidence), then jump `i` past the recovery window and
     continue scanning for further bursts. If nothing matches, advance `i` by 1.
4. **Multi-metric union + dedup.** For a wide frame, scan each column, tag ranges
   with their `metric`, union them, then cluster ranges whose **onset timestamps**
   fall within `deduplicate_window_minutes` (same time-based clustering as the
   sibling detectors) and merge each cluster into one range spanning earliest
   start to latest end with the contributing `metrics`.
5. **Primary range.** The earliest range becomes `primary_range`.

## Input / Output

- **Consumes**: a single 1-D series, or a wide frame of symptom metrics, plus
  optional `timestamps`.
- **Returns**: the `AnomalyTime` plain dict from
  `tools/anomaly_time_detection/README.md` — `time_ranges` (each marking a burst
  window or a merged burst cluster), `primary_range` (earliest), `method`, and
  `evidence`. Keep the per-window stable/anomaly/recovery boundaries and means in
  `evidence.windows` (single series) or `evidence.per_metric` (frame) *before*
  deduplication. Populate index and timestamp fields together; downstream
  featurization splits by **time**, not index.

## When to use / when not

- **Use** for transient / intermittent faults — brief CPU, latency, or
  error spikes that recover on their own — as a complement to `bocpd` (level
  shifts) and `z_score` (point outliers).
- **Prefer a sibling** when the fault is a *persistent* regime shift (`bocpd`),
  a simple per-series threshold cross-check or zero-baseline counter (`z_score`),
  or a single sharp local jump without a required recovery
  (`prepost_median_contrast`).

## Key parameters

Adjustable guidance — start from these defaults and tune to the metric's units
(thresholds are std-based and therefore scale-sensitive).

| Parameter | Default | Meaning |
|-----------|---------|---------|
| `stable_window_size` | 5 | Length of the pre-burst stable window |
| `recovery_window_size` | 5 | Length of the post-burst recovery window |
| `anomaly_window_min` / `anomaly_window_max` | 1 / 8 | Burst-length range to search |
| `stable_std_threshold` | 10.0 | Max std for a window to count as stable |
| `recovery_std_threshold` | 25.0 | Max std for a window to count as recovered |
| `jump_threshold_factor` | 3.0 | Burst mean must jump this many stable-σ |
| `downsample_target_points` | 240 | Downsample long series to this many points (None = off) |
| `deduplicate_window_minutes` | 3.0 | Merge this tool's own ranges whose onsets fall within this window (None = off) |

## Interpretation

- The detected `primary_range` is the **burst itself**, not a baseline split — its
  start and end both lie inside the abnormal window, so the recovery point is
  already localised (unlike `bocpd`, whose `end_time` is a placeholder).
- Thresholds are std-based and scale-sensitive; if a metric's natural units are
  large, raise `stable_std_threshold` / `recovery_std_threshold` accordingly, and
  tune `jump_threshold_factor` to how sharp a spike must be.
- An empty `time_ranges` means no window matched all three shape constraints —
  the fault may be persistent (try `bocpd`) or too gradual for a burst model.
- Pairs naturally with a transient-jump featurizer
  (`featurization/stable_anomaly_recovery`) to score the burst magnitude.
