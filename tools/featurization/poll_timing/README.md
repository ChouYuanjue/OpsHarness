# poll_timing — localize a change in collection time

For a shared stall with several possible hosts, compare raw collection
times across hosts during the impact and an unaffected period. Use only
the requested time range. This check requires actual collection times.
Skip timestamps rounded to reporting buckets, interpolated data, and
metrics without stable cadence.

## Status during business impact

When an availability probe is present, keep its raw values and clocks
for the same pass. For minute-level application data use the following
screen before comparing individual hosts.

- Select an impact interval from business evidence alone. Check for
  two consecutive minutes on the same series with `avg_time` high or
  `succee_rate` low by at least three times the larger of 1.4826 MAD
  and 2% of the reference median. Use positive request volume and a
  quiet in-window reference. An in-window median needs a stable majority
  and ten valid samples. With multiple bursts, compare each separately.
- For ICMP_ping or Agent_ping, require at least five earlier observed
  minutes all at 1, using at most 15 minutes and excluding the immediately
  previous minute. Look for a new observed zero during the event or
  in that previous minute. Preserve fractional ping averages in [0,1].
  Report the failure share (mean of one minus the observed values)
  during impact, adding the previous minute only for an explicit zero.
  Never count missing samples as failed probes.
- Compare hosts and check recovery. Two probes on one host can share
  a deadline failure. Use the stronger observation once. When checking
  a database availability flag require binary readings and independent
  failed calls to that database. A negative screen never rules out a
  component. Check actual collection shifts and other paths below.

## Procedure

1. Convert the original timestamps to seconds. Group by host and metric,
   separating instances if possible. Start with one observation per minute.
   Sort each series. Reject duplicates. For a candidate run every adjacent
   interval must be 45 to 75 seconds. Skip missing or irregular runs.
2. For the i-th sample compute `r[i] = t[i] - 60*i`. This works across
   minute boundaries. Compare each series with its own schedule. Use
   the median of three preceding residuals with range at most one second.
   Look for at least three consecutive polls two to ten seconds later than
   that reference with range at most two seconds, followed by recovery
   within one second of reference for two polls. Print the original times
   of the last normal, first shifted and first recovered observations.
   Use a variable run length. For example, five late polls need ten
   samples including controls. Scan until the run ends before checking
   recovery. A fixed eight-sample window would miss the longer run.

   ```text
   for each candidate i with three stable observations immediately before i
       base = median(r[i-3:i])
       j = i
       while j < n and 2 <= r[j] - base <= 10
           j = j + 1
       if j-i < 3 or j+2 > n, skip
       check range(r[i:j]) <= 2 and both r[j:j+2] within one second of base
       check that all intervals in t[i-3:j+2] have the expected cadence
   ```

3. Group shifts starting within 60 seconds and recovering within 60 seconds
   of the first series' recovery. Seek five distinct metric names from at
   least three families on one host. Do not let multiple devices or one
   composite metric inflate the support. Keep other hosts with at least
   five regularly sampled metrics spanning the change as controls. Require
   at least two peers and support at least three times the largest peer
   count with a similar onset (floor one).
4. Check the timing against service throughput, call duration, queues or
   local pressure. A localized shift aligned with customer impact supports
   investigating that host before its waiting callers. An onset lies in
   an interval. Refine it with the first sustained application change.
   Changes shared by hosts can indicate collector congestion or clock
   adjustments. Inspect for missed samples, agent restarts and CPU stalls.
   These polls may share a collector and are not independent measurements.
   Timing alone cannot distinguish delay, loss and local contention.

## If the question asks for time only

Check the raw timestamps even if the component is unknown. Compare the
first shifted poll and recovery with an independent episode of sustained
application slowdown and lost throughput (see `flow_onset`). A first slow
call shown by a particular endpoint may lag the start of impairment.

- For one-minute polls, look for a unique supported host shift beginning
  at most one interval before the first fully affected application bin,
  and recovering within one interval of application recovery.
- Inspect the last normal poll and first shifted poll on the original
  clock. If the business impact and host evidence agree, use the first
  corroborated deterioration as an onset estimate. Report the bounds in
  the evidence. A poll marks an observation, not the exact start of a fault.
- Prefer finer direct evidence where available. Do not move the estimate
  back by a constant or use a later threshold crossing for greater apparent
  precision. If timing is ambiguous, keep distinct supported alternatives.

## Competing explanations

An ICMP probe with a short deadline may report failure during a delay.
A client timeout at its configured deadline is also ambiguous. If
multiple kinds of **successful** host polls show a consistent extra wait
throughout a shared application stall and recover together, consider a
broad delay ahead of packet loss. Check independent drops or retries,
ordinary fast calls interspersed with stalls, and whether other agents
on the same collector are affected. Keep alternatives for unresolved
hosts. Missing polls cannot be used as observations of a constant shift.

## An intermittent alternative

If the stall coincides with **irregular** slow calls and no stable
displacement, look for staggered late polls across one host. Check only
metrics with a single timestamp in every minute, without missing or
duplicate samples. This secondary check can miss a run crossing a minute
boundary. Use the original clock for the main check above.

- Try six reference minutes, six minutes of possible impact and three
  minutes of recovery. Use each metric's median second in the reference.
  Require reference range at most one second and every recovery observation
  within one second of the reference. Require at least ten eligible metrics
  on the candidate and two or more other hosts.
- Count metrics with any poll at least two seconds late. Look for at
  least six affected metrics across three families and three minutes,
  with at most half the polls late among affected metrics. Require
  at least triple the highest peer count. Inspect the strongest interval
  against application impact. Window placement does not date the fault.
- Compare send queue changes with **both** inbound and outbound traffic
  on that host, plus retransmissions or fast calls mixed with timeouts.
  A smaller queue on a host with dispersed slow polls can be more useful
  for localization than the largest backlog on a waiting client. Rule out
  collector jitter and independent resource pressure. Use independent
  evidence to rank causes. An intermittent offset alone cannot prove loss.

## Output

Return `Features` keyed by component with support count, median displacement
in seconds and peer maximum. Include the interval, contributing metric names,
coverage, recovery and independent checks in `evidence`. Keep inconclusive
hosts unknown. No change in sampling times does not exclude a fault.
