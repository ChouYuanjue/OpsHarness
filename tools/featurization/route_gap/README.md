# route_gap — compare external and internal latency changes

Use when access and method logs cover the same operations and a service
or its database could account for the slowdown. Prefer verified trace
pairs when available. Without request IDs, compare distributions and
keep uncertainty about the mapping.

## First log scan for intermittent stalls

If the active L1 has a **Paired log query pattern**, use its counts in
the first pass. Keep the route mapping and the two duration cutoffs.
Summarizing each half of the incident can hide short coverage changes.

Slide three-minute windows by one minute. For each matched operation in
the window with the most supported routes, print a line in the analysis
output using the zero-based start minute and integer counts.

`route_gap /path minute outer_n inner_n outer_1s inner_900ms bound`

Count external calls ≥1000 ms and internal calls ≥900 ms, then take
`bound = max(0, outer_1s - inner_900ms - max(0, outer_n - inner_n))`.
Check the unrelated route too. If fewer than two routes qualify, say
which check failed. A database can delay both measurements. Before
ranking it first, account for the extra external waits on multiple
routes using the coverage and retry checks below.

## First distinguish the shapes

Compare both streams **before filtering** to a single container. In
each rolling window show outer_n, inner_n and the change in the fraction
reaching one second outside minus the change inside (excess_pp). Include
the control and any failed mappings. Avoid printing raw messages.

Within each operation count fast calls taking at most twice the quiet
P90 of that stream. If at least 10% stay fast on both sides alongside
many severe stalls, check the intermittent branch first. A peak at a
round duration can reflect retry timers. A fixed delay usually shifts
the lower tail too. With corroborated retries or throughput collapse,
consider loss before fixed delay. Check queueing and resource pressure.

## Procedure

1. Within the requested interval, select a stable reference and a sustained
   change. For minute data try three minutes on each side. Group successful
   access logs by gateway, method and route, and internal logs by service
   and method. Convert each duration to milliseconds. Exclude failed calls
   from timing comparisons and report changes in failures separately.
2. Check for plausible one-to-one route and method correspondence using
   names, timing, operation semantics and volume. Require at least 30
   observations on each side in each stream. Keep pairs when the outer
   count differs from the inner by at most 10% of the inner count in both
   periods. Exclude composite requests, fan-out, retries and ambiguous joins.
3. For each pair subtract the reference median from the incident median
   separately in the outer and inner logs. Compute the extra boundary
   time as the outer increase minus the inner increase. Seek two routes
   going to the same service with inner increase and extra time each at
   least 20 ms. Check that the range of extra times is within 20% of
   their median. Verify an unrelated route at the same gateway changes
   by at most 10% of that median in absolute value.
4. If both layers slow down and unrelated routes stay stable, inspect
   the common service boundary first. A database-only delay can explain
   internal wait but leaves the shared extra time unexplained. Check
   direct database health, local resource spikes, gateway queuing and
   the order of connection changes. Compare distribution tails to avoid
   attributing a variable backlog to a fixed delay. Keep alternatives if
   there is no clear mapping or if another route contradicts the pattern.

## Intermittent stalls and possible loss

If slow and fast calls coexist, a median can change abruptly as the
slow share crosses half. Keep the route mapping and peer check above.
Compare two disjoint three-minute intervals. Start with a verified
quiet baseline. If logs stop during the incident, look for a covered
part of the same episode. Do not fill missing minutes with zeros.

- For each route and method keep at least 100 observations per period
  with at least five per minute and counts within 5% of the inner count.
  Compute shares at or above 100 ms and 1 s. Prefer exact request
  matches when available. Report failure and missing rates separately.
- For endpoints usually fast (at most 5% reach 100 ms), look for
  20–90% reaching 100 ms in both streams during impact. Check whether
  the increase in the 1 s share outside exceeds the increase inside
  by at least 3 percentage points on two routes to the same service.
  Verify an unrelated route through the same gateway stays below or at
  5% and 1% for the two thresholds respectively in both periods.
- Allow for modest overhead and unmatched access calls. Count outer_1s
  (at least one second outside) and inner_900ms (at least 900 ms inside)
  per operation. Compute
  `max(0, outer_1s - inner_900ms - max(0, outer_n - inner_n))`.
  A positive result counts the minimum number of long external calls
  with over 100 ms outside the method, assuming maximal one-to-one
  correspondence. Even the most favorable pairing uses up all long
  internal calls and any surplus external calls. Seek at least 3% of
  the larger sample on two routes. Reject this argument if retries,
  sampling, clock skew or boundary crossings invalidate the assumption.
- This supports checking the common service boundary before a database-only explanation.
  Check that local resource spikes or a gateway queue did not lead.
  Consider loss when retries or throughput collapse accompany the
  scattered waits. A later database timeout alone is weak evidence
  for a database-only fault. A small latency overhead can move calls
  over a threshold. Check the distribution near it, timing, selection
  bias and direct dependency signals. Keep the alternatives when unsure.

## Output

Return `Features` by service with the number of supporting routes and
median extra time. Include counts, both shifts, time bounds, route
mapping, control change and counterexamples in `evidence`. Differences
of medians do not measure an individual network round trip. Use raw
events to refine onset independently of the comparison window.
