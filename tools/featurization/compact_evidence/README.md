# compact_evidence — eight service contrasts for short incidents

Use for a service-oriented window with resource and latency series. This is an
OpsHarness adaptation of the RCAEval eight-feature profile in rca-algo, using
the definitions in [causal_evidence](../causal_evidence/) where applicable.
It provides evidence for diagnosis. It does not determine the fault reason.

## Inputs and computation

From `AnomalyTime`, choose equal-duration normal and abnormal slices with
comparable traffic. Check timing against the first sustained change. Align
service aliases once. In the first pass retain direction, start time, sample
counts and the metric behind each change. For each service compute:

| Feature | Computation and interpretation |
|---|---|
| `metric_anomaly_count` | Number of distinct metrics with absolute mean shift above three baseline standard deviations. Mark a constant baseline separately. Do not count rounding noise as a jump. |
| `metric_value_delta` | Sum absolute mean differences. Preserve per-metric contributions. Compare like units and peers before interpreting a large byte value as stronger than a CPU change. |
| `raw_metric_type::latency::mean_delta` | For latency series compute positive mean shift relative to the baseline magnitude. Expose separate quantiles and a near-zero flag. Do not divide by a zero baseline. |
| `trace_count_delta` | Absolute change in span counts over equal exposures. Show the sign alongside it. |
| `trace_self_duration_relative_shift` | For each span subtract the **union** of its direct child intervals clipped to the parent. Compare positive mean self-time increase divided by (absolute baseline mean + one source unit), times log1p of the smaller sample count. Skip if the clock is too coarse or children incomplete. |
| `topology_in_degree` | Distinct upstream services on verified cross-service edges during the event. |
| `abnormal_trace_rows` | Incident span count, a support measure. |
| `trace_status_code_shift` | Positive part of TV(operation,status) minus TV(operation), each distance between periods. TV is half the sum of absolute changes in category shares. Skip missing status. |

For a service with a CPU spike, print its socket count, CPU, latency
and workload in aligned bins, even if one metric is nearly constant.
Compare peers. A stable count followed by a step can be more informative
than the largest percentage change. For counts, try two-minute medians.

- Check for a flat three-bin reference and a sustained increase by at
  least three sockets and half the reference in four consecutive bins.
  Require the reference range to be within 20% of that increase.
- Check whether CPU exceeds twice its baseline in the first two bins.
  If CPU recovers within 1.5 times baseline for two bins while sockets
  remain elevated and median workload stays within 35% of reference,
  investigate a socket fault before attributing the episode to CPU alone.
  Verify the onset on the original clock. Report missing controls.
- If CPU stays above twice baseline to the right edge, recovery is unknown.
  Keep the same step test but require the socket increase to hold through
  the end. Use the smallest increase over the three-bin reference median.
  Check that the post-step range is within 25% of that gain and every
  workload bin stays within 35% of its positive reference median.
  For at least two other services with complete coverage, compute each
  post-step median minus the preceding three-bin median. An isolated gain
  reaches three times the largest peer increase (floor one socket).
  With that evidence, check for socket before CPU as a primary cause
  even if CPU has the larger relative jump. Check for independent signs
  of CPU saturation preceding the connection change. Keep both plausible
  causes when the clocks cannot resolve them. Skip this test across gaps.
- Consider normal connection pooling, scaling, retries and traffic shifts.
  A brief increase during slow requests can be secondary. A steady high
  count without a transition provides little evidence of a new fault.

### Restart and measurement coverage

With a memory and CPU rise, look for a process restart. Group initialization
messages and service-ready notices by owner. A cluster of startup mappings
or connection setup followed by readiness can reveal a new process.
Exclude those messages from failure counts. Look separately for actual OOM,
allocation failures, filesystem errors, disk stalls and evidence of restarts
on other hosts. A startup sequence alone cannot identify the cause.

On a regular one-second grid compare the last observed diskio sample,
the first sustained memory rise and the first startup message. Try a
minute before initialization to 15 seconds after. Check for at least
15 seconds of missing device readings after at least 54 observations
in the previous minute, while memory stays observed. Look for memory
at least 20% above a stable earlier minute for 15 seconds. Show the
order of changes and time to recovery. Never recode missing as zero.

Do not treat rising memory, CPU and connections **during initialization**
as independent evidence for the initiating fault. An old instance and a
replacement can contribute simultaneously. Check the earliest affected
service and whether the drop in device visibility or errors preceded
the resource rise. Keep storage as a competing hypothesis when there is
a selective interruption or other storage evidence. Check for collector
problems and prefer direct evidence when ranking alternatives.

### Device activity

When CPU and memory rise together, check local disk activity **before truncating**
the service or metric list. A pooled median can hide an onset when most
observations precede the change. For a rate such as `diskio`, compute
short time-bin medians across all reporting peers. Preserve missing bins.
For a quiet disk, flag two zero medians followed by two sustained positive
bins. Compare the smaller of these two levels with the largest observed
peer median in the four bins. Require at least two positive peers with
complete coverage and a ratio of at least ten for a strong contrast.
Report weak support if peers are unavailable. Inspect raw samples on the
original clock to refine onset and check persistence. Avoid division by
a zero baseline. Shared spikes can reflect common traffic. CPU and memory
can also rise during file activity. Check workload, logs and competing
resource evidence. A missing disk series cannot exclude a disk fault.

For an **already active** disk, compare the response shapes when memory
and disk activity rise together. A large I/O ratio may follow allocation
pressure. Compare aligned 30-second means around a suspected onset.
For each series use the median of the preceding three bins as a stable
positive baseline and the median of incident bins three to nine as the
later level. Express each change as a fraction of that series' later lift.

- Screen for memory at least 1.5 times baseline and I/O at least three
  times baseline. Require baseline range within 30% of the respective lift.
- An immediate memory fraction above 0.7 with a slow I/O ramp (first
  fraction between 0 and 0.3, then increasing) warrants checking memory.
  Seek a release below half the lift followed by a rebound above 0.8
  while disk activity stays elevated at the release (fraction ≥ 0.7).
- Check source smoothing, sampling intervals, CPU timing, demand, logs
  and independent I/O operations. Favor memory if jumps and releases
  precede sustained disk pressure without direct storage evidence.
  A rolling I/O rate can lag an actual disk fault. Preserve an alternative
  if the measurement clocks cannot resolve the order.

Keep individual replica evidence until checking
[replica_scope](../replica_scope/) for simultaneous shifts, including
services whose request latency remains low.
Before truncating the metric list, check sparse device telemetry for
[paired_activity](../paired_activity/). A short pulse can disappear in
full-window medians even when both adjacent controls are quiet.

For trace comparisons require at least five samples on both sides. Compute
the first three across services, then the available trace contrasts for
shortlisted alternatives and their neighbors. Aggregate counts and distributions
in the same scan. When raw spans are missing use the metric pass, checking
direct local pressure and any logs independently.

## Output and decision checks

Return `Features` with method `compact_evidence`, feature maps keyed by service,
and `evidence` containing the selected windows, contributing metrics, direction,
trace edges, supports and missing features. Never add heterogeneous raw columns.
Counts and degree describe context. A popular caller may slow because of many
requests to one slow endpoint. Compare the earliest sustained local resource
change, residual status change or self-time increase with the caller's inclusive
latency. Print the strongest local candidate and the most plausible propagation
alternative with their measurements. For ambiguous transport reasons inspect
[latency_shape](../latency_shape/) on matched operations.
