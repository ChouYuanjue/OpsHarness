# AIOPS2025 L1 Knowledge

## Purpose

Use this document during RCA on the AIOPS2025 dataset. It captures the
diagnosis-relevant facts discovered during setup: on-disk layout, schema
bindings, timestamp rules, likely entities, metric groups, and known caveats.

## Directory Structure

Dataset root:

```text
/path/to/datasets/AIOPS2025/dataset
├── input.json
├── 2025-06-06/
│   ├── metric-parquet/
│   │   ├── infra/tidb/*.parquet
│   │   ├── infra/pod/*.parquet
│   │   ├── infra/node/*.parquet
│   │   ├── apm/service/*.parquet
│   │   ├── apm/pod/*.parquet
│   │   └── apm/pod_ns_*.parquet
│   ├── log-parquet/log_filebeat-server_2025-06-06_HH-00-00.parquet
│   └── trace-parquet/trace_jaeger-span_2025-06-06_HH-00-00.parquet
└── ...
```

Date partitions present:

```text
2025-06-06, 2025-06-07, 2025-06-08, 2025-06-09, 2025-06-10,
2025-06-11, 2025-06-12, 2025-06-13, 2025-06-14, 2025-06-17,
2025-06-18, 2025-06-19, 2025-06-20, 2025-06-21, 2025-06-24,
2025-06-27, 2025-06-28, 2025-06-29
```

File counts and footer row counts:

```text
metrics: 2032 files,  28,641,567 rows, SNAPPY parquet
logs:     410 files, 128,481,689 rows, SNAPPY parquet
traces:   390 files, 121,996,403 rows, SNAPPY parquet
```

## Time Rules

`input.json` anomaly windows are UTC ISO strings. Example:

```text
2025-06-05T16:10:02Z to 2025-06-05T16:31:02Z
```

The parquet date directories and `time_beijing` columns use Asia/Shanghai local
wall time. Convert UTC input windows to Asia/Shanghai before choosing files and
filtering `time_beijing`.

Example conversion:

```text
2025-06-05T16:10:02Z -> 2025-06-06 00:10:02 Asia/Shanghai
```

Metric and log files also carry UTC string columns:

```text
metrics: time            = UTC ISO string
logs:    @timestamp      = UTC ISO string
traces:  startTime       = UTC epoch microseconds
traces:  startTimeMillis = UTC epoch milliseconds
```

Prefer `time_beijing` for local partition filtering after conversion.

## Efficient Query Pattern

Never scan all parquet files. Use the input window to derive local dates and
hours first.

For metrics:

1. Convert the UTC window to Asia/Shanghai.
2. Open only metric files under the overlapping local date directories.
3. If investigating a known metric family, prune by path:
   `infra/node`, `infra/pod`, `infra/tidb`, `apm/service`, `apm/pod`.
4. Read only these columns when possible:
   `time_beijing`, `obj_name`, `kpi_name`, `kpi_value`, plus optional context
   columns such as `object_type`, `object_id`, `kubernetes_node`, `pod`.
5. Filter on `time_beijing` immediately.

For logs and traces:

1. Convert the UTC window to Asia/Shanghai.
2. Select only overlapping hourly files by date and `HH-00-00` suffix.
3. Read only needed columns and filter `time_beijing` immediately.

## Metric Schema

Primary binding:

```text
timestamp:    time_beijing
component:    obj_name
metric name:  kpi_name
metric value: kpi_value
```

Infra metric schema, observed from parquet footer:

```text
time, cf, device, instance, kpi_key, kpi_name, kubernetes_node,
mountpoint, namespace, object_type, pod, sql_type, type, time_beijing,
kpi_value, obj_name
```

APM metric schema, observed from parquet footer:

```text
time, time_beijing, object_id, object_type, kpi_name, kpi_value, obj_name
```

Metric path categories:

```text
metric-parquet/infra/node/   node-level CPU, memory, disk, filesystem, network
metric-parquet/infra/pod/    pod-level CPU, memory, network, fs, process metrics
metric-parquet/infra/tidb/   pd, tidb, and tikv infrastructure metrics
metric-parquet/apm/service/  service-level APM metrics grouped by service file
metric-parquet/apm/pod/      pod-level APM metrics grouped by pod file
metric-parquet/apm/          namespace-level pod_ns_hipstershop metrics
```

