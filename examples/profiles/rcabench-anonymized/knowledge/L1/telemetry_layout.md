# RCABench Anonymized L1 Knowledge

## Telemetry Directory Structure

Dataset root:

```text
/path/to/datasets/RCABench_anonymized/
  query.csv
  Incident-1/
    env.json
    metrics.parquet
    metrics_sum.parquet
    metrics_histogram.parquet
    logs.parquet
    traces.parquet
    .finished
  ...
  Incident-1338/
```

There are 1,338 incident directories. Each observed incident has the same five
telemetry parquet files, an `env.json`, and a zero-byte `.finished` marker.
`query.csv` has columns `query_index`, `incident`, and `instruction`.

Efficient RCA reads should be incident-scoped. For a question about `Incident-N`,
open only `/path/to/datasets/RCABench_anonymized/Incident-N/`.
The parquet files are already scoped to the approximately 8-minute incident
window. Observed parquet files have one row group, so column projection is the
main cost control; do not scan all incident directories for a single diagnosis.

`env.json` provides:

```json
{
  "END": "1754983724",
  "INCIDENT_ID": "Incident-1",
  "START": "1754983244",
  "TIMEZONE": "Asia/Shanghai"
}
```

`START` and `END` are Unix seconds. All sampled parquet `time` columns are
`timestamp[ns, tz=UTC]`. Use `Asia/Shanghai` for display interpretation when
needed.

## Access Policy

The RCABench background note marks `0-label`, `ground_truth.csv`,
`manifest.csv`, `injection.json`, and `conclusion.parquet` as evaluation-only.
Do not read or use them during diagnosis. In this anonymized root, those names
were not present in the sampled file-name scan.

## Metrics Schema

`metrics.parquet` and `metrics_sum.parquet` are long-format tables:

```text
time, metric, value, service_name,
attr.k8s.node.name, attr.k8s.namespace.name,
attr.k8s.statefulset.name, attr.k8s.deployment.name,
attr.k8s.replicaset.name, attr.k8s.pod.name,
attr.k8s.container.name, attr.destination_workload,
attr.source_workload, attr.destination, attr.source
```

Representative `metrics.parquet` row:

```text
time=2025-08-12 07:20:44.506666544+00:00
metric=container.cpu.usage
value=0.033863
service_name=ts-ui-dashboard
attr.k8s.node.name=worker2
attr.k8s.namespace.name=ts0
attr.k8s.pod.name=ts-ui-dashboard-abc123def0-abcde
attr.k8s.container.name=ts-ui-dashboard
```

Representative `metrics_sum.parquet` row:

```text
time=2025-08-12 07:20:44.213000+00:00
metric=hubble_flows_processed_total
value=63.0
service_name=kubernetes-endpoints
attr.destination=ts0/mysql-0
attr.source=ts0/ts-assurance-service-abc123def0-abcde
```

`metrics_histogram.parquet` has histogram values instead of `value`:

```text
time, metric, service_name, count, sum, min, max,
attr.k8s.pod.name, attr.k8s.service.name,
attr.k8s.namespace.name, attr.jvm.gc.action,
attr.jvm.gc.name, attr.destination, attr.source
```

Use `metric` as the metric-name column and `value` as the primary numeric value
for `metrics.parquet` and `metrics_sum.parquet`. For histogram metrics, choose
`sum`, `count`, `max`, or derived `sum / count` according to the question.

## Logs Schema

`logs.parquet` columns:

```text
time, trace_id, span_id, level, service_name, message,
attr.k8s.pod.name, attr.k8s.service.name, attr.k8s.namespace.name
```

Representative log row:

```text
time=2025-08-12 07:20:44.002000+00:00
trace_id=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaa01
span_id=aaaaaaaaaaaaaa02
level=INFO
service_name=ts-station-service
message=[queryForIdBatch][Query stations for id batch][StationNameNumbers: 2]
```

Observed log levels include blank, `DEBUG`, `ERROR`, `INFO`, `SEVERE`, `TRACE`,
and `WARN`. Logs are useful for exception, request/response mutation, time,
return, DNS, and database symptoms that are not obvious in resource metrics.

## Traces Schema

`traces.parquet` columns:

```text
time, trace_id, span_id, parent_span_id, span_name, attr.span_kind,
service_name, duration, attr.status_code, attr.k8s.pod.name,
attr.k8s.service.name, attr.k8s.namespace.name,
attr.http.request.content_length, attr.http.response.content_length,
attr.http.request.method, attr.http.response.status_code
```

Representative trace row:

```text
time=2025-08-12 07:20:44.001000+00:00
trace_id=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaa01
span_id=aaaaaaaaaaaaaa03
parent_span_id=aaaaaaaaaaaaaa04
span_name=POST /api/v1/stationservice/stations/idlist
attr.span_kind=Server
service_name=ts-station-service
duration=3412654
attr.status_code=Unset
attr.http.request.method=POST
attr.http.response.status_code=200
```

Observed span kinds are `Client`, `Internal`, and `Server`. Observed status
values are `Unset`, `Ok`, and `Error`; HTTP status values include 200 and 500.
The `duration` column is an unsigned integer span duration and behaves as
nanoseconds in sampled OpenTelemetry-style spans.

## Entity Normalization

Primary diagnosis component column: `service_name`.

