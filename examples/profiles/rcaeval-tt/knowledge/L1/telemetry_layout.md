# RCAEval Train Ticket L1 Knowledge

The system is the Train Ticket microservice benchmark. RCA output should use
canonical component names and reasons exactly as documented here.

Before choosing a brief resource spike near the left edge, check the
rest of the interval. If several services start busy and then settle,
compare completed requests on the suspected service by operation with
`anomaly_time_detection/operation_onset`. One trace per operation counts
once. Keep a later sustained rise in the slow fraction even when the
service percentile is flat. Show counts, the control P99 and the first
sustained rise. Compare the span owner with any database named in the
operation. A remote name without independent evidence is insufficient
to assign the fault to the database. Preserve supported alternatives.

For competing application and database delays keep parentSpanID and
all services on the first trace scan. Before ranking, use the paired
query in Traces Schema and `featurization/endpoint_contrast`. Show
receiver, operation, n, gap_p50, child_p50 and gap_p99 for a quiet
slice and two affected slices. Does the same step appear on at least
two distinct receivers with quiet children? Compare it to the database
call's step on that sender. A shared increase favors their common path.
Check for independent evidence at the database and keep both candidates
if the contrast is unresolved. Nested calls to one target count once.

For intermittent stalls, include **stall counts with normal children**
and gap P99 in that table, even when the operation median looks quiet.
Run `wait_directions(summary)` below. Check **incoming** calls from
independent senders as well as outgoing destinations before checking
process phase. Filtering the input to one service deletes its callers.
When a database operation slows inside that service, independent incoming
gaps with normal children can implicate the service boundary too.
Refine the onset with actual slow calls, keeping sparse pre-event tails
separate from the sustained increase. Bins locate an interval only.

Use `left_on=["traceID","parentSpanID"]` on the child and
`right_on=["traceID","spanID"]` on the parent with distinct suffixes.
Renaming spanID in a full row creates duplicate parentSpanID columns.
Keep the original root spans, even if the join returns **zero pairs**.
For a fixed step and **no independent second destination**, including
an empty pair table, read `featurization/finish_alignment` and run
the "No direct pairs" example below before ranking the database.
Report counts, fits and offsets on both the affected route and peers,
or identify the missing control. Skip this for resource-only cases.

## Telemetry Directory Structure

```text
tt/
  RCAEval-Incident-001/
    metrics.json
    traces.csv
  RCAEval-Incident-002/
    metrics.json
    logs.csv
    traces.csv
  ...
  RCAEval-Incident-090/
    metrics.json
    logs.csv
    traces.csv
```

Observed source availability:

- 90 incident directories.
- 90 `metrics.json` files.
- 90 `traces.csv` files.
- 89 `logs.csv` files; `RCAEval-Incident-001` has no logs.

## Timestamp Rules

- Metrics: Unix epoch seconds in `metrics.json` series entries.
- Logs: Unix epoch seconds in the `timestamp` column.
- Traces: Unix epoch milliseconds in `startTimeMillis`; `startTime` is Unix
  epoch microseconds.
- Diagnosis reports should render `root cause occurrence datetime` in UTC+8
  display time.

Overall observed metric time range:

- `2024-01-22 17:56:25+08:00` through `2024-02-25 07:43:45+08:00`.
- Raw seconds: `1705917385` through `1708818225`.

For trace filtering, multiply second-based bounds by 1000 and filter
`startTimeMillis`.

## Efficient Access Pattern

This dataset is case-based, not date-partitioned. Do not scan all telemetry
files during diagnosis.

1. Convert the requested interval to epoch seconds.
2. Select overlapping `time_range_seconds` entries from `data_manifest.json`.
3. For metrics, open only the selected incident's `metrics.json`, then filter
   each metric series by timestamp before building the long-form matrix.
4. For logs and traces, use chunked CSV reads with `usecols`; filter on
   `timestamp` for logs and `startTimeMillis` for traces. Do not print raw log
   message text unless it is redacted.

Metrics conversion pattern:

```python
import json
import pandas as pd

with open(case_dir / "metrics.json") as f:
    obj = json.load(f)

rows = []
for metric_key, series in obj.items():
    component, metric_type = metric_key.rsplit("_", 1)
    for ts, value in series:
        if start_ts <= ts < end_ts:
            rows.append((ts, component, metric_key, metric_type, value))

metrics = pd.DataFrame(
    rows,
    columns=["timestamp", "component", "metric_name", "metric_type", "value"],
)
```

## Metrics Schema

`metrics.json` is a nested JSON object, not a CSV-like table.

```text
{
  "ts-admin-basic-info-service_cpu": [
    [1705917385, 0.3010278615219544],
    [1705917386, 0.3010278615219544]
  ]
}
```

Schema:

- Metric key: `metric_key`
- Component: `metric_key.rsplit("_", 1)[0]`
- Metric type: `metric_key.rsplit("_", 1)[1]`
- Timestamp: series entry index `0`, Unix seconds
- Value: series entry index `1`

Observed metrics:

- 383 union metric keys across all cases.
- 337 metric keys common to every case.
- 340-376 metric keys per case.
- 1 second sampling interval in sampled cases.

Metric type counts across the union:

- `cpu`: 68
- `diskio`: 67
- `error`: 26
- `latency-50`: 28
- `latency-90`: 28
- `mem`: 69
- `socket`: 69
- `workload`: 28

Interpretation hints:

- `cpu` -> reason `cpu`
- `mem` -> reason `mem`
- `diskio` -> reason `disk`
- `socket` -> reason `socket`
- `latency-*` -> reason `delay` when component-local latency leads propagation
- `error` plus trace/log evidence can support `loss` or downstream symptoms
- `workload` is usually demand/traffic context, not sufficient alone
- `istio-init_*` is a system/init signal and should normally be excluded from
  root-cause candidates.

## Logs Schema

`logs.csv` columns:

- `timestamp`
- `container_name`
- `message`

Schema:

- Timestamp: `timestamp`, Unix seconds
- Component: `container_name`
- Message: `message`

`RCAEval-Incident-001` has no logs. Log messages can contain token-like
payloads. Read the header only when inspecting schema. Do not print raw
messages or preview lines. Use counts and aggregate timings.

Chunked log query pattern:

```python
import pandas as pd

cols = ["timestamp", "container_name", "message"]
chunks = pd.read_csv(case_dir / "logs.csv", usecols=cols, chunksize=200_000)
logs = pd.concat(
    chunk[(chunk["timestamp"] >= start_ts) & (chunk["timestamp"] < end_ts)]
    for chunk in chunks
)
```

### Gateway event seconds

For `finish_alignment`, apply this to each chunk instead of collecting
messages. Use UTC epoch subtraction. Integer representations of pandas
datetimes can use different units. Keep route and event second only.
Print the number of valid rows and the epoch range before a trace scan.
If empty, check matching and timezone before reading traces again.

```python
import pandas as pd

def gateway_seconds(chunk, a, b):
    keep = chunk.timestamp.between(a, b, inclusive="left") & (chunk.container_name == "ts-ui-dashboard")
    rows = chunk.loc[keep]
    pattern = r'\[([^\]]+)\] "((?:GET|POST) /[A-Za-z0-9/_-]+) HTTP/[\d.]+" 2\d\d\b'
    parts = rows.message.str.extract(pattern)
    time = pd.to_datetime(parts[0], format="%d/%b/%Y:%H:%M:%S %z", errors="coerce", utc=True)
    sec = (time - pd.Timestamp(0, tz="UTC")).dt.total_seconds()
    good = sec.between(a, b, inclusive="left") & ((rows.timestamp - sec).abs() <= 2)
    return pd.DataFrame({"op": parts.loc[good, 1], "sec": sec.loc[good].astype("int64")})
```

### Completion histogram example

Match each exact method and path to a single service's root
`operationName`. Retain root finishes during the initial trace
comparison when a fixed step is plausible. Use unique
(traceID, spanID) entries with empty parentSpanID, positive duration
and statusCode empty, 0 or 200. Exclude incomplete spans. Compute
`finish_ms = startTimeMillis + duration / 1000`. For each route call
this on the three equal slices and compare the offsets with controls
as specified in `finish_alignment`. Here a and b are integer seconds.

