# OpenRCA Bank L1 Knowledge

Before narrowing to an outage, check for **short allocations** in
the first host metric pass. For every host and mount show any
`FSCapacity` jump of at least ten percentage points with recovery,
including a single high point. Keep raw timestamps. Reconstruct
100 × `FSUsedSpace` / (`FSUsedSpace` + `FSAvailableSpace`) at their
own paired times. Check peaks up to 120 seconds apart using
`featurization/paired_activity`. Show the last normal, peak and
return on both clocks. If accounting agrees, narrow onset to the
intersection of both brackets. Keep this event separate from a
later outage. Do not hide it in five-minute averages or a top-K
of unrelated KPIs.

Separate a **standing** full mount from a new change. Check its own
used and free history as well as the percentage. Even a reading of
100% throughout cannot date the event. Check for new write failures,
allocation attempts or an affected service depending on that mount.
If transactions succeed and the strongest local signal is a standing
level without such support, open `featurization/synchronous_waits`
and check incoming waits before ranking. In one trace scan retain
parent minute, callers and receiver. Print only isolated maximum gaps
above the control cutoff, with count, P90 and distinct callers within
two seconds. Look for repetitions on independent traces even if the
ordinary calls stay fast. Missing trace coverage cannot dismiss a
storage issue. Keep a verified new capacity event in contention.

## Telemetry Directory Structure

```text
Bank/
  query.csv
  telemetry/
    2021_03_04/
      metric/metric_container.csv
      metric/metric_app.csv
      log/log_service.csv
      trace/trace_span.csv
    2021_03_05/
      metric/
      log/
      trace/
    ...
    2021_03_25/
      metric/
      log/
      trace/
```

Observed date partitions:

- `2021_03_04`
- `2021_03_05`
- `2021_03_06`
- `2021_03_07`
- `2021_03_09`
- `2021_03_10`
- `2021_03_12`
- `2021_03_23`
- `2021_03_24`
- `2021_03_25`

Every diagnosis should first convert the requested window to Asia/Shanghai
local dates and open only the overlapping `telemetry/YYYY_MM_DD/...` partitions.
The dataset is about 27 GB total. Per date partition, metrics are about
83-101 MB, logs are about 73-945 MB, and traces are about 536 MB-2.5 GB.

## Timestamp Rules

- Metrics: `timestamp` is Unix epoch seconds.
- Logs: `timestamp` is Unix epoch seconds.
- Traces: `timestamp` can be Unix seconds or milliseconds depending on the file.
- `network_anomalies.csv`: timestamp columns are Asia/Shanghai datetime strings.
- Directory names are Asia/Shanghai local dates.
- Observed metric range: `2021-03-04 00:00:00+08:00` through
  `2021-03-25 23:59:00+08:00`.

Before scanning a trace partition, compare several raw timestamps to its date.
For ten-digit epochs use seconds directly. For thirteen digits convert the
window to milliseconds. Verify that the decoded date agrees, allowing for
spans near midnight. Check again if the filtered count is zero. Trace files
can contain spans just outside the local date partition boundary, so include
adjacent partitions when a query window touches midnight.

For a slowdown or uncertain resource cause, include KPIs ending in
`_TotalTcpConnNum` for **all** hosts in the first metric pass. Compare
with each host's previous levels and same-role peers, retaining sharp
decreases as well as increases. A fall by half in two samples on one
replica while a peer stays active calls for
`featurization/replica_interruption`. In one pass over `log_service.csv`
count **all log rows** by host and minute before filtering messages.
Look for a local gap and recovery. Use the first drop in log activity
to time the event. Check the connection counts inside the gap and the
last few log times before it. A peer taking traffic may look busier
than the isolated host. Do this before settling on a standing resource
difference or a smaller change on another host.

