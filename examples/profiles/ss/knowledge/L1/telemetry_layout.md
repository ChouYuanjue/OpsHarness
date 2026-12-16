# RCAEval Sock Shop L1 Knowledge

The dataset is the RCAEval Sock Shop (`ss`) benchmark. Use canonical component
names exactly as written in telemetry, including hyphens such as `front-end` and
`carts-db`.

For stalls without a clear local resource cause, start with the
**Paired log query pattern** below. Adapt it in the first log scan
to compute a paired table per operation. Collect 2xx POST /register ↔ Register,
/cards ↔ PostCard, /addresses ↔ PostAddress and unrelated GET /catalogue.
Slide a three-minute window by one minute from the query start. For the
strongest covered window print this numeric diagnostic line per route
before deciding between service and database. Use zero-based start minute.

`route_gap /path minute outer_n inner_n outer_1s inner_900ms bound`

Count external calls ≥1000 ms and internal calls ≥900 ms. Compute
`bound = max(0, outer_1s - inner_900ms - max(0, outer_n - inner_n))`.
Check volumes, fast calls, retries and quiet controls in
`featurization/route_gap`. On two comparable routes with bound ≥3% of
the larger count, a database-only explanation leaves additional waits
outside the methods unexplained. Test the shared service boundary.
For a uniform shift use the median comparison below instead.

## Telemetry Directory Structure

```text
ss/
  RCAEval-Incident-001/
    metrics.json
    logs.csv
  RCAEval-Incident-002/
    metrics.json
    logs.csv
  ...
  RCAEval-Incident-090/
    metrics.json
    logs.csv
```

Observed scale:

- 90 incident directories.
- 90 `metrics.json` files, about 4.9 to 5.7 MB each.
- 90 `logs.csv` files, about 9.7 to 23.6 MB each.
- No trace files were observed.

For a diagnosis window, select incident directories by `time_range_seconds` in `data_manifest.json`.
Then open only the overlapping incident's `metrics.json` and `logs.csv`. Do not
scan every case once the time window maps to one or a small number of incidents.

## Timestamp Rules

- Metrics: Unix epoch seconds.
- Logs: Unix epoch seconds.
- Benchmark display/output convention: UTC+8 (`Asia/Shanghai`).
- Observed metric range: `2024-01-19 00:30:59+08:00` through
  `2024-01-21 23:00:03+08:00`.

When a user gives a human-readable time without an explicit timezone, interpret
it as UTC+8 for this dataset. Convert to Unix seconds before filtering
telemetry. When returning `root cause occurrence datetime`, format in UTC+8.

## Metrics Schema

Each `metrics.json` is a JSON object:

```text
metric_key -> [[timestamp, value], [timestamp, value], ...]
```

Sample key and values from `RCAEval-Incident-001/metrics.json`:

```text
metric_key=carts_cpu
series[0]=[1705595459, 1.163246627046251]
series[1]=[1705595460, 1.1396426629003098]
```

Schema binding:

- Timestamp: `series[i][0]`
- Metric value: `series[i][1]`
- Metric name: JSON object key, for example `carts_cpu`
- Component: `metric_key.rsplit("_", 1)[0]`, for example `carts`
- Metric type: `metric_key.rsplit("_", 1)[1]`, for example `cpu`

Use `rsplit("_", 1)`, not hyphen splitting. Component names such as `front-end`
and `orders-db` are canonical component IDs.

Observed metric categories:

- `cpu`: 15 keys, CPU usage. Amplitude alone cannot distinguish
  saturation from processing extra connections.
- `mem`: 16 keys, memory/OOM evidence.
- `diskio`: 12 keys, disk I/O evidence.
- `socket`: 16 keys, socket/network error evidence.
- `latency-50`: 7 keys, median service latency symptom.
- `latency-90`: 7 keys, tail service latency symptom.
- `error`: 6 keys, service error symptom, often zero-baseline.
- `workload`: 7 keys, request/load context.

