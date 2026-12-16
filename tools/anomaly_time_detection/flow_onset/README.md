# flow_onset — check when latency rises while traffic falls

A resource metric may reach an obvious high level several minutes after
requests have already degraded. When the question requires timing, compare
the first joint change in observed volume and latency with that resource
change. Keep other plausible episodes separate.

## Procedure

1. Select one consistent population of calls with fixed-duration bins
   inside the query. Start with one minute if support permits. For each
   bin retain the number of calls with valid durations and the sum of durations.
   Divide the total by the count after combining chunks. Keep edge or
   operation breakdowns from the same pass. Do not average chunk averages.
2. Treat missing, low-count (under ten by default) and partially observed
   bins as unknown. With at least nine valid bins and a stable majority,
   compute median volume V and median mean duration L. Find a run of at
   least three bins below 0.6 V and above 2 L simultaneously.
3. Require three observed bins on each side. Compare the run's median
   volume and median duration with each flank. Require the same contrasting
   directions and ratios against both sides, checking for recovery. With
   incomplete flanks prefer independent evidence and mark this check missing.
4. Test whether the immediately preceding bin was partly affected. Against
   the three earlier bins, require volume below 80% and duration above 150%
   of the respective medians. If so, include it as an onset candidate.
   Refine with finer timestamps and note start versus end stamped intervals.
5. Check for changes in traffic mix, sampling, logging gaps and unrelated
   outliers. Confirm with a consistent operation or endpoint and inspect the
   timing of any direct local resource evidence. If a later peak lies inside
   a single continuous slowdown, prefer the first corroborated deterioration
   for onset. A lower count alone cannot distinguish a demand drop from
   blocked requests. Do not infer a network subtype from this time detector.

## Output

Return `AnomalyTime` with method `flow_onset`, supported `time_ranges` and
the symptom-matched `primary_range`. In `evidence` include counts, durations,
time bounds, missingness, uncertainty about the transition bin and differences
from other candidate times. Use exclusive end times.