Visible APM `kpi_name` values from string dictionaries include `request` and
`client_error`. A full APM `kpi_name` inventory requires a parquet reader with
SNAPPY support.

## Log Schema

Hourly log files:

```text
*/log-parquet/log_filebeat-server_YYYY-MM-DD_HH-00-00.parquet
```

Columns:

```text
k8_namespace, @timestamp, agent_name, k8_pod, message, k8_node_name,
time_beijing, pod_name, node_name
```

Binding:

```text
timestamp: time_beijing
pod:       pod_name
node:      node_name
message:   message
```

Logs are useful for code errors, JVM exceptions, DNS/port failures, pod kills,
and propagated application errors.

## Trace Schema

Hourly trace files:

```text
*/trace-parquet/trace_jaeger-span_YYYY-MM-DD_HH-00-00.parquet
```

Important columns:

```text
traceID, spanID, operationName, startTime, startTimeMillis, duration,
time_beijing, parent_spanid, p_svc_name, p_pod_name, p_node_name,
c_svc_name, c_pod_name, c_node_name, status_code, status_text
```

Binding:

```text
trace id:       traceID
span id:        spanID
parent span id: parent_spanid
timestamp:      time_beijing
duration:       duration
service:        p_svc_name
pod:            p_pod_name
node:           p_node_name
operation:      operationName
status:         status_code
```

Use trace data to identify which service first shows latency or error impact.
`p_*` columns describe the emitting/parent side. `c_*` columns describe the
child side when present.

## Entity Inventory

Services:

```text
adservice, cartservice, checkoutservice, currencyservice, emailservice,
frontend, paymentservice, productcatalogservice, recommendationservice,
redis-cart, shippingservice
```

Pods:

```text
adservice-0, adservice-1, adservice-2,
cartservice-0, cartservice-1, cartservice-2,
checkoutservice-0, checkoutservice-1, checkoutservice-2,
currencyservice-0, currencyservice-1, currencyservice-2,
emailservice-0, emailservice-1, emailservice-2,
frontend-0, frontend-1, frontend-2,
paymentservice-0, paymentservice-1, paymentservice-2,
productcatalogservice-0, productcatalogservice-1, productcatalogservice-2,
recommendationservice-0, recommendationservice-1, recommendationservice-2,
redis-cart-0,
shippingservice-0, shippingservice-1, shippingservice-2
```

Known node-like values from visible strings:

```text
aiops-k8s-01, aiops-k8s-04, master3
```

Treat this node list as partial. Decode `obj_name` or `node_name` in the
selected time window when a parquet reader is available.

TiDB component families:

```text
tidb-pd, tidb-tidb, tidb-tikv
```

## Candidate Root Cause Reasons

Use the canonical reason phrases from the provided AIOPS2025 background doc:

```text
code error, cpu stress, dns error, io fault, jvm cpu, jvm exception,
jvm gc, jvm latency, memory stress, network corrupt, network delay,
network loss, node cpu stress, node disk fill, node memory stress,
pod failure, pod kill, target port misconfig
```

## Diagnosis Guidance

Magnitude and timing both matter. Prefer components with strong deviations near
the incident start over downstream services that only degrade later.

Good first-pass metric groups:

```text
cpu stress:          *_cpu_usage, node_cpu_usage_rate, tidb_*cpu*
memory stress:       *_memory*, pod_memory_working_set_bytes
node disk fill:      node_filesystem_free_bytes, node_filesystem_usage_rate
io fault:            *_disk*, *_fs_*, tikv_io_util, tikv_write_wal_mbps
network delay/loss:  *_network_*, trace duration increases
pod kill/failure:    pod_processes, pod CPU/memory drops, logs around pod_name
jvm faults:          logs containing JVM/exception/GC evidence
target port/dns:     logs and trace errors near affected service
```

Cross-validate:

```text
metrics -> magnitude and first shifted entity
logs    -> textual failure reason and pod-level evidence
traces  -> latency/error propagation path and first affected service
```

## Data Caveats

Some date/hour partitions are missing. Do not assume every day has 24 log and
trace files. Before reading logs/traces, list the exact overlapping hour files
and tolerate missing hours.

Setup verified schemas and counts from parquet footers, but the current
environment did not include pyarrow, fastparquet, duckdb, polars, or
parquet-tools. Because files are SNAPPY compressed, actual row materialization
and a true 15-minute window smoke test require one of those readers.
