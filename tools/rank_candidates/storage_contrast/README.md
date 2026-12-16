# storage_contrast — compare the location and mechanism of a disk event

Use `Features` on paired device activity, capacity and aligned host data.
Keep the initial candidates. Test the strongest rival on the same clocks
before cutting the list. Do the checks below together on compact time
series. A queue, its service time and IOPS are related measurements.

## Is the device under pressure?

- Check the same device and direction. For minute data, screen for two
  consecutive readings with mean queue at least 1, utilization at least
  10% and one direction supplying at least 90% of operations. Require
  queue, overall wait, utilization, directional operations and directional
  wait each above twice its own earlier P90 (5–15 consecutive in-window
  samples). Require queue below 1 immediately before and twice after.
  Look for a simultaneous change in bytes if measured. Do not estimate
  bytes from operations. With sparse counters use the available paired
  activity and mark the absent checks unknown.
- Check CPU I/O wait over the same duration. Allow one sample of skew
  either way, keep only a unique alignment, and retain the device time.
  The event minimum should exceed twice the largest of the earlier P90,
  previous reading and two recovery readings. Compare that minimum
  minus the host's own P90 in percentage points against the same change
  for every comparable peer at the same times. A larger local change
  than all of at least two peers helps localize the episode. Check
  competing devices and host load.

## Does the evidence favor a space change?

- **Check allocation before ranking write pressure.** On the same host
  print used plus free alongside reported usage percentage by minute.
  Work by mount where possible. For aggregates without mount IDs, use
  the dominant scale (within 1% of median for at least 75% of slots).
  Flag off-scale rows. If used and free fall together there, do not count
  that as cleanup. Bridge at most one observed off-scale row per step,
  never a missing or duplicate slot. Keep percentages as reported.
- After three stable percentages (range at most 0.1 point) look for
  four or more paired increases in used with matching free decreases
  (within 10%). Require over 0.1 percentage point per step, at least
  two points total, then 80–120% reversal in both amounts and a return
  within 0.2 point on the next comparable sample. Show excluded times,
  gain and release. Also check steps via `featurization/paired_activity`.
- If a unique ramp starts and releases within one sample of the respective
  write queue edges, rank space allocation before write I/O on that host
  unless an identified container or workload explains the writes. The
  allocation itself can generate extreme writes and CPU wait. A large
  queue without matching capacity evidence still supports I/O pressure.
- For a write burst, also inspect free memory, used memory and disk
  occupancy on the host clock. A free memory drop of at least half,
  greater than twice the absolute used-memory shift throughout the
  event, is compatible with temporary activity. Require positive disk
  usage and percentage increments, simultaneous peaks in used disk
  and lost free memory, unchanged totals and recovery of at least half
  on each of the next two samples. Compare to the immediately preceding
  reading. A small reversible occupancy rise supports the host and
  interval but cannot establish fullness, a cache cause or a writer.
- Check container placement and activity for overlap. Local read or
  write operations on one container can account for the host queue.
  Use [paired_activity](../../featurization/paired_activity/) to check
  volume and operation counts on the same device for each direction.
  Compare burst duration, replica coverage and host placement before
  ranking a node symptom over a measured container load.
  Attribute to that container only with separate evidence. Keep a host
  candidate when other hosts are busier but have no comparable change.

## Separate check for sampled allocation

On a minute grid with missing readings, keep the strict checks above
unchanged. For this comparison keep intervals of one or two minutes
only, with all four disk gauges either measured or wholly absent at a
slot. Do not interpolate, drop partial observations, bridge duplicates
or combine shifts in reporting scale with gaps. Require at least two thirds
coverage (observed intervals divided by elapsed minutes) and total
variation within 1% from the last normal to the observed return.

- Use the preceding 5–15 minutes with at least four adjacent changes in
  reported percentage. Let J be the larger of 0.05 percentage point and
  three times P90 of absolute changes. Require three or more observations
  above the earlier maximum plus J. Compare the last normal and first
  returned percentage within max(0.2 point, J).
- Require a peak at least one percentage point above both flanks, more
  used and less free than both flanks. Confirm at least two measured
  one-minute rises above J with used increasing and free decreasing.
  Do not count a rise across an absent point. Print offsets, increments,
  changes and recovery. Keep uncertainty about time between observations.
- Compare this evidence with write timing and competing container activity.
  Even without an elevated queue, reversible allocation can explain the
  writes. If it fits and no specific writer is evident, consider capacity
  ahead of write pressure. Retain the alternative.

## Decision

Print a compact row per contender with device, interval, direction,
queue and wait floors, earlier levels, peer contrast, occupancy change,
memory change, recovery and any missing checks. Reject duplicated,
nonfinite or discontinuous samples for the affected test. Leave an
unseen recovery unknown. Compare the location first, then the mechanism
using the requested vocabulary. Never infer the writer from host data
alone. Treat correlated channels as one observation. Keep credible
alternatives when the mechanism remains uncertain. Return the usual
`Candidate_RCs` ordered by this comparison and retain the evidence.
