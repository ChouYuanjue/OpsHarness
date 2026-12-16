# paired_activity — distinguish a transient I/O burst from storage occupancy

Use for storage telemetry sampled at a coarser cadence than the application
KPIs. Compare operation rates to data transferred on the same device. A disk
can be full and idle, or busy with ample free space.

When competing locations or capacity and I/O both look plausible,
use `rank_candidates/storage_contrast` before truncating the candidates.
Keep queue, device wait, CPU I/O wait, memory and usage on their native
clocks in the first pass. Retain missing comparisons as unknown.

## A final sample replicated across pods

Only on a known minute grid, check `end - 60` separately when later
samples are unavailable. Keep the usual multiple-observation test in
the interior. For each pod use a pair on one host and device (read
MB and reads, or write MB and writes) or total and user CPU seconds.
Require finite nonnegative pairs, user CPU at most total, and no
duplicate or ambiguous placement. Use at least five valid prior pairs
in the previous fifteen minutes including the immediately preceding
minute. Stay inside the requested window.

For each channel compare the final observation with the larger of
the previous reading and that channel's earlier P90. Both must more
than double. Require at least 1024 MB extra volume for I/O or at
least five extra seconds on both CPU measures. Count a pod once per
mechanism across devices. Retain a candidate only when exactly one
service and mechanism has support from at least two pods and a
strict majority of the declared replicas. Print the support and
baseline alongside competing host or service evidence. Check for
restarts, shared demand, scheduled work and collector artifacts.
The channels are related. Duration and recovery remain unknown.
Never inspect the next sample outside the window.
When CPU on a different host is a rival, print each interval separately
with queue, local and peer wait changes, occupancy, memory and recovery.
Distinguish a return to baseline from the window ending at a high level.

## Distinct container read and write loads

For a deployment with per-minute volume and operation counts, test
both directions independently before selecting a host or an allocation.
Require known interval semantics. Match by host, pod, full device suffix
and sample time. Never infer an I/O direction from disk occupancy.

1. Use up to fifteen prior in-window minutes with at least five valid
   pairs including the previous minute. Use each channel's P90. Look
   for a fresh transition to both values above twice their references.
   Require two or more consecutive complete minutes. For the Market
   counters screen at 1024 MB per sample or more at the container and
   16384 KB/s or more at the node. Compare raw values separately.
   A zero reference makes a ratio undefined. Do not fill missing cells.
2. Show direction, interval, pods, placement, volume and operation
   medians, references and the first lower readings. Group onsets
   within one minute by inventory service and direction. Count each
   pod once. Compare the host's corresponding rate and operation
   counters on that host and interval. Queueing and wait can be
   consequences of local activity.
3. For two failures, test a pair of opposite directions on the same
   service if each has at least two distinct pods, the first burst
   ends with a measured lower sample and there is a gap before the
   second. Keep each direction's time and component together. Compare
   with space allocation and release, backup traffic, unrelated host
   activity and other services on that node. Prefer a measured local
   load over replicated host symptoms when it explains the pressure.
   Keep a separate host candidate when local evidence is inadequate.

## A brief change amid persistent load

Keep the original cadence. Averages over five minutes can hide two samples
of new pressure on a quieter host. Before ranking hosts by maximum load,
check aligned disk busy time, operation rates and CPU I/O wait per host.

- For percentages, try two or three consecutive samples of at least 20%
  busy and at least 1% I/O wait. For each series require three samples
  on either side, all at most one quarter of the lowest value in the
  burst. Skip missing or duplicate samples. Allow the wait run to start
  one sample earlier or later and show the offset. Do not shift raw
  timestamps or use this tolerance to infer causal order.
- Require positive reads or writes per second throughout the busy run,
  above three times that rate's median on the six surrounding samples.
  Check bytes and queue time too. A higher load already present from the
  first observation on another host needs its own onset evidence.
- Check for a matching burst on a specific container on that host,
  occupancy growth, scheduled work and service impact. If only host
  counters show the change, consider the host as a distinct component
  candidate. These signals can help locate a burst even when its cause
  and direction remain uncertain. Report other coincident changes.

