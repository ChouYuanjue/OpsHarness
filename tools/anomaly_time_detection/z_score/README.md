# Z-Score — per-series threshold onset with zero-baseline awareness

Flags contiguous runs of points that deviate beyond `z_threshold·σ` of a baseline
window, with a special rule for metrics that normally sit at zero. A fast, simple
per-series detector and a good cross-check for `bocpd`.

## Core idea

If the early part of a series describes "normal," then a point far outside that
spread (in standard deviations) is anomalous. Contiguous flagged points form an
anomaly interval. The crucial refinement is **zero-baseline awareness**: a metric
that is normally exactly 0 (error counts, restart counts) has `σ ≈ 0`, so the
classic z-score blows up or is undefined — instead, *any* non-zero value is a
genuine anomaly (a condition that did not exist before), which is often the most
significant signal in the system.

## Procedure

1. **Baseline.** Take the first `baseline_ratio` of the series (at least 3 points)
   as the baseline; compute `mean` and `std`. Require a minimum series length
   (~5 points) or return an empty result with an `insufficient_data` marker.
2. **Flag points.**
   - **Zero-baseline branch:** if `|mean| < eps` and `std < eps`, flag every point
     with `value > 0`.
   - **Normal branch:** if `std` is degenerate (≈0) floor it to
     `max(|mean|·0.01, 1e-6)`, then flag points where `|value − mean| / std >
     z_threshold`.
3. **Form intervals.** Scan the boolean flag array; each maximal run of
   consecutive flagged points becomes a candidate `[start_index, end_index]`. Keep
   runs of length `≥ min_event_duration` (use a minimum duration of 1 in the
   zero-baseline branch — a single nonzero point counts).
4. **Multi-metric union + dedup.** For a wide frame, run each column
   independently, tag each interval with its originating `metric`, and union them.
   Then cluster intervals whose **onset timestamps** fall within
   `deduplicate_window_minutes` of each other (convert timestamps to ms; sort by
   onset; greedily group while `start − cluster_start ≤ window`). Merge each
   cluster into one range spanning the earliest start to the latest end, recording
   the contributing `metrics` and `source_range_count`.
5. **Primary range.** The earliest interval (smallest start) becomes
   `primary_range`.

## Input / Output

- **Consumes**: a single 1-D series, or a wide frame of symptom metrics, plus
  optional `timestamps`.
- **Returns**: the `AnomalyTime` plain dict from
  `tools/anomaly_time_detection/README.md` — `time_ranges` (possibly several
  intervals, each carrying its `metric` or merged `metrics`), `primary_range`
  (earliest), `method`, and `evidence`. Keep per-series detail (baseline
  mean/std, baseline point count, `zero_baseline` flag) under
  `evidence.per_metric` *before* deduplication. Populate both index and timestamp
  fields where timestamps exist; downstream featurization splits by **time**, not
  index.

## When to use / when not

- **Use** for fast, simple onset detection and as a sanity cross-check against
  `bocpd`; indispensable when a symptom is a zero-baseline counter (errors,
  restarts) where any nonzero value matters.
- **Prefer a sibling** when the signal is a coordinated multivariate regime shift
  (`bocpd`), a transient stable→jump→recovery burst
  (`stable_anomaly_recovery`), or a sharp local jump best caught by a robust
  pre/post contrast (`prepost_median_contrast`). Plain z-score is per-point and
  sensitive to noisy baselines.

## Key parameters

Adjustable guidance — start from these defaults and tune to the dataset.

| Parameter | Default | Meaning |
|-----------|---------|---------|
| `z_threshold` | 3.0 | Sigma threshold for the normal branch |
| `baseline_ratio` | 0.5 | Fraction of each series used as the baseline window |
| `min_event_duration` | 2 | Minimum consecutive flagged points (forced to 1 in the zero-baseline branch) |
| `zero_baseline_enabled` | True | Enable the zero-baseline rule |
| `zero_baseline_epsilon` | 1e-10 | Threshold below which a baseline counts as "zero" |
| `deduplicate_window_minutes` | 3.0 | Merge this tool's own ranges whose onsets fall within this window (None = off) |

## Interpretation

- A zero-baseline hit (`evidence...zero_baseline = True`) is highly significant —
  a condition that did not exist before; weight it heavily over ordinary
  threshold crossings.
- Per-metric onset times help separate the **primary** symptom from later
  cascades — the earliest cluster is usually the root symptom, later ones the
  propagation.
- An empty `time_ranges` with an `insufficient_data` marker means the series was
  too short to baseline; widen the query window or use a different detector.
- `end_time` here is a real exceedance boundary, but for short or noisy series
  still confirm the recovery point before featurization splits on it.