When the first few minutes lack enough history, check for a gradual
return from an early imbalance. Use only in-window data. Screen
connections separately, before truncating the table of other KPIs.
For each flagged pair, stream `trace/trace_span.csv` once. Preserve
activity counts per minute and the unique direct links for boundary
waits. Some components have no log stream. A trace activity drop can
still be visible there. Compare the final ten minutes as a provisional
recovery control with the first ten minutes. Show the actual low
readings, peer highs, both controls, trace counts and the return.
Apply the early check in `featurization/replica_interruption`. Compare
a later resource spike against the earlier impact before deciding.

Compact connection example for whole-minute windows of at least
twenty minutes. Reuse the in-window infrastructure table `metrics`
from the first pass. Skip conflicting, missing or unstable controls.

```python
import pandas as pd

g = metrics.loc[metrics.timestamp.between(start_ts, end_ts, inclusive="left")
                & metrics.kpi_name.str.endswith("_TotalTcpConnNum", na=False)].copy()
g["minute"] = (g.timestamp - start_ts) // 60
g["value"] = pd.to_numeric(g.value, errors="coerce")
g = g[g.groupby("cmdb_id").kpi_name.transform("nunique") == 1]
g = g.drop_duplicates(["cmdb_id", "minute"], keep=False)
g = g[g.value.between(0, float("inf"), inclusive="left")]
last = (end_ts - start_ts) // 60
low, high = {}, {}
for name, rows in g.groupby("cmdb_id"):
    role = name.rstrip("0123456789")
    x = rows.set_index("minute").value.sort_index()
    tail = x[x.index >= last - 10]
    if last < 20 or not role or role == name or len(tail) < 5:
        continue
    base = tail.median()
    if base < 20 or not tail.between(base / 2, base * 2).all():
        continue
    early = x[x.index < 10]
    if (early <= base / 4).sum() >= 2:
        low[name] = (role, base, early.to_dict())
    if (early >= base * 1.25).sum() >= 2:
        high[name] = (role, base, early.to_dict())
candidates = [(a, b) for a in low for b in high if a != b and low[a][0] == high[b][0]]
for a, b in candidates:
    print(a, low[a][1:], b, high[b][1:])
```

## Metrics Schema

### metric_container.csv

Long-format infrastructure metric table.

Columns: `timestamp`, `cmdb_id`, `kpi_name`, `value`.

Illustrative row

```text
timestamp=1614787200
cmdb_id=Tomcat04
kpi_name=OSLinux-CPU_CPU_CPUCpuUtil
value=26.2957
```

Observed scale across all date partitions: 12,218,094 rows, 18 infrastructure
components, 497 KPI names.

Infrastructure components:

- Gateways: `IG01`, `IG02`, `MG01`, `MG02`
- Apache: `apache01`, `apache02`
- Tomcat: `Tomcat01`, `Tomcat02`, `Tomcat03`, `Tomcat04`
- MySQL: `Mysql01`, `Mysql02`
- Redis: `Redis01`, `Redis02`
- Docker hosts: `dockerA1`, `dockerA2`, `dockerB1`, `dockerB2`

Important KPI families:

- CPU: names containing `CPU`, `Cpu`, `CPULoad`, `CpuPercent`, `used_cpu`
- Memory: `MEM`, `Mem`, `Memory`, `HeapMemory`, Redis `used_memory`, `maxmemory`
- Disk I/O: `LOCALDISK`, `DSK`, `Disk`, MySQL/Innodb read/write/fsync metrics
- Disk space: `FILESYSTEM`, `FSCapacity`, `FSAvailableSpace`, `FSUsedSpace`
- Network: `NETWORK`, `Network`, `TCP`, `NET`, NTP offset metrics
- JVM/Tomcat: `JVM`, `Tomcat-Threads`, `Tomcat-Requests`, `Tomcat-Sessions`
- MySQL: `Mysql-MySQL_3306_*`, `Innodb*`, `ThreadsRunning`, `SlowQueries`
- Redis: `redis-Redis_6379_*`
- Container runtime: `Container-DOCKER_CONTAINER_*`

