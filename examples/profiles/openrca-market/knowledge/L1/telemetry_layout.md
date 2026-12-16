# OpenRCA Market L1 Knowledge

It contains two partitions, `cloudbed-1` and `cloudbed-2`. Treat them as
independent deployments with the same schema. Do not mix telemetry across
cloudbeds unless the user explicitly asks for a cross-cloudbed comparison.

On the first container pass retain the **final sample** separately
(`end - 60` seconds, never `end`). Medians can hide a new event even
when service success stays high. Before choosing a busy node, use
`featurization/paired_activity` to test each pod's total and user CPU
and same-device read or write MB and operations. Each must exceed
twice the larger of its preceding P90 and previous reading. Require
gains of 1024 MB for I/O or five seconds in both CPU channels.
Print the service, supporting pods / declared pods, hosts and paired
values for any strict majority of at least two replicas. Compare this
with unrelated node shifts even when only the component is requested.
One sample cannot establish duration or recovery.

For an unspecified symptom, check **all pods** on the first container
scan, before selecting the slowest endpoint or a single restart.
Use `featurization/replica_scope` to compare independent episodes.
For each shared rise print the minute, pods affected / declared,
nodes, RSS, working-set and total gains as points of the limit. Check
whether the same pods changed process start time. Keep a broad rise
in contention even when a different service has a latency spike.

For a resource question or an unspecified symptom, include
`system.io.avg_q_sz` in **the first node scan**. For each node print
the longest consecutive queue run at or above 1 (start, length, minimum,
two values after). Missing minutes break a run. Check short runs even
when service success stays high. For two or more minutes, open
`tools/rank_candidates/storage_contrast/README.md` before ranking.
Print a row for the event and its strongest rival. Use the comparison
below even when only the component is requested.

When two failures are reported, use `rank_candidates/competing_groups`
to compare complete explanations. For storage, test the container
layer with `featurization/paired_activity` before assigning a node
cause. For each direction pair volume and operations on the same device.
Two non-overlapping bursts on the same service can be distinct failures.
Show the pod counts and observed directions on the original minute grid.
A shared stall across replicas can
leave a different episode unexplained. If an alternative begins at the
last observation, compare successful RPC completion times across replicas
with the first timeout logs and live peers. Keep recovery unknown.
Before opening a large trace for this comparison, use
`featurization/common_callers`. In one pass keep all nine columns
for in-window RPCs. Compare both operations on the same caller pods.
Trace starts are milliseconds and RPC durations are microseconds.

`query.csv` files were counted but not opened during setup to avoid accidental
label leakage.

## Telemetry Directory Structure

```text
Market/
  cloudbed-1/
    query.csv
    telemetry/
      2022_03_20/
        metric/metric_service.csv
        metric/metric_container.csv
        metric/metric_runtime.csv
        metric/metric_node.csv
        metric/metric_mesh.csv
        log/log_service.csv
        log/log_proxy.csv
        trace/trace_span.csv
      2022_03_21/
        metric/
        log/
        trace/
  cloudbed-2/
    query.csv
    telemetry/
      2022_03_20/
        metric/
        log/
        trace/
      2022_03_21/
        metric/
        log/
        trace/
```

Observed source sizes:

- Entire dataset: about 24 GB.
- Per cloudbed/date metrics: about 557-632 MB.
- Per cloudbed/date logs: about 3.7-4.6 GB.
- Per cloudbed/date traces: about 1.3 GB.

For any diagnosis window, first choose the cloudbed and convert the requested
window to Asia/Shanghai local dates. Open only the overlapping
`cloudbed-*/telemetry/YYYY_MM_DD/...` partitions.

## Timestamp Rules

- Metrics: `timestamp` is Unix epoch seconds.
- Logs: `timestamp` is Unix epoch seconds.
- Traces: `timestamp` is Unix epoch milliseconds.
- Directory names are Asia/Shanghai local dates.
- Observed metric time range: `2022-03-20 00:00:00+08:00` through
  `2022-03-21 23:59:00+08:00`.

For trace filtering, multiply second-based window bounds by 1000.

## Metrics Schema

### Checking a storage contender