There are 86 unique metric keys globally, but each case has only 74 to 82 keys.
Some error and diskio series are absent in many cases or have short series.
Always handle missing keys and unequal series lengths.

If both CPU and socket counts rise, compare their **local transitions**.
Use `tools/featurization/compact_evidence/README.md` before ranking.
A connection count can start high, settle and rise again. The first high
value in the entire file does not locate a new event. Use the three
two-minute bins immediately before a sustained step as reference.
Print the socket gain, largest peer gain across all covered services,
workload range and both raw transition times together.

Search the step bin and one adjacent bin on either side. Require three
seconds below the socket threshold followed by three seconds at or above
it (reference plus the larger of three and half the reference). For CPU
check the crossing from at most twice the baseline to above it. Missing
or duplicate seconds and multiple crossings leave the order unresolved.
If both stay high, check the card's isolated sustained step test. Under
stable demand, an isolated connection step with no earlier CPU pressure
supports socket ahead of CPU. Check restarts, retries, pooling and local
disk activity too. Tied sample times cannot prove causal order.

When CPU and memory grow together check for a restart before inferring
OOM. Compare `diskio` coverage by second with memory coverage, preserving
observed zeros. Look for fresh initialization and startup messages, then
compare the last minute **before** startup with other services. Follow
`featurization/compact_evidence` for evidence on either side of a restart.
Temporary memory growth can reflect two overlapping instances. If a
previously regular disk series alone stops around the disruption, test
storage pressure alongside memory and CPU. A collection gap is ambiguous.
Check direct errors and distinguish a missing interval from a quiet device.

## Logs Schema

Each incident has one `logs.csv`:

```text
timestamp,container_name,message
```

Sample rows:

```text
timestamp=1705595459
container_name=catalogue
message=ts=2024-01-18T16:30:59Z caller=logging.go:36 method=List tags= order=id pageNum=1 pageSize=10 result=9 err=null took=2.003432ms
```

```text
timestamp=1705595459
container_name=front-end
message=GET /catalogue 200 6.159 ms - -
```

Use `timestamp` for time filtering, `container_name` as the component/entity,
and `message` as the log text. Logs can be large. Read with `usecols` and
chunks, filtering by timestamp while streaming.

For slow requests check `featurization/route_gap` **before filtering**
to a single container. In one pass group 2xx access times and internal
`took` (ns, µs, us, ms, s) by method, owner and minute. Match POST
/register with Register, /addresses with PostAddress and /cards with
PostCard when volumes agree. Check GET /catalogue as a control.
Report failures separately. Avoid dumping raw messages.

- For each rolling three-minute interval compare outer_n and inner_n,
  medians, P90, fractions reaching 100 ms and 1 s. For each stream count
  fast calls within twice its quiet P90. If many fast calls persist next
  to severe stalls and falling throughput, check loss before fixed delay.
  A slow peak at a round duration can hide a mixture of fast and slow calls.
- Check whether at least two routes have a larger increase in one-second
  stalls outside than inside (excess_pp). For plausible one-to-one calls,
  count outer_1s (≥1 s) and inner_900ms (≥900 ms). Show
  `outer_1s - inner_900ms - max(0, outer_n - inner_n)` per route.
  If substantial extra stalls persist with unrelated traffic stable,
  check the common service boundary ahead of its database. Check retries
  and missing logs first. For uniformly slower calls compare both median
  changes as described in the card.

## Components

Observed metric components:

- `carts`
- `carts-db`
- `catalogue`
- `catalogue-db`
- `front-end`
- `istio-init`
- `orders`
- `orders-db`
- `payment`
- `queue-master`
- `rabbitmq`
- `rabbitmq-exporter`
- `session-db`
- `shipping`
- `user`
- `user-db`