When writes and occupancy rise together, compare their duration and
recovery with `rank_candidates/storage_contrast`. Check the same mount
and device, `CPUWio`, comparable hosts and memory observations. If queue
depth or wait time is unavailable, keep it unknown and rely on measured
activity. Do not manufacture a sharper time than the capacity samples.

For disk activity use `featurization/paired_activity` in **both** directions.
Check `DSKRead` with `DSKRTps` and `DSKWrite` with `DSKWTps` on the same
device, then check host `CPUWio` and recovery. Keep the observed direction
in the evidence. This profile's only I/O pressure category is
`high disk I/O read usage` for either read or write pressure, as in the
reason mapping below. Do not describe writes as measured reads.
Compare I/O pressure with genuine `high disk space usage`. Temporary
writes can move occupancy slightly on a filesystem with ample free
space. Inspect the fraction occupied, the magnitude of allocation and
cleanup, available space and whether wait time rises with operations.

### metric_app.csv

Wide-format transaction KPI table.

Columns: `timestamp`, `rr`, `sr`, `cnt`, `mrt`, `tc`.

Illustrative row

```text
timestamp=1614787440
tc=ServiceTest1
rr=100.0
sr=100.0
cnt=22
mrt=53.27
```

Observed scale across all date partitions: 130,743 rows, 11 transaction IDs,
and 4 KPI columns.

Transaction IDs:

- `ServiceTest1`
- `ServiceTest2`
- `ServiceTest3`
- `ServiceTest4`
- `ServiceTest5`
- `ServiceTest6`
- `ServiceTest7`
- `ServiceTest8`
- `ServiceTest9`
- `ServiceTest10`
- `ServiceTest11`

For algorithms expecting long format, melt `rr`, `sr`, `cnt`, and `mrt` into
`metric_name` and `value` with entity column `tc`.

Operational interpretation for diagnosis:

- `rr`: request rate or request ratio KPI.
- `sr`: success rate KPI.
- `cnt`: request count.
- `mrt`: mean response time / latency KPI.

Use `metric_app.csv` for symptom selection. High `mrt`, low `sr`, low `rr`, or
abnormal `cnt` identify the impacted transaction, then use infrastructure
metrics/logs/traces to find the component and reason.

## Logs Schema

### log_service.csv

Raw service logs.

Columns: `log_id`, `timestamp`, `cmdb_id`, `log_name`, `value`.

Illustrative row

```text
timestamp=1614787201
cmdb_id=Tomcat01
log_name=gc
value=[GC (CMS Initial Mark) ...]
```

`timestamp` is epoch seconds. `cmdb_id` is a component such as `Tomcat01`.
`log_name` acts as a template/source category. `value` is the message text.

### log_service_with_datetime.csv

Present only on `2021_03_07`, `2021_03_10`, and `2021_03_24`.

Columns: `log_id`, `timestamp`, `datetime`, `datetime_str`, `cmdb_id`,
`log_name`, `value`.

This file duplicates raw service logs and adds Asia/Shanghai datetime columns.
Prefer `timestamp` for filtering and `datetime_str` only for display.

### network_anomalies.csv

Present only on `2021_03_07`, `2021_03_09`, `2021_03_10`, `2021_03_12`, and
`2021_03_24`.

Columns: `start_time`, `end_time`, `first_anomaly_time`, `component_type`,
`anomaly_component`, `log_count`, `avg_count`, `ratio`,
`historical_log_count`, `other_components`.

Compare `first_anomaly_time` with the first independent symptom and
`log_count` with the historical baseline for the same component type.

Treat this as log-derived telemetry evidence, not as a final label. Cross-check
it against raw metrics, raw logs, and traces before ranking a root cause.

Log files are large. Always stream with selected columns, for example
`["timestamp", "cmdb_id", "log_name", "value"]`, and filter by timestamp while
reading chunks.

## Traces Schema

`trace/trace_span.csv` columns: `timestamp`, `cmdb_id`, `parent_id`,
`span_id`, `trace_id`, `duration`.

