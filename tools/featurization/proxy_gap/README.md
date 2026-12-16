# proxy_gap — compare both proxies on the same request

Use for a replicated service that reports storage timeouts. Check if the
link **into** the service also exhibits waiting outside its internal
handling time. Inspect placement, service membership and a small sample
of access logs first. Choose target authorities from observed symptoms.

## Read once

Stream the proxy CSV with a CSV reader. Filter the timestamp to the query
before parsing messages. In a common Envoy layout the value starts with a
quoted request line. Split into tokens preserving quoted fields including
spaces, for example with `re.findall(r'"[^"]*"|\S+', value)` in Python.
Check the actual format. Zero-based positions in that layout are
request line 0, response code 1, flags 2, duration in milliseconds 8,
request ID 12, authority 13, target address 14, and direction 15
before the first pipe. Strip surrounding quotes. Retain only the selected
authority names and compact fields. Group across chunk boundaries. Bound
memory and stop if the retained sample would be too large.

## Paired measurements

1. Key by request ID, full request line and authority. Remove exact repeats.
   Require one outbound caller and one inbound receiver from different pods
   with the same target. Reject ambiguous keys before dropping missing
   durations. Discard missing identifiers, negative differences, collection
   times apart by more than one minute plus duration, and calls that can
   extend past the window. Both records must be in the same phase.
2. Compute outbound duration minus inbound duration. Inspect by caller,
   receiving replica and operation. Compare at least ten pairs in each
   of the reference, affected and recovered periods. A useful screen for
   an intermittent stall is control P90 at most 20 ms, at least 10% of
   incident pairs at most 20 ms and 10% at least 100 ms, with some delays
   over 1 s. Test the same operation from multiple callers across the full
   observed replica inventory. Do not derive this inventory from slow pairs.
3. If only inbound handling time grows, investigate dependencies, including
   storage. A growing proxy gap in addition to outbound storage timeouts
   implicates the service or its links on both sides. Compare other
   destinations of the callers, local pressure, drops, retries and receive
   errors. A datastore name in an exception identifies the affected edge.
   Avoid ranking several causes at that one endpoint while omitting a
   supported service candidate.

## Output

Return `Features` by component with supported caller and replica counts,
gap quantiles, sample sizes, baseline and recovery. Include ambiguity
counts, changes of receiver duration and alternative explanations in
`evidence`. Proxy work contributes to the gap. Timing alone cannot identify
one packet failure mechanism. Log collection timestamps are approximate.
