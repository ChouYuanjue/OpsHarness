# common_callers — check whether a second RPC incident has its own evidence

Use when an early failure spans replicas and another operation may
have stopped returning successes near the cutoff. A competing explanation
counts the first service twice. Compare the operations on common callers.

## Measurement

1. Before opening traces, identify the two services and their replica
   sets from the inventory and symptom intervals. In **one pass** retain
   in-window RPCs with trace ID, span ID, parent ID, pod, operation,
   status, start and duration. Preserve the caller side even when the
   server has no matching reply. Confirm the two clock units. Remove
   exact duplicates and conflicting span identities. Exclude invalid
   durations, unrecognized statuses and in-flight calls. Keep counts.
2. Link a receiver to the parent by trace ID, parent span ID and
   case-normalized operation. For each service require one unambiguous
   linked operation across at least three observed replicas. Intersect
   the sets of external callers, excluding the two services. Require
   two or more common callers, and different operations. In this caller
   sample exclude repeated occurrences of an operation within a trace.
3. Check whether the early service's replicas first fail on the same
   minute, share two or more failing minutes, then each completes
   successes before the last minute. Check the other service's last
   completed success on every active replica. A gap at the end needs
   recent traffic, subsequent timeouts and other live services.
   Compare only whole seconds after the latest success. Require at
   least twenty such seconds. Recovery after cutoff is unknown.
4. Print two rows, early and late. Show failures / total, failed
   duration median, other operation successes / total, caller count
   and control successes / total. For each interval require at least
   five failed calls and five other-operation successes, each from
   at least two callers. Require five successes on the affected route
   in the preceding minute (for the late route use the minute before
   the last minute), and five early-route successes during recovery.
   Report the rates even if the comparison route also has errors.
   Inspect the difference from the control. Check traffic shifts,
   deadlines, restarts and local resource pressure.

## Interpretation

Return a `Features` dict with method `common_callers`. For each supported
service report the positive increase in caller failure fraction above
its own control in `features.failure_rise`, with both interval rows and
coverage in `evidence`. If the controls are weak, return an empty feature
map. The change supports a distinct interval. A missing receiver span
cannot assign a failed call to a specific replica or distinguish network
subtypes. Retain the first explanation while testing the second one.