In one node pass retain `system.io.avg_q_sz`,
`system.io.await`, `system.io.util`, `system.io.r_s`, `system.io.w_s`,
`system.io.r_await`, `system.io.w_await`, `system.cpu.iowait` and
`system.mem.free`, `system.mem.used`, `system.mem.total`. Check
`system.disk.used`, `system.disk.free`, `system.disk.total` and
`system.disk.pct_usage` together. Use `system.mem.used` for this
temporary footprint check. The real-used series has its own cadence.
For each qualifying interval print the direction, minimum wait, change
in I/O wait vs the largest peer change (try offsets −1, 0, +1 minute),
free memory drop, used memory shift, disk percentage point change and
recovery. Before calling a write burst an I/O fault, print used plus free,
flag off-scale rows and compare the ramp and release on like totals.
If both edges match the write queue, test space consumption first.
Check container placement and activity before assigning a cause.
Compare any CPU rival on its own interval. A later CPU rise still high
at the right edge has unobserved recovery. If a separate host has a
bounded queue burst, exceptional local wait and reversible memory and
occupancy changes, prefer that location over open-ended load unless
workload or impact evidence favors the CPU change. Keep both candidates.

### Host CPU changes

For each node compare the middle of the window to both flanks. With
quiet services, check `system.cpu.pct_usage`, `system.cpu.user` and
`system.load.1` by minute before focusing on a busy container.
Use `featurization/resource_plateau` to check a new sustained CPU load
versus an isolated spike. Report the start, consecutive sample count and
recovery. Check container CPU on the same node and compare I/O wait.

### Separate resource changes from service outages

When the symptom is unspecified, **before narrowing to a slow service**,
check every node for a drop and recovery in `system.mem.free` in the first
pass over `metric_node.csv`. Align `system.mem.real.used` only at observed
times. Use `anomaly_time_detection/symptom_episodes` when a change lasts
several minutes. Show one short row per affected node with its onset,
free decline, actual used gain and recovery next to service impact times.
If memory recovers before a different host shows transport errors, test
both episodes independently. A measured node allocation can explain a
resource incident even when service KPIs remain stable. Verify cache and
container usage. Compare confidence in the requested fields for each.

### Initial transport comparison

Compare **coverage** on the small service and node tables first.
For each candidate interval print request count, mean latency and
success together. A sparse interval can hide widespread impact. Even
100% success can describe only the few recorded responses. For a joint
receive-error and retransmission run, open `featurization/datagram_errors`
and check volume and latency against prior and recovery on the same
service. Check two adjacent minutes with at most a tenth of ordinary
volume and at least tenfold mean latency. Use the large trace for this
comparison only if the joint host and service changes warrant it or
another question still requires a trace. Compare the scope with any
earlier CPU surge. Keep evidence
for time and cause separate from uncertainty about the exact container.

For unexplained stalls, include the following five columns from
`metric_node.csv` in the first metric pass, before a large trace.
Report intervals of nonzero UDP receive errors by node and compare
retransmission changes, even when pod drop counters are quiet.
Look at the last minute separately if recovery is outside the window.
Check for aligned resets and slower operations before ranking causes.

For a transport failure check `featurization/datagram_errors`. Keep
`system.net.udp.in_datagrams`, `system.net.udp.in_errors`,
`system.net.udp.rcv_buf_errors`, `system.net.packets_in.error` and
`system.net.tcp.retrans_segs` together by node and minute. A container
drop gauge can stay at zero during an incident with host receive errors.
Even if packet input errors are zero, compare sustained UDP errors without
buffer pressure and TCP retransmissions to at least two peers with UDP
traffic. Check the isolated-error branch for possible corruption.
Check the actual pod placements in the window. Do not infer a particular
container from a host signal alone.

When these errors compete with an earlier CPU or latency episode, check
retransmission share (`tcp.retrans_segs / tcp.out_segs` under `system.net`)
and rate together. For a sustained joint rise with packet input errors
use the interruption check in `featurization/datagram_errors`. In the
same trace pass count all recorded spans by start minute and service
(strip only the final numeric replica suffix). Compare the collapse
and recovery of span counts with client-side errors in `metric_mesh.csv`.
For `<pod>.source.<caller>.<target>`, split the name of each
`istio_request_duration_milliseconds.<protocol>.<HTTP>.<gRPC>` metric
on literal dots. Keep HTTP outside 200, 202, 302 **or** nonzero gRPC
status. A 4xx or 5xx filter misses both `grpc.0.2.0` (HTTP field zero)
and `grpc.200.14.0`. Exclude `grpc.200.0.0`. Take the peak reading per
target and minute across callers. Show its status, caller, affected
target, minute, baseline and recorded value. Compare this with span
volume and service recovery. Status rows can have zero duration.