`istio-init` and `rabbitmq-exporter` are supporting runtime/instrumentation
components observed in metrics. Treat them cautiously as root-cause components:
prefer an application service or datastore if its own resource/fault metric
explains downstream symptoms earlier.

## Root-Cause Reasons

The external background document defines the normalized reason labels:

- `cpu`: CPU saturation.
- `delay`: network latency or service latency delay.
- `disk`: disk I/O fault.
- `loss`: packet loss or network loss.
- `mem`: memory exhaustion or OOM.
- `socket`: socket error.

Prefer direct resource/fault metrics for the primary component:

- CPU faults: early large change in `<component>_cpu`.
- Memory faults: early large change in `<component>_mem`.
- Disk faults: early large change in `<component>_diskio`.
- Socket faults: early large change in `<component>_socket`.
- Delay faults: direct latency jump on the component plus downstream latency or
  log latency symptoms.
- Loss faults: network/socket/error symptoms with timing before downstream
  service errors.

## Efficient Window Query Pattern

Metrics for one case are small enough to load once after selecting the case:

```python
import json

with open(case_dir / "metrics.json") as f:
    metrics = json.load(f)

rows = []
for metric_key, series in metrics.items():
    component, metric_type = metric_key.rsplit("_", 1)
    for ts, value in series:
        if start_ts <= int(ts) < end_ts:
            rows.append((int(ts), component, metric_key, metric_type, float(value)))
```

### Paired log query pattern

For intermittent waits keep both streams in the same scan. With
`case_dir` set to the authorized incident directory and epoch seconds
for both bounds, the following prints compact counts. Preserve the
minute buckets for control and latency checks.

```python
import csv, re
from collections import defaultdict

pairs = {"/register":"Register", "/cards":"PostCard", "/addresses":"PostAddress"}
scale = {"s":1000, "ms":1, "µs":.001, "us":.001, "ns":.000001}
access = re.compile(r"\b(GET|POST) (/[-a-z]+)(?:\?\S*)? 2\d\d (\d+(?:\.\d+)?) ms\b")
method = re.compile(r"\bmethod=(\w+)\b.*?\btook=(\d+(?:\.\d+)?)(ms|µs|us|ns|s)\b")
bins = defaultdict(lambda: defaultdict(list))
with (case_dir / "logs.csv").open() as f:
    for row in csv.DictReader(f):
        ts = int(row["timestamp"])
        if not start_ts <= ts < end_ts:
            continue
        owner, msg = row["container_name"], row["message"]
        minute = (ts - start_ts) // 60
        if (a := access.search(msg)) and (
            (a[1] == "POST" and a[2] in pairs) or (a[1], a[2]) == ("GET", "/catalogue")
        ):
            bins[owner, a[2]][minute].append(float(a[3]))
        elif (b := method.search(msg)) and b[1] in pairs.values():
            bins[owner, b[1]][minute].append(float(b[2]) * scale[b[3]])

def sample(x, i):
    blocks = [x.get(j, []) for j in range(i, i+3)]
    return [v for block in blocks for v in block] if min(map(len, blocks)) >= 5 else []

for (gate, path), outer in bins.items():
    for (service, op), inner in bins.items():
        if pairs.get(path) != op or gate == service:
            continue
        print("owners", gate, path, service, op)
        for i in range((end_ts - start_ts)//60 - 2):
            a, b = sample(outer, i), sample(inner, i)
            n, m = len(a), len(b)
            if min(n,m) < 100 or 20*abs(n-m) > m:
                continue
            x, y = sum(t >= 1000 for t in a), sum(t >= 900 for t in b)
            print("route_gap", path, i, n, m, x, y, max(0, x-y-max(0,n-m)))
```

The counts test a proposed mapping. Check a quiet interval, two
independent routes on the same service, and the gateway's `/catalogue`
control in `bins`. Inspect failed requests separately. Avoid interpreting
the bound when retries or log coverage could explain the mismatch.
Use raw onset times for the answer. Overlapping intervals share calls.
