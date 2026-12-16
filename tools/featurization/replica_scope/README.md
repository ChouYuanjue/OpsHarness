# replica_scope — distinguish a service-wide memory event from a single restart

Replication can hide a fault from service-level latency. A brief fall in
memory at a restart and a sustained rise in working set describe different
events. Check both across the full pod inventory before choosing one.

## Procedure

1. Resolve logical services, pods and host placement from the declared
   inventory. Count each replica once, including a failover replica when
   explicitly associated. Preserve distinct pod identities. Keep unknown
   placement unknown. Avoid guessing aliases by stripping final digits.
2. In a single metric pass, keep working set, RSS, usage, limit, major
   page faults, restart or process start time for every pod where available.
   Preserve direction. Align working set on the native sampling grid.
   Compare two consecutive readings against the preceding three to five
   valid readings. Require a positive baseline median m, a previous reading
   below or equal to the threshold, and both new readings above
   m + max(0.5 × m, 5 × 1.4826 × MAD). Reject gaps or duplicate samples
   in the comparison. Confirm the absolute increase and persistence.
3. Group the first rises by service within one sampling interval. Print
   support against the **declared** replica count. Mark broad changes at
   three or more pods and at least 75% support. Show partial coverage
   explicitly. If only one pod changes, keep that pod as a candidate.
   Missing pods are unknown. Check whether unrelated services on the
   same host changed too. Cache, RSS and usage can overlap, so avoid
   counting them as independent replicas.
4. Check for a reset in uptime or a new process start. A falling working
   set with a changed start time supports a restart. Look for pressure
   immediately before that restart. A synchronized positive jump across
   all replicas with stable start times, reclaim or page-fault activity
   supports service-level memory pressure even with little latency change.
   Check for an ordinary rollout or a workload surge as alternatives.
5. If a broad memory event and an isolated restart occur in separate
   intervals, compare both with the requested symptom. When the query is
   open-ended and both have direct support, preserve both candidates.
   Prefer the scope explained by independent replica evidence over an
   isolated downstream symptom. For multiple faults retain separate times.

## Is it resident memory or file cache?

Use this independent check alongside the broad working-set scan.
Keep the same placement and unchanged process start across five
preceding minutes and two event minutes. Ignore duplicate, missing,
negative or nonfinite readings. A change in process start needs
separate restart analysis.

1. Convert `container_memory_rss` bytes to MiB by dividing by 1024².
   Compare with `container_memory_working_set_MB` and
   `container_memory_usage_MB`. Require a positive
   `container_spec_memory_limit_MB` with full range within 1% of its
   preceding median L. Reject readings more than 1% above their limit.
2. For each of the three series take the larger of the previous
   sample and the preceding five-minute median. Compute the P90 of
   absolute adjacent differences in those five minutes. Require **both**
   new samples to exceed the baseline by at least the larger of 10%
   of L and three times that P90. Keep the smaller of the two gains
   on each series. Require RSS gain at least half the total gain.
   Report all three as percentage points of L. Cache eviction can make
   the RSS gain larger than total growth. These are dependent signals.
3. Group the qualifying pods as in step 3 above. Report the number
   meeting this stronger test separately from working-set support.
   Check other services on the same hosts. Look for a previously flat
   memory failure counter increasing twice without a reset. Check
   whether RSS and working set both return to within five points
   above their baselines for two minutes before a restart, missing
   sample or limit change. Leave an unobserved recovery unknown.
4. Compare with rollout, traffic growth, storage I/O and competing
   failures. A confirmed multi-pod event with stable processes merits
   its own candidate even if a later isolated restart is clearer in
   latency. Preserve distinct events and rank by the requested scope
   and corroboration. Do not automatically replace an existing cause.

## When an incident is already active at the left boundary

The first observation can show an ongoing event with unknown onset.
Do not assign the query start by default. Check for a later, independently
supported transition across replicas. Keep the boundary event when it
explains the requested symptom or when multiple faults are reported.

For interval CPU throttling, look for three quiet samples at zero followed
by a positive value. Screen for two of the next three samples, including
that first one, being positive with an intervening or subsequent zero.
Use complete bins. Verify the measurement is an interval value. Convert
cumulative counters to increments first and check resets. Group onsets as
above and report the earliest affected bin, peer count and actual hosts.

Use broad changes to identify time and scope. Throttling can accompany
read or write activity, memory pressure or a demand surge. Check storage
activity, memory failures, CPU and request volume separately. Compare
other services on the same nodes. A new, corroborated event with full
replica coverage may better explain an unspecified incident than an
unrelated slow endpoint already recovering at the start. Check the
profile for the logical service name and keep a pod name for isolated
faults.

## Output

Return `Features` with method `replica_scope`, `affected_pods` and
`inventory_fraction` keyed by logical service. In `evidence` include the
interval, affected pod names, their baseline and event levels, actual
placement, nearby services, missing observations and restart checks.
