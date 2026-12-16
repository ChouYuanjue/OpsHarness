# datagram_errors — receive failures during transport stalls

Use when requests time out or show a repeated long tail, and both
corruption and packet loss are possible. Compare each episode separately.
An interruption or retransmission spike can occur with either mechanism.

In the first metric pass show each affected node, first and last
receive errors, buffer errors and concurrent retransmission levels.
If several events are possible, compare this table with **each** episode.

## Procedure

1. For each host, align UDP datagrams received, UDP receive errors,
   receive buffer errors, packet input errors and TCP retransmissions.
   Use interval rates, or differences of verified cumulative counters
   after excluding resets. Start with one-minute bins. Do not sum across
   hosts, interfaces or protocols. Mark duplicates and missing bins unknown.
2. Seek three clean reference bins, then at least three consecutive
   positive UDP error bins followed by two clean bins. Require positive
   datagram traffic and zero receive buffer errors throughout this run.
   Require packet input errors to appear in at least one incident bin
   after staying zero in the reference.
3. Check TCP on the same host. Compare against the largest rate across
   the three reference and two recovery bins. Seek a higher rate in
   every incident bin, with incident median over three times this control.
   Show actual values when the baseline is zero.
4. Seek independent support from the affected replicas, request volume,
   mesh errors or matched call waits. Check the timing, peers and any
   explicit checksum or malformed-message logs. With the joint signature
   and corroborated impact, consider packet corruption before plain loss.
   Rule out alternative input errors and buffer pressure. The two protocols
   may carry unrelated traffic. Timeouts alone cannot decide this question.

## When another episode looks more severe

Compare the **specificity** of the evidence for each proposed cause.
For example, an earlier CPU increase may coincide with higher requests
and latency. Verify sustained throttle, per-request work and peer load
before treating that CPU as a separate fault.

1. For the joint error run check retransmission share as well as rate.
   With positive outgoing volume require both to exceed twice their
   respective P90 over 5–15 previous in-window minutes and at least one
   retransmitted segment per second for three consecutive minutes. Check
   lower rates immediately before and after. UDP errors may clear one
   minute later. Require packet input errors within the overlap.
2. Only for this stronger signature, keep **span counts** per minute
   of start by service while streaming the trace. Sum replicas once.
   Include all span types. Count recording volume, not unique requests.
   Compare each service with its own preceding median (at least ten).
   Check two minutes at or above half, onset at or below half, then at
   most a tenth throughout the remaining joint run. Require recovery to
   half within three minutes. A missing minute across the trace is
   unknown. Check demand and collection gaps, including other signals.
3. Seek at least two services and a majority of eligible services with
   that pattern. Check a client-side error on an affected service using
   source mesh reports. Compare error duration to its own earlier P90
   (at least five readings, floor 1 ms). A tenfold increase corroborates
   disruption. Do not impute missing baseline latency as zero.
4. Print both intervals, the rate and share floors, service counts,
   mesh support and recovery. A coincident reversible interruption with
   non-buffer receive errors and packet input errors supports corruption
   over an unrelated busy interval without independent CPU fault evidence.
   Retain both explanations. Neither checksum failure nor a particular pod is established.
   In multi-fault questions, test the other event independently.

## Compare service coverage during competing events

The busiest episode can have more measured slow responses precisely
because calls are still completing. Contrast **sparse** slow responses
with activity during the competing CPU or resource interval. On one
service, use at least five prior minutes of ten or more requests, up to
15 minutes. Inspect two consecutive minutes in the joint network run.
Each should have positive count at most a tenth of prior median and
mean latency at least ten times the prior P90 of minute means.
Require at least ten requests in total and print the weighted mean.
Within five minutes after the joint run seek two adjacent observations
back to at least half the volume and at most twice the latency reference.
Leave missing observations unknown.

When this interruption agrees with widespread span loss and recovery,
client errors and non-buffer receive errors, compare its scope with
the competing event. For a general failure, favor the interruption
over a local slowdown with normal traffic and successful requests.
For an explicit resource symptom follow that symptom. Keep genuine
throttling as an alternative. Use the corroborated error onset for
timing, checking completion delays. Missing location evidence should
limit placement claims, not the evidence for a time and mechanism.

### Check source-side mesh errors

For the affected targets only, use the same joint interval and preceding
5–15 observed minutes. In Market split the duration metric name on dots.
The protocol, HTTP and gRPC fields follow the metric stem. The final
`.0` on a gRPC status is a decimal suffix. Restricting to HTTP 4xx and
5xx misses `grpc.0.2.0` and `grpc.200.14.0`. Keep HTTP outside 200, 202,
302 or nonzero gRPC. Exclude `grpc.200.0.0`.

Use only source records. For each target and minute take the largest
valid reading across callers and retained codes. Exclude duplicate
readings of the same series. Keep measured zero in the baseline and
leave gaps unknown. Never sum the readings or count rows as failures.
Show caller, target, code, minutes above ten times the earlier P90
(floor 1 ms), peak and recovery if observed. This gauge alone cannot
identify a packet fault or the latency of an individual request.

When the question asks only for time and mechanism, compare measured
impact and direct evidence for those two fields on each interval.
Do not favor a narrower event just because its replica is easier to
name. Keep the strongest competing mechanism as an alternative.

## If packet input errors stay at zero

Keep the original UDP traffic, receive error, buffer and TCP requirements.
A zero packet input gauge does not rule out corruption. Compare at least
two peers with positive UDP traffic and zero UDP receive errors throughout
the reference, incident and recovery. Check that no other observed host
also shows UDP receive errors during the incident.

This is weaker evidence. Verify the pod placement and a matching service
stall with recovery. If retries coincide with sustained non-buffer UDP
receive errors isolated to that host, check packet corruption ahead of
plain loss even when the lower-layer gauge stays quiet. Inspect ordinary
drops, socket failures and unrelated UDP traffic. Keep loss as an
alternative where those checks are incomplete. Do not use a zero or
missing packet counter as affirmative evidence on its own.

## If only the last minute shows a change

Recovery is unobserved. Do not extrapolate beyond the query. With a
positive maximum retransmission rate over three preceding stable minutes,
check for a rise over five times that maximum. If there is UDP traffic but
no receive, buffer or packet input errors over the four minutes, check
whether a new service stall, caller timeouts or proxy resets appear with
it. Verify placement and compare peers. This is a prompt to investigate,
not a reason to label a solitary counter spike as a fault.

With a previously healthy route, independent matching transport failures
and no earlier local saturation, consider loss before attributing the
event to a one-sample CPU increase. Check deadline changes, forwarding
errors, CPU throttling and request mix. Keep recovery unknown. Compare
onsets with competing episodes that were already present at the left edge.

## Output

Return `Features` keyed by host with interval length, error counts and
retransmission contrast. Record boundaries, placement evidence, controls
and missing signals in `evidence`. A host signal cannot identify one
container without separate evidence. If a second episode ends at the
window edge, keep recovery unknown and evaluate its own symptoms. Do
not transfer a cause from another episode or force two causes to differ.