### metric_service.csv

Wide-format service KPI table.

Columns: `service`, `timestamp`, `rr`, `sr`, `mrt`, `count`.

Illustrative row

```text
service=adservice-grpc
timestamp=1647716400
rr=100.0
sr=100.0
mrt=2.429508196728182
count=61
```

For algorithms expecting long format, melt `rr`, `sr`, `mrt`, and `count` into
`metric_name` and `value` with entity column `service`.

Observed service entities:

- `adservice-grpc`
- `adservice-http`
- `cartservice-grpc`
- `checkoutservice-grpc`
- `currencyservice-grpc`
- `emailservice-grpc`
- `frontend-http`
- `paymentservice-grpc`
- `productcatalogservice-grpc`
- `recommendationservice-grpc`
- `shippingservice-grpc`

### metric_container.csv

Long-format container/pod metric table.

Columns: `timestamp`, `cmdb_id`, `kpi_name`, `value`.

Illustrative row

```text
timestamp=1647759600
cmdb_id=node-6.adservice2-0
kpi_name=container_network_receive_packets_dropped.eth0
value=0.0
```

`cmdb_id` is node-prefixed: `node-6.adservice2-0`. Logs and traces use the pod
part only: `adservice2-0`. Split on the first dot and keep both fields.
Join logs and traces by pod, retaining the node for placement checks.

Inside the requested time window, inventory node prefixes **before filtering**
to a suspect node or KPI. Do this in the same pass over the chunks. A host
in `metric_node.csv` can have no pod rows here. Report that comparison as
unobserved and continue with host evidence. A missing KPI on an observed
pod is also unknown. Only explicit zero readings can establish zero activity.
Guard empty selections, e.g. `pd.concat(parts, ignore_index=True) if parts
else None`. Never borrow pod activity from a different node.

Important KPI families:

- CPU: `container_cpu_*`
- Memory: `container_memory_*`, `container_spec_memory_*`
- Network: `container_network_*`, `container_sockets`
- Disk/read/write I/O: `container_fs_*`
- Process state: `container_tasks_state.*`, `container_last_seen`

Pair `container_fs_reads_MB.<device>` with `container_fs_reads.<device>`
and `container_fs_writes_MB.<device>` with `container_fs_writes.<device>`.
Keep node, pod, device suffix and minute identical. Inspect an interval
of at least two minutes with both above twice their earlier P90 and
volume at least 1024 MB per sample. Compare host queue, usage and
recovery against each direction independently. Local activity across
replicas can explain the host pressure. Do not count the node mirror
as another failure. A short rise in occupied space during writing
also needs a separate capacity check.

For the resident memory comparison, keep `container_memory_rss` (divide
by 1024² to get MiB), `container_memory_working_set_MB`,
`container_memory_usage_MB`, `container_spec_memory_limit_MB`,
`container_memory_failcnt` and `container_start_time_seconds` in one
pass. Use five preceding and two high minutes per pod. Compare all
three increases together before filtering to the largest individual
changes. Use the inventory rows for scope. A page-cache increase
during disk I/O may leave RSS nearly unchanged. A startup clears
old readings and can briefly change the working set.

Observed scale across all cloudbeds/dates: 14,801,064 rows, 73 node-prefixed
container IDs, 64 KPI names.

### metric_runtime.csv

Long-format Java/runtime metric table.

Columns: `timestamp`, `cmdb_id`, `kpi_name`, `value`.

Illustrative row

```text
timestamp=1647759600
cmdb_id=adservice.ts:8088
kpi_name=java_nio_BufferPool_TotalCapacity.direct
value=57343.0
```

Observed runtime entities: `adservice.ts:8088`, `adservice2.ts:8088`.
Observed scale: 3,832,830 rows and 333 KPI names.

### metric_node.csv

Long-format node metric table.

Columns: `timestamp`, `cmdb_id`, `kpi_name`, `value`.

Illustrative row

```text
timestamp=1647705600
cmdb_id=node-1
kpi_name=system.cpu.iowait
value=0.31
```

Observed node entities: `node-1` through `node-6`.

Important KPI families:

- CPU/load: `system.cpu.*`, `system.load.*`
- Memory/swap: `system.mem.*`, `system.swap.*`
- Disk/filesystem/I/O: `system.disk.*`, `system.fs.*`, `system.io.*`
- Network: `system.net.*`, `system.tcp.*`, `system.udp.*`, `ping.can_connect`

