# boundary_wait — locate excess time between a caller and one callee

Use when several callers slow down together, especially with coarse span clocks
or missing operation names. A long parent can be mostly waiting for a remote
endpoint. Compare the unexplained part of that time across receiving replicas,
and compare each receiver's inbound and outbound waits. This gives a location
to investigate. It cannot distinguish a transport fault from queueing by itself.

## Input and scope

Use the symptom interval in `AnomalyTime`, a stable control interval, and spans
with service, trace_id, span_id, parent_id, start and duration. Confirm the
duration convention is shared. Read identifiers as strings. Keep a narrow
window including a small margin for crossing spans within the permitted data.
Retain only these columns. If a daily file is large, stream a time filter first,
then join the selected rows. Keep only one large scan active. If necessary sample **whole traces** by a stable
hash of trace_id shared across chunks. Never sample individual rows or join
within unrelated chunks. Report sampled support.

For large files plan **one pass**. Use the symptom series to select both
event and quiet bins inside the query. Project the identifying columns, time
and duration. After linking, compute direction, count, mean gap, child median,
gap quantiles and first supported rise per edge in the same process. Use
the resulting table to inspect onset and alternative endpoints without
re-reading the entire day. If the left boundary is already affected, use
in-window recovery or unaffected peers. Never extend the query to find a
pre-event baseline without authorization.

With no operation names, retain the **maximum** individual gap as well
as P90 per receiver and minute. If service success stays high and
resource levels lack a bounded change, check [synchronous_waits](../synchronous_waits/)
before scanning. Keep caller, trace ID, both start times and durations
so this comparison can use the same join.

For named RPCs include gap P99 and stall fraction **in this same pass**.
Before selecting a database seen only through one application's spans,
check [endpoint_contrast](../endpoint_contrast/) across different peers.
Occasional waits can be invisible at P90. Count long gaps paired with
normal child durations per peer and slice. Retain all destinations
through the join. If support is low, narrow the time range to the
comparison periods and use all matching traces before subsampling.

## Procedure

1. Remove exact duplicates. Reject ambiguous IDs and broken relationships.
   Join a child's (trace_id, parent_id) to the parent's (trace_id, span_id).
   Use one many-to-one join on both keys together. For example, project
   the parent columns without its own parent ID, rename its span ID to
   parent ID, then merge on both shared keys. Use only `on` in this
   form. With different key names specify left_on and right_on alone.
   Joining on trace_id first can exhaust memory.
   Require a unique direct child, counted before filtering out local children.
   Ignore fan-out, same-component calls, inverted starts, and cases with child
   duration greater than parent duration. Reject truncated traces near window
   edges. Keep matched RPC operations separate where available. If paired spans
   are unavailable use another source.
2. For a valid call from A to B, gap = duration(A) − duration(B). Record it
   once at B as incoming and at A as outgoing for comparison. Group by minute
   of parent start, or another bin wide enough for the clocks. Keep counts,
   mean gap, mean child duration, P25, median, P90 and gap fraction.
   A small fraction points to slow execution in the child. A large gap with
   unchanged child time supports a boundary delay. Never convert start-clock
   precision into a duration multiplier.

   **Delay versus packet loss on spans without operation names.** Use
   the quantiles of individual incoming gaps grouped by receiver and
   minute of the parent. Do not average quantiles from different chunks.
   Inspect the sibling replica in the same table. For each receiver:

   - Require at least 20 pairs per minute, with three reference minutes
     before the episode. Use the reference median of each statistic,
     floored at one duration unit. Exclude controls with a P90 spike
     reaching 10 times reference P90. Keep actual support when traffic
     falls. Never treat an empty minute as a fast minute.
   - Screen for P90 at least 10 times reference. A broad delay is
     supported when median also reaches 10 times reference median,
     P25 is at least half the median and P90 minus P25 is less than
     the median. Require two consecutive such minutes. Check recovery
     and whether comparable peers stay normal.
   - For a mixed fast and slow population, look for median within
     twice reference and P90 minus P25 at least three times the larger
     of median and one unit, twice in a row. Check subsequent minutes
     before inferring loss. The entry minute can be mixed before a
     sustained broad delay. Prioritize a verified raised floor over
     a transient tail, especially when raw spans pool unrelated work.
     Compare queueing, retries, drops and local resource pressure.

3. Require at least five pairs per compared bin and direction. For each B,
   compare incoming mean with its own reference, its outgoing mean with its
   own reference, and the median of comparable receiving peers with theirs.
   Use unaffected bins first. When a burst starts near the left edge, use
   recovery bins if visible. A full-window median is suitable only with a
   stable majority. Require at least five valid reference bins. Keep a missing
   peer or direction unknown. Do not fill it with zero.
4. Let x, y and z be those three increases, and d the baseline incoming MAD.
   Require x > max(reference incoming mean, 3 × 1.4826 × d) and
   x > 2 × max(0, y, z). For each pair of consecutive qualifying bins, take
   the smaller of their x − max(0, y, z). The maximum such value is
   `gap_excess`. The defaults screen isolated spikes and shared slowdowns.
   With too few observations, surface raw evidence and abstain from scoring.
5. Check alignment with user impact, including recovery. Restrict comparison
   to one symptom episode at a time. If several replicas move together, the
   sibling contrast loses power. Compare the whole service to its own quiet
   bins by operation, including child duration and request volume. Look
   for independent callers with the same target. Keep a service-wide
   candidate when the evidence spans replicas. Do not assign a random
   replica or discard a shared shift because the peer score is small.
6. If only outgoing wait
   grows, follow that edge. If one receiver stands out, test its resource and
   connection signals. Compare absolute and relative delays, workload and
   sample sizes before interpreting a small difference. Do not count the same
   call at both ends as two independent votes.

## Output

Return the category's `Features` dict with method `boundary_wait`,
`features.gap_excess` keyed by receiving component in source duration units,
and `evidence` containing the winning interval, counts, baseline, incoming,
outgoing, peers, child-time change, coverage and exclusions. Emit a compact
table of the leading receivers and one competing explanation. If evidence
is inconclusive, leave the score map empty and state the missing comparison.
