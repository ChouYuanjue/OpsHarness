# symptom_episodes — separate competing service latency bursts

Use when service-level request latencies show several possible incident
times. An intermittent stall on one link can exceed every individual call
in the incident that affected most users. Compare the episodes before
ranking components within them.

## Procedure

1. Use one latency series per distinct serving endpoint at a common cadence.
   Pool replicas with request weights when aggregating means. Preserve
   missing bins and zero traffic as unknown. Never average percentiles.
   For each service with at least six valid observations and 60% coverage,
   take median m and median absolute deviation d over the window, provided
   a stable majority is visible. Require m > 0. Otherwise use a verified
   quiet reference or switch to other symptom signals.
2. Mark bins where latency exceeds m + max(m, 4 × 1.4826 × d). Require
   at least two consecutive marked bins on the **same** series. Split
   the union of supported bins into contiguous ranges. The defaults target
   sustained bursts. Keep short error spikes for separate inspection.
3. Each supported service-bin contributes min(3, log2(latency / m)).
   Sum within each range. Capping limits the influence of a single long
   call. Show start, recovery, service count, total and changes in request
   count and success. Check for a traffic mix change or sparse bins.
4. Select the best supported episode consistent with the requested symptom.
   For multiple faults retain distinct explanations and check resource and
   log evidence for events without latency impact. With no supported episode
   continue using available signals. A service count cannot prove causality.

## Check coverage before comparing episode scores

The latency sum above depends on which requests are still recorded.
Compare per-service counts during each episode with their prior levels.
Keep missing bins distinct from measured zeros. When most traffic
vanishes, even a severe interruption may leave only a few timed responses.
Do not rank two episodes by latency sum alone if coverage differs.
For sparse completions check adjacent counts and weighted durations,
the return of normal volume, independent error signals, and how many
services lost traffic. Check sampling and workload changes. Preserve
earlier resource explanations with their own controls. A later trickle
of slow completions may follow the start of the interruption.

## Independent resource episodes

When the question leaves the symptom open, check the full interval for
a reversible node allocation. Compare **free memory** and **used memory**
on the same host, in the same units. Preserve the original sample clocks.
Use these screens on minute data.

- Take three stable free readings with range at most 10% of their median.
  Look for at least three consecutive readings at least 25% below this
  reference, followed by two observations back within 10%. Bracket the
  onset between the last normal and the first low reading.
- Used memory may be sampled much less often. Find the closest actual
  samples on both sides within six minutes and at least one inside.
  At each inside observation compare the gain in used to the contemporaneous
  decline in free since the prior used reading. Require agreement within
  20% of the decline, and a return to within 20% of the median gain.
  Do not interpolate missing values. These counters may be complementary.
- Check cache growth, container working sets, workload and peers. If
  an isolated allocation has recovered before a separate service slowdown,
  keep their times and causes distinct. With no specified symptom, compare
  direct resource evidence to the specificity of evidence for the later
  cause. When multiple candidates are requested, retain a well supported
  separate episode before listing minor variants of one uncertain cause.

## Compare explanations

For one failure, list each episode's first direct change, corroborating
symptom and best counterexample. Compare the requested fields only when
checking for duplicate hypotheses. For example, if time and reason are
asked, several replicas of one saturated service may all imply the same
answer. Check for a distinct interval of retransmissions with receive
errors and a matching slowdown. Compare control hosts and timing using
`featurization/datagram_errors`. Each explanation needs its own evidence.
Do not merge separate failures on the basis of identical requested fields.

## Output

Return `AnomalyTime` with method `symptom_episodes`, chronological
`time_ranges`, a `primary_range` for the chosen episode and `evidence`
containing the comparisons. Use exclusive end times. Refine boundaries
from finer observations where available, checking whether bins are stamped
at the beginning or end. Compare local execution and edge waits inside the
same range and against quiet traffic. Keep other bursts out of the control.
