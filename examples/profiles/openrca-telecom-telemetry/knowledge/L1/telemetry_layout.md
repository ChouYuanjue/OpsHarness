# OpenRCA Telecom Telemetry L1 Knowledge

This setup is scoped to the telemetry root plus the user-provided background document. No parent dataset labels or ground-truth files were inspected.

## Telemetry Directory Structure

The dataset is partitioned by Asia/Shanghai local date:

`<root>/<YYYY_MM_DD>/metric/*.csv`

`<root>/<YYYY_MM_DD>/trace/trace_span.csv`

Observed partitions:

`2020_04_11`, `2020_04_20`, `2020_04_21`, `2020_04_22`, `2020_04_23`,
`2020_05_22`, `2020_05_23`, `2020_05_24`, `2020_05_25`, `2020_05_26`,
`2020_05_27`, `2020_05_28`, `2020_05_29`, `2020_05_30`, `2020_05_31`.

Metrics are manageable CSV files. Traces are large: one `trace_span.csv` per
date, about 0.85-1.24 GB each and about 17 GB total. During diagnosis, open only
the date partitions overlapping the requested local time window and filter on
read. For trace CSV projections use `dtype=str` on the **first** pandas
scan. Numeric inference on a subset of columns can raise `IndexError`.

No log files were found under this telemetry root.

For time only, compare onset and recovery of a host shift with the
application episode before using the first slow database call as onset.
For a host or timing question, check original `metric_node.csv` timestamps
in the first metric pass. Use `featurization/poll_timing` before flooring
to minutes. A temporary collection delay on a single host can be visible
even on flat metrics. Compare all hosts and corroborate against business
impact, queue changes or slow calls before ranking. Use a variable number
of late polls and inspect recovery after the last one. Compare ICMP_ping
with Agent_ping on this host and peers. If probes miss a deadline but the
agent continues reporting at a consistently later time, check sustained
delay alongside packet loss. Avoid inferring loss from probe failures alone.
If the fixed shift is absent, check the intermittent branch on raw time
stamps, alongside traffic in both directions and sparse queue peaks.

In that pass, anchor the device check on sustained `avg_time` growth or
`succee_rate` decline. For each host compare ICMP_ping and Agent_ping
with at least five healthy earlier readings. For a new observed zero
show the first failure, the observed count, failure share, other hosts
and recovery. Use this to localize a suspect. Keep original sample
times for distinguishing delay from loss, even when probes stay up.

## Time Handling

Use `Asia/Shanghai` / UTC+8 for all datetime analysis. Metrics and traces both
use Unix epoch milliseconds.

Observed metric time range:

- `2020-04-11 00:00:00+08:00`
- `2020-05-31 05:59:59+08:00`

For a diagnosis window in local time:

1. Convert the local start/end datetimes to epoch milliseconds.
2. Select only the `<YYYY_MM_DD>` partition directories covered by the local
   window.
3. For metric files, filter on `timestamp` or `startTime`.
4. For trace files, filter on `startTime` while streaming chunks.

## Metric Schemas

Four metric files are long format with this schema:

`itemid,name,bomc_id,timestamp,value,cmdb_id`

The semantic binding is:

- timestamp: `timestamp`
- component: `cmdb_id`
- metric name: `name`
- metric value: `value`
- timestamp unit: milliseconds

Long-format metric files:

- `metric_service.csv`: database metrics for `db_001` through `db_013`.
- `metric_container.csv`: container runtime metrics for `docker_001` through
  `docker_008`.
- `metric_middleware.csv`: Redis metrics for `redis_001` through `redis_012`.
- `metric_node.csv`: host/node metrics for `os_001` through `os_022`.

Sample `metric_service.csv` row:

```csv
itemid,name,bomc_id,timestamp,value,cmdb_id
100000000000001,CPU_free_pct,EX-001-001,1587312000000,96.635988,db_008
```

Sample `metric_container.csv` row:

```csv
itemid,name,bomc_id,timestamp,value,cmdb_id
100000000000001,container_thread_used_pct,EX-001-001,1587312001000,0.000000,docker_008
```

Sample `metric_middleware.csv` row:

```csv
itemid,name,bomc_id,timestamp,value,cmdb_id
100000000000001,redis_load,EX-001-001,1587312000000,0,redis_009
```

Sample `metric_node.csv` row:

```csv
itemid,name,bomc_id,timestamp,value,cmdb_id
10000002,Incoming_network_traffic,EX-001-001,1587312000000,0.000000,os_015
```

`metric_app.csv` is wide format:

`serviceName,startTime,avg_time,num,succee_num,succee_rate`

The semantic binding is:

- timestamp: `startTime`
- component: `serviceName`
- metric columns: `avg_time`, `num`, `succee_num`, `succee_rate`
- timestamp unit: milliseconds

Sample `metric_app.csv` row:

```csv
serviceName,startTime,avg_time,num,succee_num,succee_rate
osb_001,1587312000000,0.5836,361,361,1.0
```

`metric_app.csv` can contain repeated `serviceName,startTime` rows. Aggregate or
deduplicate intentionally instead of assuming that pair is unique.

## Trace Schema

Trace file pattern:

`<root>/<YYYY_MM_DD>/trace/trace_span.csv`

Columns:

`callType,startTime,elapsedTime,success,traceId,id,pid,cmdb_id,dsName,serviceName`

Semantic binding:

- timestamp: `startTime`
- duration: `elapsedTime`
- trace id: `traceId`
- span id: `id`
- parent span id: `pid`
- emitting component: `cmdb_id`
- downstream dependency or database target: `dsName`
- optional service name: `serviceName`
- operation/call type: `callType`
- status: `success`
- timestamp unit: milliseconds

Sample trace row:

```csv
callType,startTime,elapsedTime,success,traceId,id,pid,cmdb_id,dsName,serviceName
JDBC,1587312000123,3.0,True,aaaaaaaaaaaaaaaaaa01,aaaaaaaaaaaaaaaaaa02,aaaaaaaaaaaaaaaaaa03,docker_008,db_003,
```

In sampled rows, `callType` is `JDBC`, `cmdb_id` is a `docker_*` container, and
`dsName` is a `db_*` database target. `serviceName` can be blank.

Keep all selected columns as strings while reading chunks, including IDs,
flags and optional endpoints. A partial type mapping can leave inference
enabled for other columns. For example, use
`pd.read_csv(path, usecols=cols, dtype=str, keep_default_na=False, chunksize=100000)`.
Convert times with `pd.to_numeric(chunk["startTime"], errors="coerce")`
before filtering. Convert `elapsedTime` separately. Count invalid values
and exclude them from the corresponding calculations. Mark empty endpoints
as missing. Parse `success` as a categorical field.
In the same scan keep per-minute counts and duration sums for timing checks.
Store a small breakdown by call type, caller and target to check traffic mix.

## Entity Inventory

Database components:

`db_001`, `db_002`, `db_003`, `db_004`, `db_005`, `db_006`, `db_007`,
`db_008`, `db_009`, `db_010`, `db_011`, `db_012`, `db_013`.

Container components:

`docker_001`, `docker_002`, `docker_003`, `docker_004`, `docker_005`,
`docker_006`, `docker_007`, `docker_008`.

Host components:

`os_001`, `os_002`, `os_003`, `os_004`, `os_005`, `os_006`, `os_007`,
`os_008`, `os_009`, `os_010`, `os_011`, `os_012`, `os_013`, `os_014`,
`os_015`, `os_016`, `os_017`, `os_018`, `os_019`, `os_020`, `os_021`,
`os_022`.

Redis components:

`redis_001`, `redis_002`, `redis_003`, `redis_004`, `redis_005`,
`redis_006`, `redis_007`, `redis_008`, `redis_009`, `redis_010`,
`redis_011`, `redis_012`.

Application KPI target:

`osb_001`.

## Metric Families

Application KPI metrics: `avg_time`, `num`, `succee_num`, `succee_rate`.

CPU and load metrics include `CPU_Used_Pct`, `CPU_free_pct`, `CPU_idle_pct`,
`CPU_iowait_time`, `CPU_system_time`, `CPU_user_time`, `CPU_util_pct`,
`Processor_load_1_min`, `Processor_load_5_min`, `Processor_load_15_min`,
`container_cpu_used`, `used_cpu_sys`, and `used_cpu_user`.

Memory metrics include `MEM_Total`, `MEM_Used`, `MEM_Used_Pct`,
`MEM_real_util`, `Memory_available`, `Memory_available_pct`, `Memory_free`,
`Memory_total`, `Memory_used`, `Memory_used_pct`, `Shared_memory`,
`Swap_used_pct`, `container_mem_used`, `maxmemory`, `mem_fragmentation_ratio`,
`used_memory`, `used_memory_peak`, and `used_memory_rss`.

