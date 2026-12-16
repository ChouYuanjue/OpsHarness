# competing_groups — compare two-fault explanations

Use when the question reports two failures. Work from the measured
`Features` and their evidence. Use only this question and its authorized
observations. Return the usual `Candidate_RCs` ranked list.

## Keep the events intact

For two storage episodes, check [paired_activity](../../featurization/paired_activity/)
on the same device per direction. An earlier container read and a later
container write can affect the same replicas. Compare that pair to a
host explanation. Do not use the host queue as a second vote for an
event already explained by local activity.

1. For each event retain its interval, component and mechanism where
   supported. Keep the resource, operation, control values, sample size,
   placement and recovery bound to that event. Leave missing fields
   unknown. Preserve the original candidates when adding a refinement.
2. Ask whether two leading rows are manifestations of the same event.
   Synchronous errors on sibling replicas, one timeout seen from both
   sides, or two names for one metric can have a shared cause. Conversely
   two independent failures can have identical starts or reasons.
3. Form the strongest supported pair. If evidence also supports a
   different pair, hold any shared member fixed. Compare only the
   disputed claims, each against its own control. Check whether a
   stronger measurement simply has a different unit, duration or scope.
   Do not use the same observation twice. A host counter needs placement
   evidence to support a particular pod.

## Test the disagreement

- Inspect the smallest measurement that could reverse the order. For a
  service stall versus a local read spike, compare receiver and caller
  outcomes, healthy peers, storage wait and read volume on the correct
  host. A cold read can follow a restart. Verify which observation leads.
- When an early failure spans replicas and a different operation
  stalls near cutoff, use `featurization/common_callers` before the first
  trace scan. Compare caller failures and control successes in both
  intervals, keeping the operation and both sides of the call.
- At a truncated right edge, inspect the last two minutes for a service
  losing successful RPC completions while unrelated calls continue.
  Compare the last completed success on each active replica with its
  first timeout. Check traffic immediately before the gap, ongoing
  caller attempts and errors. Exclude in-flight requests at the cutoff.
  A missing response alone cannot establish packet loss or identify
  a particular replica.
- Print a short measurement table with event, source, interval, count,
  value, control and coverage. Include any counterexample. Consider both orders
  of the disputed alternatives using the same measurements.
  Where neither has better support retain the original order and the
  alternative. Do not spend another full scan on an immaterial tie.

## Rank and present

Put the two supported members of the chosen pair first, then any
remaining plausible alternatives. Preserve the original evidence and
source scores in the result evidence. Never manufacture a second event.
For a ranked JSON answer keep the prescribed fields, check the
requested fields together on each event and respect the missing-value convention.
Never splice the time from one explanation onto the cause of another.
