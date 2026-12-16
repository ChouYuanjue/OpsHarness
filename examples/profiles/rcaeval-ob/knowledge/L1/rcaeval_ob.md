# RCAEval Online Boutique L1 Knowledge

## Telemetry Directory Structure

The dataset is case-based. There are 90 incident directories:

`RCAEval-Incident-001/` through `RCAEval-Incident-090/`

Each incident directory contains exactly these telemetry files:

- `metrics.json`: metric time series, JSON object, about 3.3-5.3 MB per case
- `logs.csv`: application logs, about 7-11.5 MB per case
- `traces.csv`: distributed traces, about 36-75 MB per case

Use the incident directory as the first partition filter. For time-window RCA,
open only incident partitions whose telemetry timestamps overlap the requested
window. Trace files are the largest source; avoid all-case trace scans.

## Time Semantics

Raw telemetry uses Unix time:

- Metrics: seconds, field is the first element of each `[timestamp, value]` pair
- Logs: seconds, column `timestamp`
- Traces: milliseconds in `startTimeMillis`; `startTime` is microseconds
- Trace `duration` is observed in microseconds

Observed raw time range from metrics/logs:

- Start: `1705339822` = `2024-01-15T17:30:22+00:00`
- End: `1708489861` = `2024-02-21T04:31:01+00:00`

RCAEval answer formatting uses UTC+8 display time for root-cause occurrence
datetime. Convert raw Unix UTC timestamps to UTC+8 when producing the final JSON
field.

## Metrics Schema

`metrics.json` is not row-oriented. It is a JSON object:

```json
{
  "adservice_cpu": [[1705353846, 0.6850227764229574], [1705353847, 0.6850227764229574]]
}
```

Normalize it to long rows before applying diagnosis algorithms:

```text
timestamp   cmdb_id    kpi_name       value
1705353846  adservice  adservice_cpu  0.6850227764229574
```

Normalization rules:

- `kpi_name` is the JSON object key.
- `timestamp` is series item index 0.
- `value` is series item index 1.
- `cmdb_id` is the key prefix before the final underscore.
- Metric category is the key suffix after the final underscore.
- Do not split `latency-50` or `latency-90` on the hyphen.

Observed metric categories are `cpu`, `mem`, `diskio`, `socket`, `workload`,
`error`, `latency-50`, and `latency-90`. Observed metric count is 86 keys.

Metric entities include business services and non-RCA telemetry components:

`adservice`, `cartservice`, `checkoutservice`, `currencyservice`,
`emailservice`, `frontend`, `paymentservice`, `productcatalogservice`,
`recommendationservice`, `redis`, `shippingservice`, `frontend-external`,
`frontend-check`, `istio-init`, `InboundPassthroughClusterIpv4`,
`PassthroughCluster`.

### When CPU and connection count both jump

Before ranking CPU, read `tools/featurization/compact_evidence/README.md`.
Print a single table of aligned two-minute medians for the same service's
`socket`, `cpu`, `latency-90` and `workload`. Include the three preceding
bins, the rise and any recovery. A flat pre-event socket count is a useful
reference. Check for a step of at least three connections and 50% lasting
four bins. Did CPU and latency both exceed twice their positive reference
medians for the first two bins, then both return within 1.5 times reference
for two consecutive bins while the step held and every workload bin stayed
within 35% of its positive reference?

If so, give the persistent socket change priority over a transient CPU
response unless CPU pressure led the step or pooling, retries, scaling
or a restart explains the connections. Check peer services and the raw
transition times. A joint rise alone is ambiguous. Missing bins, no
observed recovery or a high count throughout cannot establish this pattern.

## Logs Schema

`logs.csv` columns:

```text
timestamp,container_name,message
```

Illustrative row

```text
1705353846,currencyservice,example request completed
```

`timestamp` is Unix seconds. `container_name` is the service container and maps
directly to the canonical service name for business services. Full dataset scan
observed 15,053,223 log rows, so read logs by incident partition and time
window.