Disk and filesystem metrics include `Disk_avgqu_sz`, `Disk_await`,
`Disk_io_util`, `Disk_rd_ios`, `Disk_rd_kbs`, `Disk_svctm`, `Disk_wr_ios`,
`Disk_wr_kbs`, `FS_max_avail`, `FS_max_util`, `FS_total_space`, `FS_used_pct`,
and `FS_used_space`.

Network metrics include `Incoming_network_traffic`, `Outgoing_network_traffic`,
`Received_errors_packets`, `Received_packets`, `Received_queue`, `Send_total`,
`Sent_errors_packets`, `Sent_packets`, `instantaneous_input_kbps`,
`instantaneous_output_kbps`, and `total_connections_received`.

Database metrics include `DbFile_Used_Pct`, `DbTime`, `Sess_Connect`,
`Sess_Active`, `Session_pct`, `tnsping_result_time`, `Login_Per_Sec`,
`Exec_Per_Sec`, `TPS_Per_Sec`, `Logic_Read_Per_Sec`,
`Physical_Read_Per_Sec`, and `Row_Lock`.

Redis metrics include `Redis_key_count`, `connected_clients`, `evicted_keys`,
`expired_keys`, `keyspace_hits`, `keyspace_misses`, `redis_load`, `redis_ping`,
`rejected_connections`, `blocked_clients`, `instantaneous_ops_per_sec`, and
`total_commands_processed`.

Container runtime metrics include `container_fgc`, `container_fgct`,
`container_session_used`, `container_thread_idle`, `container_thread_running`,
`container_thread_total`, and `container_thread_used_pct`.

## Root Cause Label Space

Use these possible root-cause reasons from the provided Telecom background
document:

- `CPU fault`
- `network delay`
- `network loss`
- `db connection limit`
- `db close`

Unless a narrower case-specific candidate list is provided, possible root-cause
components are all observed `db_*`, `docker_*`, `os_*`, `redis_*`, and `osb_001`
entities listed above.

### Remote calls and candidate scope

Check each proposed component against `possible_root_cause_components`
in the active profile. A trace `serviceName` can be an operation or an
unlisted destination. Retain it as evidence about a call. Do not use an
unlisted name as a component or infer placement from numeric suffixes.

A gateway that waits on another process can have the largest duration.
Before selecting a host from its queue, compare each container's own
`callType` and `dsName` with peers reaching the same target. If one
container stands out, use `featurization/process_phase` during the trace
scan. Keep fast calls too. For 100 ms clustering, retain `startTime` and
`elapsedTime` in milliseconds. Compare both start and finish phases for
JDBC, LOCAL and other observed call types by owner, even when the
question only asks for a location. Cross-check CPU and demand on the
same clock. Neither a gateway timeout nor a queue alone shows placement.

When independent callers fail at a shared remote boundary, check host
metrics before dropping this branch. For each host compare `Sent_queue`
and `Received_queue` separately before, during and after the observed
stall. Print medians and the number of high samples. Look for a sustained
increase from a stable baseline with a matching recovery, and contrast
traffic, CPU and peer hosts. A high stationary queue is weak evidence.
Compare direct host evidence with the possibility that callers are only
waiting. Preserve uncertainty when topology is unavailable.

A fixed deadline clusters timeouts at a single duration under either
delay or loss. Check successful calls for a new latency floor, failures,
retries, queue buildup and any direct error counters. Keep competing
supported causes when the deadline censors the slowest calls.

## Efficient Query Pattern

For metric files, use `usecols` or CSV DictReader field filtering where possible
and only open metric files for overlapping date partitions. For example, a
15-minute database metric query should open only:

`<root>/<YYYY_MM_DD>/metric/metric_service.csv`

and filter:

`start_ms <= int(timestamp) < end_ms`

For trace files, never load `trace_span.csv` fully. Stream chunks from only the
overlapping partition and keep only columns needed for the analysis, commonly:

`startTime`, `elapsedTime`, `success`, `traceId`, `id`, `pid`, `cmdb_id`,
`dsName`, `serviceName`, `callType`.

Trace onset analysis should compare timing and magnitude: early increases in
`elapsedTime`, failure rate (`success == False`), or changed call distribution
near an anomalous component are stronger evidence than downstream late effects.