## Procedure

1. Separate per-device read traffic, read operations, writes, queue or busy
   metrics, and filesystem capacity. Resolve the complete device key including
   component and device. Check units and convert cumulative counters to rates
   with reset handling. A combined read/write series cannot show direction.
   Inspect **all** devices before imposing a top-k cutoff. A short burst may
   leave a whole-window median at zero. Use samples within the authorized
   interval and leave missing samples unknown.
2. Pair read traffic with read operations on matching sample times. Require
   at least six valid paired observations and a stable majority. For each
   series let m be its median and d the median absolute deviation. Mark
   samples above m + max(2 × m, 5 × 1.4826 × d). If m and d are zero, check
   raw magnitude, rounding and peer activity before interpreting a rise.
3. Look for both signals rising together on at least two consecutive
   observations with both quiet immediately before and after. Reject
   ambiguous duplicates and gaps greater than twice the median cadence.
   Show peak volume, operations, baseline, timestamps and aligned changes
   in writes, queue, busy time or the application. Compare levels with
   peers in the same units and check for recurring background jobs.
   With at least 20 paired positive readings in the window across comparable
   devices, compute the 90th percentile of each metric over those readings.
   Prioritize runs with both peaks over three times their respective
   percentiles. With fewer observations leave this check unknown. Retain
   lower-ranked alternatives when the peers handle different workloads.
4. Bound onset between the last quiet and first elevated readings, and
   recovery between the last elevated and next quiet ones. Prefer finer
   evidence or known aggregation semantics. If a single estimate is required
   and only the bracket is known, use its midpoint as an estimate. Report
   uncertainty in the command output. Avoid using peak time for onset.
5. Evaluate a capacity hypothesis separately. Check for newly rising usage,
   falling free space or write errors. A sustained high level that predates
   the event cannot on its own explain its timing. A transient read burst
   alone does not prove contention. Incomplete brackets or missing pairs
   should lead to other corroborating signals.

## Write activity and I/O wait

Repeat the same device test on write volume and write operations.
Preserve direction even if the active profile groups several I/O
directions under a single label. Report the measured direction in the
analysis and follow the active profile's reason mapping in the answer.

As corroboration, compare the same host's CPU I/O wait during the run
with up to four minutes ending at the prior quiet reading and four
minutes starting at the next quiet reading. Use at least two observations
per interval. Check for a median rise of five percentage points or more
against both sides. Substantial device activity with elevated wait and
small transient occupancy changes supports I/O pressure. A sustained
paired allocation and cleanup needs the separate capacity checks below.
Verify other busy devices before linking a host-wide wait to one device.

## Space check

Compare used and available bytes on the same mount, host and clock over
the entire authorized query. Use like units. Do this before narrowing
the window to a service outage.

- Let C be used plus free at the last normal observation. This is a local
  scale. Do not assume it equals physical capacity when space is reserved.
  Measure (used − prior used) / C and (prior free − free) / C.
- Screen for a step of at least 20% in both measures with the two changes
  agreeing within 2% of C in original units. Check for a reversal to
  within 5% of C on both measures. Use adjacent observations, skip gaps
  exceeding twice the median sampling interval and never fill missing
  samples with zeros. Even a single sample can be informative with
  sparse monitoring and quiet flanks. Report each side and the jump.
  Do not double-count complementary counters as independent causes.
- Bracket the onset by the last normal sample and first changed sample.
  Refine using available logs, writes or application events consistent
  with that transition. If only a coarse bracket is known, give its
  midpoint as an estimate with uncertainty in the evidence.
- Consider temporary files, mount changes and backups. If a large service
  outage starts after the space signal recovered, keep separate hypotheses.
  Never combine an unrelated outage time with the storage reason. For an
  unspecified symptom, retain a direct fault signature even if the outage
  is more visible. If the user specifies the outage, demand a causal link.

## If percentage and amount peak at different times