## Traces Schema

`traces.csv` columns:

```text
time,traceID,spanID,serviceName,methodName,operationName,startTimeMillis,startTime,duration,statusCode,parentSpanID
```

Illustrative row

```text
time=21:24
traceID=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaa01
spanID=aaaaaaaaaaaaaa02
serviceName=currencyservice
methodName=Convert
operationName=grpc.hipstershop.CurrencyService/Convert
startTimeMillis=1705353846065
startTime=1705353846065000
duration=186
statusCode=0.0
parentSpanID=aaaaaaaaaaaaaa03
```

Use `startTimeMillis` for time filtering. Normalize `frontendservice` to
`frontend` before comparing traces to metrics/logs. `statusCode=0.0` appears as
normal/success in sampled traces.

For delay versus loss use `featurization/latency_shape` in the first
trace pass. A failed call can return very quickly. Split by service,
operation and status, with unknown status separate. For successful calls
compare a quiet interval with two affected intervals. Show fast calls
within twice the quiet P90 and stalls at least ten times that P90 in
both intervals. When both groups persist alongside failures, check loss
even if the median rises sharply. Verify the affected boundary, workload
and resource changes before ranking.

## Root-Cause Components

Use these canonical root-cause component names exactly:

- `adservice`
- `cartservice`
- `checkoutservice`
- `currencyservice`
- `emailservice`
- `frontend`
- `paymentservice`
- `productcatalogservice`
- `recommendationservice`
- `redis`
- `shippingservice`

Do not output `frontend-external`, `frontend-check`, `istio-init`,
`InboundPassthroughClusterIpv4`, or `PassthroughCluster` as root-cause
components. They can still be useful symptom or propagation evidence.

## Root-Cause Reasons

Use these canonical reason labels:

- `cpu`: CPU saturation or CPU resource pressure
- `delay`: network/service latency injection
- `disk`: disk I/O fault
- `loss`: packet loss or network loss
- `mem`: memory pressure, memory exhaustion, or OOM-like behavior
- `socket`: socket/connectivity fault

## RCA Reasoning Guidance

Prioritize magnitude plus timing. The root cause is usually the earliest
service-local resource or fault metric shift that explains downstream symptoms.

Use metrics first for direct evidence:

- `*_cpu` for `cpu`
- `*_mem` for `mem`
- `*_diskio` for `disk`
- `*_socket` for `socket`
- service-local latency changes plus trace duration propagation for `delay`
- error changes and failed/downstream traces for `loss`

Use logs and traces to validate propagation:

- Logs can show service-local errors or repetitive abnormal messages.
- Traces show impacted service paths and downstream latency/error spread.
- Distinguish a downstream slow service from the upstream component whose own
  resource/fault metric changed first.

Treat unchanged socket counts and known low-information diskio metrics
cautiously. A zero-baseline metric jumping to non-zero can still be significant,
especially for error/loss-like symptoms.

## Efficient Query Pattern

Resolve the requested interval against `data_manifest.json`. The following
example assumes `DATASET_ROOT`, `CONFIG_DIR`, `start_s` and `end_s` are set.
Process all overlapping files and normalize only matching points.

```python
import json
from pathlib import Path

manifest = json.loads((Path(CONFIG_DIR) / "data_manifest.json").read_text())
rows = []
for entry in manifest["files"]:
    if "time_range_seconds" not in entry:
        continue
    lo, hi = entry["time_range_seconds"]
    if hi < start_s or lo >= end_s:
        continue
    with (Path(DATASET_ROOT) / entry["path"]).open() as f:
        metrics = json.load(f)
    for metric_key, series in metrics.items():
        component, _, _ = metric_key.rpartition("_")
        for ts, value in series:
            if start_s <= ts < end_s:
                rows.append({"timestamp": ts, "cmdb_id": component,
                             "kpi_name": metric_key, "value": value})
```

For logs/traces, stream with `csv.DictReader` and filter timestamps while
iterating. Do not load all trace files for all cases.
