# latency_shape — distinguish broad delay from intermittent stalls

A median increase alone is consistent with both a broad delay and intermittent
retries. Compare changes at the lower tail, center and upper tail **within
one operation, direction and endpoint**. First locate the relevant receiving
service. An upstream request can inherit a heavy tail from any downstream call.

When a dependency name appears on a client's span, preserve full
parent links on the first scan. For intermittent slow calls use
[endpoint_contrast](../endpoint_contrast/) **before** a phase analysis.
Compare gap P99 and stall count with normal child execution by receiver
and operation. Show the counts for two slices and a quiet control.
Check other destinations of the same sender. A nested client timer
does not give an independent sample from the dependency.

## Separate fast failures before interpreting the floor

An early rejection can look much faster than a healthy response. When
the status semantics are known, show **successful** calls separately
in each comparison below. Count failures and unknown statuses alongside.
Use the same direction and operation. Keep the original population too.

With at least 50 successful positive durations per slice, try the quiet
successful P90 as a scale. In each affected slice show the share still
fast (at most twice this scale) and severely stalled (at least ten times
the scale). Require a quiet severe share of at most 5%. If both shares
reach 10% in **each** of two affected slices, a high median can hide
intermittency. Check loss before fixed delay when independent errors or
a throughput drop support it. A repeated duration peak alone can also
be a retry interval. Check a different operation, compare each side of
the call and rule out local queues or resource pressure. Keep the cause
uncertain if only failures are fast or the reference is near clock precision.

## Procedure

1. Use the measured onset in `AnomalyTime`. For the leading endpoint and a
   competing explanation, compare a stable control to two consecutive incident
   slices. Start with two-minute slices if the incident lasts long enough.
   Preserve client and server roles. Split by caller and operation, including
   multiple operations that target the same endpoint. Keep duration units
   consistent. Use per-call durations, never quantiles of scraped percentiles.
2. Require 50 calls per slice by default. For each slice compute Q10, Q50,
   Q90. Let L, M, H be the changes from the control at those quantiles.
   Let W = max(control Q90 − control Q10, control Q50). If H ≤ W or the
   two slices disagree, report insufficient evidence. The following are
   screening heuristics for repeated shapes.
   - **Raised floor** when M > 0, L ≥ M/2 and L > H/4. A similar added
     duration over many calls and operations supports a broad delay.
   - **Long tail** when H > 3 × max(0,M) and L < H/4. If several callers
     or operations to the same target share it, fast calls remain near
     baseline, and throughput drops or retries appear, consider loss above
     a fixed delay. Successful completions alone cannot rule out retries.
3. If the increased floor or a long tail could belong to either side of a call, compare
   [endpoint_contrast](../endpoint_contrast/) across other destinations
   of the same sender and other senders to that destination. A local client
   span and its enclosing repository span can describe the same wait.
   When only a small fraction stalls, P90 may move very little across
   a boundary. Inspect the fraction exceeding a stable high threshold.
4. Look for a stronger local explanation. A service-wide raised floor can
   produce long tails in its callers. Prefer direct replicated evidence at
   the affected boundary. Connection exhaustion, queueing, pauses, saturation,
   endpoint mix and censoring can all mimic transport effects. Check resource,
   error and count changes. For a single slow caller check
   [resource_plateau](../resource_plateau/) before inferring the reason
   from client timing. Check [process_phase](../process_phase/) for
   periodic suspensions spanning multiple call types. A lone tail observation cannot identify packet
   loss. Preserve a supported alternative if still ambiguous.

## Output

Return `Features` with method `latency_shape` and nonnegative per-endpoint
`floor_support` and `tail_support` counts of operations confirming the respective
shape twice. Include counts, directions, windows, quantile changes, competing
mechanisms and exclusions in `evidence`. Leave unsupported features absent.
Show a compact table in tool output. Use the observed start of the change
for timing, independent of the peak or later corroboration.