On one host and mount compare the native `FSCapacity` percentage
with a second clock made from simultaneous `FSUsedSpace` and
`FSAvailableSpace`. Use the full key before the final metric suffix.
Never match amounts from different times, forward-fill or average away
a single high point. Keep this comparison separate from synchronous
steps and gradual growth.

1. On each clock find three consecutive observations with a middle
   peak at least ten percentage points above the first and a return
   within one point of the first. Require finite, nonnegative readings,
   percentages at most 100 and gaps at most six minutes. Reject a
   duplicate or incomplete measurement. Used plus available must be
   positive and vary by at most 1% of its initial value.
2. Compare peaks at different times at most 120 seconds apart. Both
   prior readings must precede either peak. Both peaks must precede
   either recovery. Reconstruct the percentage at each amount reading.
   Require agreement with reported percentages within one point for
   each stage. Express used gain and available drop as percentages of
   the initial total. These and both percentage gains must each reach
   ten points and all agree within one point.
3. Show all six times, measured levels and changes. The later prior
   reading and earlier peak bracket onset. The later peak and earlier
   return bracket recovery. Prefer an independent finer timestamp in
   the bracket. Otherwise use the onset midpoint only as an estimate.
   Compare competing read activity, CPU I/O wait and application timing.
   This supports a real allocation and release, not necessarily an
   outage caused by lack of space. Keep later incidents distinct.

## Gradual allocation and release

A smaller occupancy ramp can also be a space incident. Compare the
differences of used and free on matched samples. Look for at least four
consecutive increases in used mirrored by decreases in free, with
discrepancies within 10% of the larger change. Require regular sampling.
As a screen, the first increment should exceed three times the magnitude
of preceding drift and the median increment at least five times that drift.
Check that the net gain is at least 0.5% of the initial used plus free.
Look for a one-bin release of 80% to 120% of that gain. Print onset,
number of increments, gain and recovered fraction. Check other mounts,
ordinary file rotation and backups.

Allocation itself causes writes. Favor a space explanation for that
paired growth and cleanup over write throughput alone. A high write
rate with stable occupancy supports write I/O instead. Without paired
data or recovery compare other evidence and preserve uncertainty.

## When the apparent filesystem scope changes

For aggregated host readings without mount IDs, print used plus free
and the reported usage percentage on the same clock. A temporary change
in scale can make both used and free fall together and break an otherwise
consistent ramp. Do not infer a device or recompute the reported percentage
from aggregate bytes. Check container I/O at the same time.

- Check whether at least 75% of slots have totals within 1% of the
  observed median. Compare like totals only. Mark exclusions explicitly.
  Bridge at most one observed off-scale slot per step, never a missing or
  duplicate slot. Require three initial same-scale percentages within
  0.1 percentage point and an adjacent first rise.
- Look for at least four paired increases as above, with usage growing
  over 0.1 percentage point per step and at least two points overall.
  Check for both byte changes reversing by 80–120% at the next comparable
  sample and the percentage returning within 0.2 point. This additional
  evidence can flag allocations below 0.5% of the combined byte total.
- A temporary file can also accompany container write load. If a specific
  container reports a sustained matching write burst, test that explanation
  before attributing occupancy to the node. Otherwise compare a gradual
  allocation followed by cleanup to a write-only fault. Report uncertainty
  when mount aggregation or missing container coverage obscures scope.

## Incomplete capacity sampling

For a write interval with holes in all capacity series, also check
sampled allocation in `rank_candidates/storage_contrast`. This separate
test requires actual growth and release, at least two thirds coverage,
stable scope and two adjacent one-minute increases supported by both
used and free. Only count measured transitions. Never interpolate across
missing samples. If a container accounts for the writes, compare its
activity before selecting a host explanation.

## Output

Return `Features` with method `paired_activity`. Key features by component
and device. Use `space_shift` (fraction of C) for occupancy and `paired_samples`, `read_peak` and `operation_peak` in their
respective units. Keep a compact event table, onset and recovery bounds,
evidence about capacity and alternative explanations in `evidence`.
