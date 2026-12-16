# process_phase — check for periodic local pauses across call types

Use when a caller stalls but its peers still reach the same target normally.
A transport delay can increase durations without synchronizing the start
times of new work. A process that gets to run in short bursts may both
start and finish several kinds of work at similar points in a cycle.
Confirm suspected throttling with separate resource evidence.

A gateway waiting on a slow child can have longer durations than any one
child call. Compare the gateway and the isolated caller separately. A
fast method that starts and finishes in bursts is useful evidence even
when its median stays flat. Retain it alongside slower methods.

## Procedure

1. During the trace scan keep the owner, call type, target, start time and
   duration. Convert times and durations separately to milliseconds. Require
   sub-cycle resolution. Use a known scheduling period or test **100 ms** as
   one exploratory period. Do not search for an optimal period after seeing
   the answer. Ignore clocks rounded to the proposed period.
2. For each group, compare two one-minute incident bins with the previous
   two stable minutes, within the query. Require at least 50 calls in each
   minute. Pool the two reference bins. For start times and end times
   separately, compute R = abs(mean(exp(2πi × (time mod period) / period))).
   Here end = start + duration. Compute the mean across calls before taking
   the magnitude. R approaches one for tightly clustered phases. Print
   counts, R for both clocks and median duration in all three slices.
   Accumulate sample count and sums of sine and cosine per group and
   minute while streaming. For each clock divide the length of the total
   vector by the total count. Never average chunk magnitudes or compute
   this only on slow calls. Compare against a peer to the same target.
3. Flag an onset of synchronization only when both R values move from
   at most 0.4 to at least 0.8 in each incident bin. Require two call types
   owned by one process and a peer making the same call to the same target
   with both R values at most 0.4 throughout the four bins. Check for
   increased latency in the affected process. Treat nested spans as
   corroboration of timing, never as independent faults.
4. Check the clock for timestamp quantization, periodic reporting, batch
   traffic, retries and load-generator pacing. Look for the change to
   disappear on recovery. Compare the process's own CPU demand, throttling
   and throughput to both flanks, allowing for measurement cadence. A new
   cross-operation synchronization plus a local CPU surge while throughput
   falls favors CPU pressure over a transport delay inferred only from
   client durations. Retain conflicting evidence and report lag. Without
   corroboration keep the cause open. A missing phase signal gives no
   positive evidence for a network fault.

## Output

Return a Features dict with method `process_phase`. Use the number of
affected call types per process as `synchronized_types` and keep sample
counts, per-bin R values, peer, duration, resource and timing checks in
`evidence`. The first complete bin may follow the actual onset. Locate
the first affected call separately on the original clock.
