# endpoint_contrast — test which side of a call shares an added delay

A slow database operation can be observed inside an application process.
Record its span owner and the inferred destination separately. An operation name
alone cannot locate the fault. Trace other calls that share just one endpoint.

## Procedure

1. Use the observed onset, one stable control and two incident slices as
   in [latency_shape](../latency_shape/). Stream just the necessary columns.
   Link unique parent and child IDs within each trace as in
   [boundary_wait](../boundary_wait/). Require one direct child and different
   services. Skip reversed starts, incomplete calls and negative gaps. Use
   one composite-key join across the selected time range. Keep all services
   through this join so that unrelated destinations remain visible.
2. For each sender, receiver and operation pair, compare the parent duration
   minus child duration with its control. Check the matched child duration
   separately. By default require 50 pairs per slice and a raised gap floor
   in both slices. Retain a shift when the two positive median gap increases
   differ by at most a factor of 1.5 and the absolute median child change is
   at most a quarter of the gap increase in each slice. If the child itself
   is slow, follow its execution path instead.
3. Take the median of the two increases and then the median over operations
   on each directed service pair. Find peers with positive increases within
   a factor of 1.5 of each other.
   - A sender with **two or more distinct receivers** sharing the added wait
     supports the sender side. Check whether a slow database call recorded
     there has the same added time as calls to unrelated services. If so,
     favor the common endpoint over a database-only explanation unless
     independent database evidence contradicts it.
   - A receiver with **two or more distinct senders** sharing the wait
     supports the receiver side. Check unaffected destinations of those
     senders and the receiver's own resource signals.
4. Count distinct services after alias resolution. Repeated operations on
   one peer, nested spans and replicas behind one service are dependent.
   If both directions qualify, consider a shared network path or host.
   With one edge, missing links or conflicting directions, report an
   inconclusive contrast and retain plausible alternatives. Check direct
   local pressure, errors and transport evidence separately.
   For a fixed delay with only one destination or **zero pairs**,
   check [finish_alignment](../finish_alignment/) before attribution.
   Use entry spans saved before the join and independent gateway
   completion times. An empty pair table provides no evidence of which
   side waited. If access times are unavailable, keep that uncertainty.

## When the wait is intermittent

A destination with a quiet median and P90 can still have sporadic delays.
Use this branch on **the same pairs** as the floor check, keeping operation
and direction separate. Use longer intervals if needed for sample support.

1. Require 100 pairs per slice by default. Use four minutes per slice when
   available within the measured event. Compute a gap threshold equal to the
   larger of the control P99 and five times its median. Require a positive
   threshold. Set the child ceiling to the larger of its control P99 and
   twice its median.
2. For each slice compute the stall fraction among all valid pairs. Count a
   stall only when the gap exceeds the threshold and child execution stays
   at or below the ceiling. Require at least five stalls per incident slice,
   an increase of at least three percentage points and at least three times
   the control fraction. Check that gap P99 exceeds twice the threshold
   in both slices. If over 40% of calls qualify, revisit a broad delay.
3. Use the median event fraction minus the control fraction in place of
   median duration shift in the peer comparison above. Report fractions
   and counts separately from floor changes. Check for several unrelated
   destinations of the sender showing comparable excess fractions.
   Reverse the grouping as well. Compare independent callers reaching
   the same receiver with quiet child durations, then check their
   other destinations. Keep a receiver with no visible outgoing
   service pairs in contention. A database client operation observed
   inside the common service may be another instance of the same problem.
   One qualifying edge is insufficient. Retain other signals if coverage
   is sparse. Corroborate timing and exclude resource pressure and retries
   before inferring a specific cause.

## Output

Return `Features` with method `endpoint_contrast` and per-service
`incoming_peer_count` and `outgoing_peer_count` for supported comparisons.
In `evidence` include the observed owner, inferred remote, peer names,
sample counts, changes in gap and child medians, missing controls and any
counterexamples. Show one row per relevant peer in command output. These
counts aid localization and cannot identify a transport subtype.
