# resource_plateau — test local resource pressure against a transport explanation

A client observes its own scheduling pauses as well as remote waiting time.
When other clients reach the same destination normally, investigate what
changed at the sender. Keep a resource explanation open even if the client
latency looks like a fixed delay.

For stalls confined to one process use [process_phase](../process_phase/)
to check periodic timing in the trace. For a CPU comparison show the
per-entity and per-metric before, during and recovery levels. Sorting
mixed metrics by the highest raw value favors idle percentages and
hides bursts in less active hosts.

## Host CPU with quiet service KPIs

Check the middle of the window. Ranking by the difference between the
first and last blocks misses changes that recover. On a regular minute
grid run the plateau check below on total utilization and user CPU time
expressed as a percentage. For a conservative screen, require complete
coverage, the same start and end, and lifts of at least ten percentage
points in both. Compare the median one-minute load during the event to
the preceding three observations. A rise of at least one unit and at
least twofold supports additional runnable or blocked work. Check I/O
wait, requests, peers and CPU usage by container on the same host.

If another host has new disk activity, compare both intervals before
selecting CPU. Use `rank_candidates/storage_contrast` to check the queue,
peer I/O wait changes and recovery. Mark CPU recovery unknown at the
window edge. Do not splice later CPU activity onto an earlier I/O burst.

A level held across several consecutive minutes with a clear return
supports **sustained load** more than an isolated spike. Compare it with
a transient peak on an otherwise quiet host. Check the aggregation
interval before inferring duration from a single point. If a container
accounts for the change, investigate it directly. Otherwise retain the
host and consider background jobs. Do not require a visible service
outage when the question leaves the symptom open.

## Procedure

1. Use a measured symptom interval, such as sustained stalls on a particular
   call and their recovery. Within the query examine relevant process,
   container and host resources separately. Establish placement from
   telemetry or inventory. Similar names or timing alone cannot establish
   a host mapping.
2. Compare like units on the original sampling grid. For CPU check usage,
   user time, throttling and the busy fraction derived from idle percentage
   (100 minus idle). Do not treat a sparse utilization series as evidence
   of normal CPU. Convert a cumulative counter to a rate after handling
   resets. Keep derived and original forms of one measurement together.
3. For a transient episode with mostly quiet samples, use the per-series
   median m and median absolute deviation d. Find runs above
   m + max(0.5 × m, 3.5 × 1.4826 × d) with at least three observations,
   no gap over 2.5 median sampling intervals and a meaningful absolute
   change. Inspect the raw values and precision when m is near zero.
4. Compare the run median to the medians of up to five adjacent samples on
   each side, requiring at least three on each side. Discard a run separated
   from a flank by more than 2.5 intervals. Let lift be the run median
   minus the larger flank median. Require positive lift. Check whether the
   run's range and the difference between flank medians are each at most
   35% of lift. This screens for a sustained level that returns to normal.
   For incomplete flanks, use peer evidence and mark recovery unknown.
5. Check actual overlap and whether the first and last elevated points
   each lie within two sampling intervals of the matching symptom boundary.
   Report offsets and late signals explicitly. Compare workload with peers.
   Rising CPU while completed calls fall, together with a time-aligned plateau
   and no independent link evidence, strengthens a CPU explanation. Check
   for demand surges, retries, unrelated concurrent work and throttling.
   Direct transport evidence or a clean raised floor with quiet resources
   can favor a network cause. A timing match on an unlinked host alone
   cannot select the component. Preserve competing supported reasons.

## Output

Return `Features` with method `resource_plateau` and per-component:metric
`plateau_lift` in source units and `aligned_samples` for matching observations.
Include cadence, support, flank and event levels, peer comparisons, alignment,
resource scope and competing evidence in `evidence`. Print a compact table.
Leave unsupported features absent. Compare raw magnitudes only within one
metric family.