Kubernetes pod strings and source/destination attributes include namespace and
pod suffixes. Normalize them before producing root-cause output:

```text
ts0/ts-seat-service-abc123def0-abcde -> ts-seat-service
ts0/mysql-0 -> mysql
ts0/rabbitmq-0 -> rabbitmq
kube-system/coredns-abc123def0-abcde -> coredns
```

`metrics.parquet` can contain blank `service_name` rows. For those rows, use
`attr.k8s.pod.name`, `attr.k8s.container.name`, `attr.destination_workload`, or
`attr.source_workload` when the row is relevant; otherwise skip blank-service
rows in service-level ranking.

Special entities:

- `loadgenerator` is the synthetic workload source.
- `kubernetes-endpoints` appears in Hubble metrics and usually provides network
  evidence rather than being an application root-cause component.
- `mysql` and `rabbitmq` are stateful backing services.

## Candidate Components

Observed service-level components include:

```text
loadgenerator, mysql, rabbitmq,
ts-admin-basic-info-service, ts-admin-order-service,
ts-admin-route-service, ts-admin-travel-service, ts-admin-user-service,
ts-assurance-service, ts-auth-service, ts-avatar-service,
ts-basic-service, ts-cancel-service, ts-config-service,
ts-consign-price-service, ts-consign-service, ts-contacts-service,
ts-delivery-service, ts-execute-service, ts-food-delivery-service,
ts-food-service, ts-gateway-service, ts-inside-payment-service,
ts-news-service, ts-notification-service, ts-order-other-service,
ts-order-service, ts-payment-service, ts-preserve-other-service,
ts-preserve-service, ts-price-service, ts-rebook-service,
ts-route-plan-service, ts-route-service, ts-seat-service,
ts-security-service, ts-station-food-service, ts-station-service,
ts-ticket-office-service, ts-train-food-service, ts-train-service,
ts-travel-plan-service, ts-travel-service, ts-travel2-service,
ts-ui-dashboard, ts-user-service, ts-verification-code-service,
ts-voucher-service, ts-wait-order-service
```

If a network/DNS trace points to `coredns` or another namespaced pod observed
only in source/destination attributes, normalize it to the service-like prefix
and include it only when directly supported by telemetry.

## Metric Categories

Use these groups during featurization:

- CPU: `container.cpu.*`, `jvm.cpu.*`, `jvm.system.cpu.*`,
  `k8s.container.cpu_*`, `k8s.pod.cpu*`
- Memory: `container.memory.*`, `jvm.memory.*`, `jvm.buffer.memory.*`,
  `k8s.container.memory_*`, `k8s.pod.memory*`
- Network: `hubble_*`, `k8s.pod.network.*`
- Request latency: `http.client.request.duration`,
  `http.server.request.duration`, `hubble_http_request_duration_*`,
  `db.client.connections.pending_requests`
- Storage: `container.filesystem.*`, `k8s.pod.filesystem.*`
- Kubernetes state: `k8s.container.ready`, `k8s.container.restarts`,
  `k8s.deployment.*`, `k8s.namespace.phase`, `k8s.pod.phase`,
  `k8s.replicaset.*`, `k8s.statefulset.*`
- JVM runtime: `jvm.buffer.count`, `jvm.class.*`, `jvm.gc.duration`,
  `jvm.thread.count`
- Database pool: `db.client.connections.*`
- Telemetry pipeline: `otlp.exporter.*`, `processedLogs`,
  `processedSpans`, `queueSize`

Zero-baseline jumps matter: restart counters, error/drop counters, HTTP 500s,
Hubble drops, and abnormal pending request counts should be treated as strong
signals even when absolute values are small.

## Root Cause Reasons

Use exactly one of these RCABench reason strings:

```text
container-kill
cpu-stress
dns
exception
latency
memory-stress
mysql-latency
network-bandwidth
network-corrupt
network-delay
network-loss
network-partition
pod-failure
pod-kill
request-abort
request-delay
request-replace-method
request-replace-path
response-abort
response-delay
response-patch-body
response-replace-body
response-replace-code
return
time
```

Normalize common wording as follows: CPU saturation maps to `cpu-stress`;
memory pressure or OOM maps to `memory-stress`; packet loss maps to
`network-loss`; corruption maps to `network-corrupt`; bandwidth limiting maps
to `network-bandwidth`; service isolation maps to `network-partition`; network
latency maps to `network-delay`; SQL or MySQL latency maps to `mysql-latency`.

## Diagnosis Hints

Use magnitude and timing together. The root cause should be the component whose
own telemetry changes early and explains downstream symptoms.

For resource faults, start with `metrics.parquet` CPU, memory, filesystem,
restart, readiness, and Kubernetes state metrics.

For network faults, inspect Hubble metrics in `metrics_sum.parquet` and
`metrics_histogram.parquet`, especially source/destination pairs, drops, flow
counts, TCP flags, ICMP, HTTP request counts, and request duration metrics.

For request/response, exception, return, DNS, time, and database-latency
faults, cross-check traces and logs. Trace status, HTTP status, span duration,
method/path, span_name, and trace topology are often more decisive than
resource metrics.

For MySQL latency, look for increased SQL span durations, `SELECT ...` spans,
database connection metrics, and service calls whose downstream span is `mysql`
or whose logs mention database operations.