```python
import numpy as np

def align(finish_ms, access_s, a, b):
    x = np.asarray(finish_ms) - a * 1000
    x = x[(x >= 0) & (x < (b - a) * 1000)]
    t = np.asarray(access_s, dtype=int) - a
    y = np.bincount(t[(t >= 1) & (t < b-a-1)], minlength=b-a)
    n = int(y.sum())
    if n < 50 or abs(len(x) - n) > max(4, n * .1):
        return None
    scores = {}
    for d in range(-500, 501, 10):
        z = ((x + d) // 1000).astype(int)
        p = np.bincount(z[(z >= 1) & (z < b-a-1)], minlength=b-a)
        scores[d] = 2 * np.minimum(y, p).sum() / (n + p.sum())
    best = max(scores.values())
    near = [d for d, score in scores.items() if score >= best - .01]
    if best >= .90 and -500 < min(near) and max(near) < 500 and max(near)-min(near) <= 100:
        return n, len(x), float(np.median(near)), round(float(best), 4), min(near), max(near)
```

### No direct pairs

An empty join cannot identify an endpoint. For a broad fixed shift,
use the original filtered `traces` from Traces Schema, **before** the
child filter. Call `gateway_seconds` on log chunks, concatenate only
the returned columns into `access` and use `align` above. Pass the
observed onset and equal width in seconds. Use only full slices within
the query. All fits are population estimates.

```python
def entry_finishes(traces, start_ms, end_ms):
    keys = ["traceID", "spanID"]
    x = traces[traces.startTimeMillis.between(start_ms, end_ms, inclusive="left")]
    x = x.dropna(subset=keys + ["serviceName", "operationName"])
    root = x.parentSpanID.isna() | x.parentSpanID.eq("")
    success = x.statusCode.isna() | x.statusCode.isin([0, 200, "0", "200", ""])
    x = x[root & success & x[keys + ["serviceName"]].ne("").all(axis=1)]
    x = x[x.operationName.astype(str).str.fullmatch(r"(?:GET|POST) /[A-Za-z0-9/_-]+")]
    owners = x.groupby("operationName").serviceName.nunique()
    x = x[x.operationName.isin(owners[owners == 1].index)].drop_duplicates(keys, keep=False)
    x = x.assign(finish=x.startTimeMillis + x.duration / 1000)
    x = x[(x.duration > 0) & (x.finish < end_ms)]
    return x.groupby(["serviceName", "operationName"]).finish.agg(list).to_dict()

def boundary_table(ends, access, onset, width):
    rows = {}
    if width < 120:
        return rows
    for (owner, op), ms in ends.items():
        sec = access.loc[access.op == op, "sec"]
        if sec.empty:
            continue
        fits = [align(ms, sec, t, t + width) for t in (onset-width, onset, onset+width)]
        if all(fit is not None for fit in fits):
            rows[owner, op] = fits
    return rows
```

Run `boundary_table(entry_finishes(traces, start_ms, end_ms), access,
onset_ms // 1000, width_ms // 1000)`. Compare only accepted three-slice
fits. A second similar step after service completion, with quiet peers,
supports a common service boundary. Missing fits leave attribution open.

## Traces Schema

A database operation recorded by a service identifies the observer.
When an application and its database compete, read
`featurization/endpoint_contrast` before scanning traces. In a single pass
over the chosen time slices pair direct calls on trace and span IDs as
strings. Compare gap P99 and stall fraction across the application's
other destinations. Use the larger of quiet P99 and five times the
quiet median as the gap threshold. Count only stalls with normal child
duration. Keep the number of pairs and compare two affected slices
with the reference. A change across independent destinations with
quiet children implicates their common caller. Verify resources there,
then compare direct database evidence. A small median shift alone
cannot exclude intermittent stalls.

`traces.csv` columns:

- `time`
- `traceID`
- `spanID`
- `serviceName`
- `methodName`
- `operationName`
- `startTimeMillis`
- `startTime`
- `duration`
- `statusCode`
- `parentSpanID`

Schema:

- Trace id: `traceID`
- Span id: `spanID`
- Parent span id: `parentSpanID`
- Timestamp: `startTimeMillis`, Unix milliseconds
- Alternate timestamp: `startTime`, Unix microseconds
- Duration: `duration`, observed as microseconds in sampled spans
- Component: `serviceName`
- Operation: `operationName`
- Status: `statusCode`

