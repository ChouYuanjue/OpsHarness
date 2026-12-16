# synchronous_waits — find brief delays shared by independent callers

Use when service success and ordinary calls look healthy but the reason
is unclear. Large standing differences in disk use, CPU or memory between
machines can distract from a short event. Compare each to its own history.

For a nearly full filesystem, separately check both reported and
reconstructed used percentages on the same mount. A standing warning
can have all readings between 95 and 100 percent with a combined
range of at most one point and total space varying by at most 1%.
Require five observations of each series spanning ten minutes, with
no gaps over six minutes including window edges. Without a pressure
transition, look for new allocation failures or a matching demand
change before relating the warning to this incident. A persistently
full filesystem may still cause new failures when writes resume.

## Collect once

Use [boundary_wait](../boundary_wait/) to pair a parent with one direct
child on another component. Keep trace IDs, caller, receiver, both starts
and durations. Exclude fan-out before dropping local calls. Verify units.
For second-resolution starts and millisecond durations, allow for the
last possible start in each second. Require both calls to finish inside
the window even with this allowance. Never pair across traces.

## Are the longest waits repeatable?

1. For each receiver, by minute of parent start, compute count, P90
   and maximum of parent minus child duration in milliseconds. Leave
   out the first and last minutes. Use five initial quiet minutes with
   at least 20 pairs each. Let B be the largest control maximum and Q
   the 90th percentile of control P90 values, each at least 1 ms.
2. Find isolated minutes with maximum gap at least max(500 ms, 4 × B).
   Require the adjacent maxima below that cutoff. All three minutes
   must have at least 20 pairs each and P90 at most twice Q. If the
   bulk also shifts, investigate a sustained delay separately.
3. Inspect the individual extremes in those minutes. Require each gap
   to exceed half the parent duration. The child should start later by
   at most the gap plus one clock tick. Retain callers with at least
   ten ordinary pairs (gap at most Q) to that receiver in that minute.
4. In each minute try two-second windows starting at each extreme.
   Exclude shared traces from the group. Keep the first group with at
   least two different callers. Seek two or more separate minutes with
   at least two of the same callers. Require distinct traces throughout.

## Compare causes

Print one row per group with time span, independent callers, number
of traces, control counts, gap fractions and measured baselines. Check
caller traffic, receiver queueing, process pauses, retries and siblings.
Repeated late starts with quiet bulk and peers can support network
latency even at full success. Contrast with resource pressure in the
same interval. Gaps include scheduling and queuing. A few long spans
alone cannot prove a packet fault, affected host or exact start.
If controls fail, retain uncertainty and any separate resource evidence.

Return `Features` with `synchronous_bursts` by receiver and the groups,
control counts, timing tolerance and competing explanations in `evidence`.