Illustrative row

```text
timestamp=1614787199628
cmdb_id=dockerA2
parent_id=example-parent
span_id=example-child
trace_id=example-trace
duration=19
```

The example uses milliseconds. In other partitions start times are rounded
to seconds while `duration` still appears to be in milliseconds. For coarse
starts, use ID-linked duration comparisons or counts. Do not subtract
overlapping intervals at finer precision than the clock can resolve.
`parent_id` links spans to parent spans; there are no operation or status code
columns. Use traces for latency burden, topology/propagation direction, and
component involvement. For a 10-30 minute window, stream only selected columns:
`["timestamp", "cmdb_id", "parent_id", "span_id", "trace_id", "duration"]`.

If latency and loss compete, open `featurization/boundary_wait` before
reading the daily trace. Keep all six fields for a single parent-child
join. Check **incoming gaps** by receiving replica and parent minute.
Show pair count, P25, median and P90, including siblings and recovery.
Mixed operations can leave the median of raw span durations almost
unchanged during a large boundary delay. Traffic may shift to another
replica under a sustained delay. Low volume alone cannot establish loss.

If transactions still succeed and resource differences are mostly
pre-existing, check `featurization/synchronous_waits` before settling
on a busy host. During the same trace scan print **maximum** gap, P90
and count per receiver and parent minute. Compare isolated maxima on
different traces from multiple callers within two seconds. A five-minute
P99 can miss all of them. For the join, project the parent table without
its own parent ID and rename `span_id` to `parent_id`. Merge once using
only `on=["trace_id","parent_id"]`, with validated unique parent keys.

## Root Cause Components And Reasons

Default root-cause component candidates are the observed infrastructure
components plus transaction IDs when the evidence only supports an impacted
transaction:

`IG01`, `IG02`, `MG01`, `MG02`, `apache01`, `apache02`, `Tomcat01`,
`Tomcat02`, `Tomcat03`, `Tomcat04`, `Mysql01`, `Mysql02`, `Redis01`,
`Redis02`, `dockerA1`, `dockerA2`, `dockerB1`, `dockerB2`, and
`ServiceTest1` through `ServiceTest11`.

The background document lists these allowed root-cause reasons:

- high CPU usage
- high memory usage
- network latency
- network packet loss
- high disk I/O read usage
- high disk space usage
- high JVM CPU load
- JVM Out of Memory (OOM) Heap

Reason mapping hints:

- CPU metrics with early high magnitude -> high CPU usage.
- JVM CPU load metrics or Tomcat/JVM CPU metrics -> high JVM CPU load.
- Heap memory / GC / OOM-like log evidence -> JVM Out of Memory (OOM) Heap.
- Memory usage metrics on OS/container/Redis/MySQL -> high memory usage.
- LOCALDISK/DSK read/write or Innodb read/write/fsync pressure -> high disk I/O read usage.
- Filesystem capacity/free/used anomalies -> high disk space usage.
- Network TCP/error/packet/drop/latency evidence or trace duration inflation -> network latency or packet loss.

## Efficient Query Pattern

For a time range like `2021-03-07 16:30:00 to 16:45:00`:

1. Parse the start and end in Asia/Shanghai.
2. Convert metrics/log bounds to epoch seconds.
3. Probe trace timestamps and express both bounds in the observed unit.
4. Open only `telemetry/2021_03_07/...` unless the window crosses midnight.
5. Use CSV streaming and selected columns for logs/traces.
6. Melt `metric_app.csv` if the algorithm expects long-format metrics.

Never load all 27 GB or all date partitions for a single incident window.

## Benchmark Output Reminder

When the prompt asks for a machine-readable final answer, return only one JSON
object with string rank keys `"1"` through `"5"`. Each ranked object should
contain:

- `root cause occurrence datetime`
- `root cause component`
- `root cause reason`

Include Top2-Top5 when evidence supports plausible alternatives. Omit
unsupported ranks instead of adding placeholders.