Chunked trace query pattern for an ambiguous service boundary. Use
`onset_ms` from an observed change and `width_ms` for complete quiet and
impact slices inside the query. Limit the read to those periods plus a
small margin for crossing spans, clipped to the authorized bounds.
Keep operation names through the join. A table of service P90s can
miss infrequent delays on one operation.

```python
import pandas as pd

cols = [
    "traceID", "spanID", "parentSpanID", "serviceName",
    "operationName", "startTimeMillis", "duration", "statusCode",
]
start_ms = start_ts * 1000
end_ms = end_ts * 1000
ids = {k: "string" for k in ("traceID", "spanID", "parentSpanID")}
chunks = pd.read_csv(case_dir / "traces.csv", usecols=cols, dtype=ids, chunksize=200_000)
traces = pd.concat(
    chunk[
        (chunk.startTimeMillis >= max(start_ms, onset_ms-width_ms-3000))
        & (chunk.startTimeMillis < min(end_ms, onset_ms+2*width_ms+3000))
    ]
    for chunk in chunks
)
key = ["traceID", "spanID"]
link = ["traceID", "parentSpanID"]
unique = traces.dropna(subset=key).drop_duplicates(key, keep=False)
children = unique[~traces.duplicated(link, keep=False).loc[unique.index]]
pairs = children.dropna(subset=link).merge(
    unique, left_on=link, right_on=key, suffixes=("_c", "_p"), validate="1:1"
)
pairs = pairs[(pairs.serviceName_c != pairs.serviceName_p)
              & (pairs.startTimeMillis_c >= pairs.startTimeMillis_p)
              & (pairs.duration_c > 0) & (pairs.duration_c <= pairs.duration_p)
              & (pairs.startTimeMillis_p + pairs.duration_p / 1000 < end_ms)
              & (pairs.startTimeMillis_c + pairs.duration_c / 1000 < end_ms)].copy()
pairs["gap"] = pairs.duration_p - pairs.duration_c
pairs["period"] = (pairs.startTimeMillis_p - onset_ms) // width_ms
pairs = pairs[pairs.period.between(-1, 1)]
by = ["serviceName_p", "operationName_p", "serviceName_c", "operationName_c", "period"]
groups = pairs.groupby(by)
summary = groups.size().to_frame("n")
summary["child_p50"] = groups.duration_c.median()
summary["gap_p10"] = groups.gap.quantile(.10)
summary["gap_p50"] = groups.gap.median()
summary["gap_p90"] = groups.gap.quantile(.90)
summary["gap_p99"] = groups.gap.quantile(.99)

# Compare the same direction and operation. Missing controls stay unknown.
edge = by[:-1]
quiet = pairs[pairs.period == -1].groupby(edge)
limits = quiet.gap.agg(["size", "median"])
limits["cut"] = pd.concat([quiet.gap.quantile(.99), 5 * limits["median"]], axis=1).max(axis=1)
limits["ceiling"] = pd.concat([quiet.duration_c.quantile(.99),
                                2 * quiet.duration_c.median()], axis=1).max(axis=1)
limits = limits[(limits["size"] >= 100) & (limits.cut > 0)]
q = pairs.join(limits[["cut", "ceiling"]], on=edge, validate="many_to_one")
q["stall"] = ((q.gap > q.cut) & (q.duration_c <= q.ceiling)).where(q.cut.notna())
summary["stalls"] = q.groupby(by).stall.sum(min_count=1).where(summary.n >= 100)
summary["stall_rate"] = summary.stalls / summary.n
summary["cut"] = q.groupby(by).cut.first()
```

Period -1 is quiet, 0 and 1 are the two impact slices. Check coverage.
Durations and gaps here are microseconds. Compare changes from the
same operation's quiet values. Check both the lower and upper quantile
when the median rises. A longer child with a stable gap suggests work
inside the receiver or its descendants.
In the same pass count long gaps with normal child durations per slice
as described in `endpoint_contrast`. Show a compact table of supporting
peers and counterexamples. Keep calls with multiple children for other
analyses. A missing pair is unknown.

### Direction of intermittent waits

Run on the full operation table above after resolving aliases. Keep
both directions. Show the counts and P99s for the underlying edges too.