For disjoint episodes, compare free memory (`system.mem.free`) to used memory
(`system.mem.real.used`) using `anomaly_time_detection/symptom_episodes`.
The latter may have one sample every five minutes. Use free readings at
those times to check the size and reversal of a change.

Before selecting the busiest container, check `featurization/paired_activity`
at minute resolution for every node. Even two samples of new disk activity
(`system.io.util` and `system.io.w_s` or `system.io.r_s`) with CPU I/O wait
(`system.cpu.iowait`) within one minute and recovery can matter. Keep a
separate host candidate when no co-located container shows that burst.

When node write activity rises, check the filesystem too. If entire
minutes of capacity data are missing, use the sampled allocation check
in `rank_candidates/storage_contrast` even without a qualifying queue.
Show the actual offsets. Keep at least two thirds coverage, count
only adjacent measured increases and never interpolate. An observed
return after gradual growth can explain a short period of heavy writes.
Compare `system.disk.used`, `system.disk.free` and the usage percentage
`system.disk.pct_usage`. Check scope with used plus free before differencing.
A drop in both byte measures can indicate a different scale. Compare the
ramp and release on like totals. Check `container_fs_writes_MB` by device
for a competing container write burst.

Observed scale: 1,958,211 rows and 59 KPI names.

### metric_mesh.csv

Long-format Istio/mesh metric table.

Columns: `timestamp`, `cmdb_id`, `kpi_name`, `value`.

Sample rows:

```text
timestamp=1647777600
cmdb_id=istio-egressgateway-abc123def0-abcde
kpi_name=istio_agent_startup_duration_seconds
value=2.573041117
```

```text
timestamp=1647770400
cmdb_id=productcatalogservice-0.source.productcatalogservice.basic-tidb
kpi_name=istio_tcp_sent_bytes.UF,URX
value=0.0
```

Parsing caveat: some `kpi_name` values are quoted CSV fields and contain commas,
such as `"istio_tcp_sent_bytes.UF,URX"`. Use a real CSV parser for this file.

`cmdb_id` values usually encode service mesh direction:

- `<pod>.source.<service>.<dependency>`
- `<pod>.destination.<caller>.<service>`
- gateway pod IDs such as `istio-ingressgateway-*`

For source-side errors decode both status fields before filtering.
Keep `grpc.0.2.0` and `grpc.200.14.0` along with HTTP failures.
Use the interruption comparison in `tools/featurization/datagram_errors/`
only for supported host and service events. The last zero after the
gRPC code is part of its decimal representation.

Observed scale: 9,076,948 rows, 183 mesh entities/edges, 129 KPI names.
Mesh metrics are useful for propagation and dependency evidence, but primary
root-cause components should usually be service, pod/container, or node IDs.

## Logs Schema

### log_service.csv

Columns: `log_id`, `timestamp`, `cmdb_id`, `log_name`, `value`.

Illustrative row

```text
timestamp=1647705660
cmdb_id=currencyservice-1
log_name=log_currencyservice-service_application
value=severity: info, message: conversion request successful
```

`cmdb_id` is a pod name such as `currencyservice-1`. `value` contains the
message text and may contain an embedded severity string.

### log_proxy.csv

Columns: `log_id`, `timestamp`, `cmdb_id`, `log_name`, `value`.

Illustrative row

```text
timestamp=1647734485
cmdb_id=adservice-0
log_name=log_adservice-envoy_gateway
value="POST /hipstershop.AdService/GetAds HTTP/2" 200 ...
```

Proxy logs are Envoy/Istio access logs. They are useful for HTTP/gRPC status,
upstream/downstream hints, request sizes, and latency-like fields embedded in
the access log text.

If several replicas report timeouts to a common datastore, test the
service's incoming requests too. Use `featurization/proxy_gap` for
request-matched inbound and outbound timings. Read the card and select
the target authorities before scanning this large file. A storage
exception on a client does not locate the faulty end of the connection.

Logs are multi-GB per cloudbed/date. Always read them in chunks with
`usecols=["timestamp", "cmdb_id", "log_name", "value"]` and filter by timestamp
while streaming.

## Traces Schema

`trace/trace_span.csv` columns: `timestamp`, `cmdb_id`, `span_id`, `trace_id`,
`duration`, `type`, `status_code`, `operation_name`, `parent_span`.

Illustrative row

