# finish_alignment — contrast service finishes with external access times

Use after a fixed delay appears inside a service but direct calls to
other destinations are sparse. A slow dependency is already included
in the service duration. A separate shift **after** service completion
on the way to the gateway tests whether the application boundary is
also affected. This is a population comparison. Do not match individual
requests by second or interpret the offset as a one-way latency.

1. Use only a direct service entry and a gateway logging completed
   requests on the same clock scale. Match literal method and route
   with one owner. Drop retries if identifiable, failed requests,
   ambiguous identifiers, truncated entries and untrusted clocks.
   Compare the gateway's embedded event time with its collection time.
   Never print raw messages, request bodies or identifiers.
2. Use one quiet slice just before the observed step and two consecutive
   impact slices. Prefer four minutes each, shortening evenly to at
   least two minutes if necessary. Keep complete seconds inside the
   window and avoid recovery or a second event. For each slice count
   external completions by second, omitting both edge seconds. Require
   at least 50. Compare the number of service finishes in the full
   slice with this count. Reject differences over max(4, 10%).
3. Add each trial offset from −500 to +500 ms in steps of 10 ms to
   service finish times, then floor to seconds. Form a histogram on
   the same interior seconds. Score twice the sum of per-bin minima
   divided by the sum of both histogram totals. Require a peak of
   0.90 or higher. Take the median offset among fits within 0.01 of
   the peak. Reject if these touch the search limits or span more
   than 100 ms. These ranges measure ambiguity, not confidence limits.
4. Compare offsets against the quiet slice. Both changes must be at
   least 50 ms, within a factor of 1.5 of each other and consistent
   with the observed inner step. Require a comparable route on at
   least one other service behind the same gateway. Require all
   changes on other services to stay within 30 ms of their controls.
   Shared shifts can reflect a clock change. If volume, route or
   timing checks fail the comparison is inconclusive.
5. Two independent boundaries shifting by similar amounts favor
   their common service over a dependency-only explanation. Compare
   direct dependency evidence and check local clock drift, buffering,
   gateway queuing, retries and resource saturation. This does not
   identify a particular transport fault. Keep credible alternatives.

Return `Features` with method `finish_alignment`, per-component
offset changes in milliseconds, and `evidence` with observed counts,
peak fits, offset ranges, comparison services and exclusions. Report
missing support explicitly. Never impute a zero offset.
