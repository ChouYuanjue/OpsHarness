# Anomaly Time Detection

Given one or more **symptom metrics** (the ones you've picked out as symptoms), locate
the time window(s) where those metrics first deviate from their baseline.

Each algorithm lives in its own subfolder (`anomaly_time_detection/<algorithm>/`)
as an **algorithm idea card** (`README.md`) you read and then implement yourself in
Python against the dataset's schema — there is no importable template. Whatever you
implement should stay self-contained (depend only on the telemetry
data and standard numeric libraries, not on another tool's logic) and **return the
`AnomalyTime` plain dict below** so a downstream featurizer can consume it.

## Input

A symptom-metric time series for the query window:

- a single 1-D series `(values, timestamps)`, or
- a wide matrix (rows = timestamps, columns = `component:metric`).

The agent decides which symptom metrics to feed in (e.g. `success_rate`,
`*_latency`). Tools do not hard-code which columns are "symptoms".

## Output — `AnomalyTime` (plain dict)

```python
{
    "time_ranges": [
        {"start_time": <ts|None>, "end_time": <ts|None>,
         "start_index": <int|None>, "end_index": <int|None>},
        ...
    ],
    "primary_range": {<the most significant TimeRange>} | None,
    "method": "<algorithm name>",
    "evidence": { ... }          # algorithm-specific (change points, baseline stats, ...)
}
```

- `time_ranges` is the list of detected anomalous intervals (`List[TimeRange]`).
- `primary_range` is a convenience pointer to the interval the downstream
  featurization stage should split on (usually the earliest / strongest one).
- `start_index` / `end_index` are positions into the series; `start_time` /
  `end_time` are the corresponding timestamps. Either pair may be `None` when an
  algorithm only knows one representation — downstream tools resolve whichever is
  present.
- **`end_time` is often a placeholder.** Most detectors here pin the *onset* reliably
  but cannot localize recovery, so they leave `end_time` at the query-window edge. That
  is not the real fault end — a too-wide abnormal window dilutes the featurization signal
  and pulls in post-recovery noise. The agent should refine `end_time` to the confirmed
  recovery point (read the symptom series forward from the onset until it returns to
  baseline) before splitting in featurization.

## How downstream uses it

`featurization` consumes `AnomalyTime`: it splits the data into a
**normal** window (before `primary_range.start`) and an **abnormal** window
(inside the range) and computes per-entity features.

## Available algorithms

| Algorithm | Granularity | Idea |
|-----------|-------------|------|
| `symptom_episodes` | multivariate | Separate consecutive service latency bursts and rank them by sustained breadth and severity. |
| `operation_onset` | univariate | Compare slow request fractions with an earlier control on the same operation. |
| `flow_onset` | multivariate | Check for an earlier simultaneous change in latency and call volume before a late resource peak. |
| `bocpd` | multivariate | Bayesian online change-point detection over the symptom-metric matrix — finds the system-wide shift point. |
| `prepost_median_contrast` | multivariate | Robust local pre/post median contrast — picks the strongest short-window onset for transient metric shifts. |
| `z_score` | univariate | Per-series z-score threshold with zero-baseline awareness — flags points beyond N·σ of the baseline. |
| `stable_anomaly_recovery` | univariate | Detects transient `stable → jump → recovery` windows for short-lived faults. |
