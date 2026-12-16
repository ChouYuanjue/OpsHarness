# operation_onset — locate a persistent change in the slow request fraction

Use when a short resource spike near the window edge competes with a
later slowdown, or aggregate timings obscure a change on one operation.
Measure the first supported transition per operation on the suspect
service in the same trace pass as the endpoint comparison.

1. Check the clock and duration units. Use positive finite durations
   for completed calls entirely inside the window. Keep trace and span
   IDs as strings. Drop duplicated (trace, span) identities. Within a
   trace and one operation keep the longest call, earliest on ties. This
   counts affected requests. Preserve the full links for attribution.
2. Starting at the query boundary use complete one-minute bins by call
   start. For each possible change, compare six earlier minutes to the
   next four. For the control only use calls completed before the change.
   Require at least 24 such calls across five or six populated minutes
   including the last one. Skip controls near the clock resolution.
3. Mark calls longer than twice the control P99 as slow. Require at least
   two slow calls and at least 10% slow in a supported minute. Require
   no supported control minute and at least three supported minutes out
   of four, including the first. Treat missing bins as unconfirmed.
   Rank by supported minutes, median affected fraction, slow count and
   then earlier start. Show slow and total counts for all ten minutes.
   Refine the onset against the original start times and check recovery.
4. A short-lived spike that was already active at the left edge needs
   independent onset evidence. Keep it as an alternative if warranted.
   Compare the affected operation with its own traffic, success rates,
   child spans and the resource episode. Check if dependent calls
   inherit the increase. A span that names a remote operation identifies
   the observer and a possible destination. A time change alone does
   not localize the fault or identify its mechanism.
5. If these endpoints compete, use
   [endpoint_contrast](../../featurization/endpoint_contrast/) on
   the full links saved in step 1. Show the same-operation gap_p50,
   child_p50 and gap_p99 by distinct receiver in the control and
   two impact slices. Compare any shared increase to the initial
   operation's increase before attributing it to one destination.
   With a fixed delay but too few peers, preserve entry span finishes
   for [finish_alignment](../../featurization/finish_alignment/).

Return `AnomalyTime` with method `operation_onset`, `time_ranges`,
`primary_range` and `evidence` for the operation, counts, clock and
controls. Use exclusive ends and mark an unobserved recovery. Without
a supported onset return empty ranges and a null primary range.