```text
timestamp=1647705600395
cmdb_id=currencyservice-1
span_id=aaaaaaaaaaaaaa01
trace_id=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaa02
duration=120
type=telemetry
status_code=0
operation_name=grpc.hipstershop.CurrencyService/Convert
parent_span=aaaaaaaaaaaaaa03
```

For `type=rpc`, `timestamp` is the start in Unix milliseconds and
`duration` is in microseconds. For starts within the window require
a finite nonnegative duration and `duration < (end_ms - timestamp) * 1000`
for a completion before cutoff. Use integer microseconds for end times.
Compare `duration / 1000` with proxy elapsed milliseconds for the same
operation and interval. Verify units separately for other span types.
Use lowercase operation names for matching and preserve originals.
Count recognized RPC successes (0, 200 or OK) and failures separately.
Reject ambiguous IDs. Do not join a failure to an arbitrary replica.

`cmdb_id` is a pod name. Trace
operations expose Hipstershop service calls such as checkout, cart, product
catalog, recommendation, currency, shipping, payment, and ad service calls.

Trace files are about 1.3 GB per cloudbed/date. Prefer metrics to narrow the
anomaly window first, then scan traces for the smallest practical window.

## Entity Inventory

Nodes: `node-1`, `node-2`, `node-3`, `node-4`, `node-5`, `node-6`.

Pod/container names:

- `adservice-0`, `adservice-1`, `adservice-2`, `adservice2-0`
- `cartservice-0`, `cartservice-1`, `cartservice-2`, `cartservice2-0`
- `checkoutservice-0`, `checkoutservice-1`, `checkoutservice-2`, `checkoutservice2-0`
- `currencyservice-0`, `currencyservice-1`, `currencyservice-2`, `currencyservice2-0`
- `emailservice-0`, `emailservice-1`, `emailservice-2`, `emailservice2-0`
- `frontend-0`, `frontend-1`, `frontend-2`, `frontend2-0`
- `paymentservice-0`, `paymentservice-1`, `paymentservice-2`, `paymentservice2-0`
- `productcatalogservice-0`, `productcatalogservice-1`, `productcatalogservice-2`, `productcatalogservice2-0`
- `recommendationservice-0`, `recommendationservice-1`, `recommendationservice-2`, `recommendationservice2-0`
- `redis-cart-0`, `redis-cart2-0`
- `shippingservice-0`, `shippingservice-1`, `shippingservice-2`, `shippingservice2-0`

The `*2-0` entities appear to be a parallel/failover service set. Keep them
distinct as pods. Use each inventory row above as a logical service group
when checking simultaneous changes, including its failover pod. Inspect
the node prefix before discarding it. Shared placement can explain a
multi-pod change. Compare other co-resident services before assigning scope.

## Root Cause Reason Vocabulary

Use these labels from the provided Market background document:

- `container CPU load`
- `container memory load`
- `container network packet retransmission`
- `container network packet corruption`
- `container network latency`
- `container packet loss`
- `container process termination`
- `container read I/O load`
- `container write I/O load`
- `node CPU load`
- `node CPU spike`
- `node memory consumption`
- `node disk read I/O consumption`
- `node disk write I/O consumption`
- `node disk space consumption`

## RCA Interpretation Notes

- This is an e-commerce microservice system with failover.
- `Pod` and `container` refer to the same runtime unit.
- A single pod failure may not strongly affect service-level metrics.
- A service-level root cause means all pods of that service are faulty and
  service metrics should be significantly affected. Check resource metrics
  even if aggregate latency is quiet. Partial coverage alone cannot
  establish that every pod was affected.
- Faults can propagate through the call chain; separate primary onset from
  downstream or upstream propagation.
- For pod RCA, compare all available forms of the same component:
  `node-6.adservice-0` in container metrics and `adservice-0` in logs/traces.

## Efficient Query Pattern

Given cloudbed `cloudbed-1` and a local Asia/Shanghai window like
`2022-03-20 12:00:00` to `2022-03-20 12:15:00`:

1. Convert local datetimes to epoch seconds for metrics/logs.
2. Convert the same bounds to epoch milliseconds for traces.
3. Open only the selected cloudbed/date partition under `telemetry/YYYY_MM_DD`.
4. Use only required columns.
5. Filter rows by timestamp as they are read.

For CSV metrics, a selected date partition still needs a file scan. Start with
the smaller metric files and service KPIs, then read large logs/traces only for
the smallest window needed to explain the anomaly.
