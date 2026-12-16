# replica_interruption — check a local traffic gap against peer connections

Use when one replica loses connections while another stays active.
Look for a temporary interruption even when aggregate success is high.
Separate the evidence for **where and when** from the network subtype.

## Locate the interruption

1. Compare replicas with the same role. On Bank, strip only the trailing
   numeric index. Count all log rows in `log_service.csv` by component
   and minute before searching for errors. These counts measure recorded
   activity, not unique requests. Do not mix in a second copy or use an
   external anomaly report. Use a trace if already available as an
   additional activity series, keeping the two series separate.
2. Use up to 15 preceding in-window minutes. Require five observations,
   median at least 20 and first quartile at least half the median. Look
   for a fall from at least half to below half. Allow one transition
   minute. Seek three consecutive minutes or more with at most a tenth
   of ordinary volume. A minute with no rows can count as silence only
   when a comparable peer keeps logging. If collection stops across
   peers, the interval is unknown.
3. Require recovery to at least half the reference within the window.
   Allow a partial recovery lasting at most the length of the quiet run.
   Keep the first drop, the quiet interval and the return separate.
   Refine onset with the final normal activity, traffic and error times.

## Check the direction independently

For a single total connection gauge per host (Bank suffix
`_TotalTcpConnNum`), do not fill gaps. Use the same reference dates
and stability conditions, with at least three actual readings. During
the quiet run require at least two observations below half the prior
median and a median below half. Compare each peer with its own history
using at least two incident readings. Require at least one eligible peer
and no comparable peer with a median below half. Print the signed
percentage changes, observations, baselines and interval. An increase
on a peer supports redistribution. A shared drop suggests lower demand.

## Early interruption and gradual recovery

When fewer than five minutes precede a possible drop, use this separate
check. It needs at least twenty whole in-window minutes. Do not read
earlier history. For each series use the final ten minutes only if
at least five readings exist, their median is at least 20 and every
reading is between half and twice that median. This is a provisional
recovered level. Reject another event or a lasting level change there.

1. Screen for at least two observed total connection counts at or below
   a quarter of this level in the first ten minutes, with at least two
   at or above 1.25 times its own level on a same-role peer. Use one
   gauge per host and discard conflicting minutes. Show both series
   compactly. Do not count missing values as drops.
2. For shortlisted pairs count span rows in `trace_span.csv` per host
   and minute, regardless of whether logs exist. Keep activity separate
   from unique calls. Require a preceding minute with both volumes at
   least half their respective levels. Seek at least three consecutive
   minutes where the local fraction is at most 10% and at most a tenth
   of the peer fraction. Require the peer at least half throughout,
   with a median fraction of at least 1.25. Recheck the connection
   screen on this same interval, including both median ratios. The
   trace interval must end before the control.
3. Allow a gradual return through 10–50% for at most the length of the
   low interval with the peer still active. Require both to reach half
   for two minutes. Report the first low minute, recovery, clock
   precision, missing points and competing resource episodes. A series
   already low at the left edge has unknown onset. Check independent
   caller waits, timeouts and local restarts before inferring a cause.

## Compare mechanisms

Check restarts, deliberate failover, routing changes, log collection
and local saturation first. If traffic and connections nearly disappear
on one host, move to peers and then recover, consider a network
interruption on the losing host even when a different machine has the
largest spike. Contrast network packet loss with network latency using
retries, timeout evidence and [paired waits](../boundary_wait/).
Continued completions with a raised latency floor support delay. Abrupt
isolation with failed or retried calls and no raised floor supports loss.
Traffic shifts alone cannot prove a packet fault. Preserve uncertainty
and alternatives when mechanism evidence is weak.

Return `Features` by component with onset bounds, quiet duration,
connection changes, peers, recovery and counterevidence in `evidence`.