```python
from collections import defaultdict
from itertools import combinations
from statistics import median
from math import isfinite

def wait_directions(summary):
    changes = defaultdict(list)
    for (source, _, dest, _), g in summary.groupby(level=[0,1,2,3]):
        g = g.sort_index()
        if list(g.index.get_level_values("period")) != [-1,0,1] or source == dest:
            continue
        if not all(map(isfinite, g[["n","cut","stalls","gap_p99"]].to_numpy().flat)):
            continue
        if min(g.n) < 100 or min(g.cut) <= 0:
            continue
        base, *event = g.stalls / g.n
        if (min(g.stalls.iloc[1:]) >= 5 and max(event) <= .4
                and min(event) >= max(base+.03, 3*base)
                and (g.gap_p99.iloc[1:] > 2*g.cut.iloc[1:]).all()):
            changes[source, dest].append(median(event) - base)
    peers = defaultdict(dict)
    for (source, dest), values in changes.items():
        peers["incoming", dest][source] = peers["outgoing", source][dest] = median(values)
    result = []
    for (direction, owner), rates in sorted(peers.items()):
        same = set()
        for a, b in combinations(rates, 2):
            if max(rates[a], rates[b]) <= 1.5 * min(rates[a], rates[b]):
                same.update([a, b])
        if same:
            result.append((direction, owner, sorted(same)))
    return result
```

Use traces to separate root cause from propagation: an early component-local
resource anomaly is stronger RCA evidence than downstream spans that become slow
only after the dependency path is affected.

## Possible Root-Cause Components

Use these canonical component names:

- `ts-admin-basic-info-service`
- `ts-admin-order-service`
- `ts-admin-route-service`
- `ts-admin-travel-service`
- `ts-admin-user-service`
- `ts-assurance-mongo`
- `ts-assurance-service`
- `ts-auth-mongo`
- `ts-auth-service`
- `ts-avatar-service`
- `ts-basic-service`
- `ts-cancel-service`
- `ts-config-mongo`
- `ts-config-service`
- `ts-consign-mongo`
- `ts-consign-price-mongo`
- `ts-consign-price-service`
- `ts-consign-service`
- `ts-contacts-mongo`
- `ts-contacts-service`
- `ts-execute-service`
- `ts-food-map-mongo`
- `ts-food-map-service`
- `ts-food-mongo`
- `ts-food-mysql`
- `ts-food-service`
- `ts-inside-payment-mongo`
- `ts-inside-payment-service`
- `ts-news-service`
- `ts-notification-mongo`
- `ts-notification-service`
- `ts-order-mongo`
- `ts-order-other-mongo`
- `ts-order-other-service`
- `ts-order-service`
- `ts-payment-mongo`
- `ts-payment-service`
- `ts-preserve-mongo`
- `ts-preserve-other-mongo`
- `ts-preserve-other-service`
- `ts-preserve-service`
- `ts-price-mongo`
- `ts-price-service`
- `ts-rebook-service`
- `ts-route-mongo`
- `ts-route-plan-service`
- `ts-route-service`
- `ts-seat-service`
- `ts-security-mongo`
- `ts-security-service`
- `ts-station-mongo`
- `ts-station-service`
- `ts-ticket-office-mongo`
- `ts-ticket-office-service`
- `ts-ticketinfo-service`
- `ts-train-mongo`
- `ts-train-service`
- `ts-travel-mongo`
- `ts-travel-plan-service`
- `ts-travel-service`
- `ts-travel2-mongo`
- `ts-travel2-service`
- `ts-ui-dashboard`
- `ts-user-mongo`
- `ts-user-service`
- `ts-verification-code-service`
- `ts-voucher-mysql`
- `ts-voucher-service`

Do not output `istio-init` as the root-cause component unless the user explicitly
asks for system/init container analysis and the evidence is direct.

## Possible Root-Cause Reasons

Use exactly one of:

- `cpu`
- `delay`
- `disk`
- `loss`
- `mem`
- `socket`

Normalize reason wording as:

- CPU saturation -> `cpu`
- Network latency -> `delay`
- Disk I/O overload -> `disk`
- Packet loss -> `loss`
- Memory/OOM -> `mem`
- Socket error -> `socket`
