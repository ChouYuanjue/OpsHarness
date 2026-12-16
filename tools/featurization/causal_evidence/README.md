# causal_evidence — fixed multi-modal evidence vocabulary + call-graph edges (CERA featurizer)

Computes a fixed vocabulary of per-service "causal evidence" features across the
metric, trace, and log modalities over a baseline-vs-incident split, and extracts the
trace **call graph** (`evidence.trace_edges`) that the `role_alignment` ranker uses
for parent-context propagation. Together with `role_alignment` it reconstructs the
CERA algorithm.

## Core idea

Instead of one deviation score, CERA describes each service with a **rich, fixed
evidence vector** — the same named features for every service — so a downstream
topology-aware ranker can reason about *which kind* of evidence each service shows
(metric blow-up vs latency vs error-rate vs distributional shift) and propagate
evidence along the call graph from parent to child. Two design rules make this work:
(1) the feature **names are a stable contract** — the ranker maps each name to an
ordinal evidence-role tier, so they must match exactly; (2) the featurizer emits
**raw, non-negative, interpretable magnitudes** (real z-scores, abs deltas,
distribution shifts, error rates, counts) — all normalization (`log1p`) and tier
weighting happen in the ranker, not here.

## Procedure

The normal/abnormal split is done UPSTREAM (by the adapted layer, by time); this
featurizer receives six pre-split frames and never touches stage-2 indices. Steps:

1. **Service universe.** Resolve each row's service via the first matching column in
   `service_columns`; also fold in any `parent_service` values. The sorted union is
   `evidence.services` — the full entity set, even services with all-zero features.
2. **Metric features** (group by service; for value stats group by `service, metric`):
   - `metric_max_z` = max over the service's metrics of
     `|abnormal_mean − normal_mean| / (normal_std + 1e-6)`
   - `metric_mean_z` = mean of that z over the service's metrics
   - `metric_anomaly_count` = number of the service's metrics with `z >
     anomaly_z_threshold`
   - `metric_value_delta` = Σ over metrics of `|abnormal_mean − normal_mean|`
   - `metric_count_drop_shift` = `count_drop_shift(normal_rows, abnormal_rows)`
   - `abnormal_metric_rows` = abnormal metric row count for the service
3. **Trace features** (group by service):
   - `trace_duration_z` = `|abnormal_dur_mean − normal_dur_mean| / (normal_dur_std +
     1e-6)`; `trace_duration_delta` = the same numerator (absolute)
   - `trace_count_delta` = `|abnormal_count − normal_count|`
   - `trace_count_rise_shift` = `max(0, abn − norm)/max(abn,1) · log1p(abn)`
   - `trace_count_drop_shift` = `count_drop_shift(norm, abn)`
   - `trace_endpoint_shift` = distribution shift of the `span_name` mix (see below),
     keyed on the endpoint/operation column
   - `trace_status_code_shift` = distribution shift of `[span_name, status]` **minus**
     `trace_endpoint_shift`, clamped at 0 (the extra shift attributable to status
     codes beyond the endpoint-mix change)
   - `trace_error_rate` = mean over abnormal spans of `is_error`, where the first
     `status_error_columns` field matches `error|fail|5\d\d|true`
   - `trace_self_duration_relative_shift` = `max(0, abn_self_mean − norm_self_mean) /
     (|norm_self_mean| + 1) · log1p(min(norm_n, abn_n))`, gated by `min_sample_count`,
     where *self-duration* = span duration minus the union-merged time covered by its
     child spans inside the parent window (computed per `trace_id`,`span_id` via
     parent/child `time`+`duration` interval merging)
   - `abnormal_trace_rows` = abnormal span count
   - `topology_in_degree` / `topology_out_degree` = filled from `trace_edges` (below)
4. **Log features** (group by service):
   - `log_count_delta` = `|abnormal_count − normal_count|`
   - `log_error_rate` = mean over abnormal logs of `is_error` (message matches any of
     `log_error_keywords`)
   - `log_template_delta` = `|abnormal_unique_templates − normal_unique_templates|`,
     where a template id is the message with numeric tokens replaced by `<num>` then
     hashed (stable structural signature)
5. **Distribution-shift helper** (`endpoint_shift`, `status_code_shift`): for the key
   columns, compute each phase's per-service share of each key combination, take the
   total-variation distance `Σ|abnormal_share − normal_share| / 2`, gated so both
   phases have ≥ `min_sample_count` rows, then scale by `log1p(min(normal_total,
   abnormal_total))` so noisy low-traffic services are not over-weighted.
6. **`count_drop_shift(normal, abnormal)`** = `0` if `normal < min_sample_count`,
   else `drop = max(0, normal − abnormal)`, `→ drop/max(normal,1) · log1p(normal)`
   (only counts drops; rewards drops on high-volume services).
7. **Trace edges (the call graph).** From the **abnormal** traces: if a
   `parent_service` column exists, use it directly; otherwise, if `span_id`,
   `parent_span_id`, `service_name` are present, build a `span_id → service` map and
   map each row's `parent_span_id` through it to recover the parent service. Emit the
   unique, non-empty `(parent_service, child_service)` pairs as
   `evidence.trace_edges`. Then for each edge increment the source's
   `topology_out_degree` and the target's `topology_in_degree` by 1.
8. **Merge & emit.** Sum the per-modality feature maps per service, apply the
   topology degrees, then pivot to the `Features` contract `feature_name →
   {service: value}`. Keep only **finite, non-negative** values and **omit exact
   zeros** for compactness (the ranker rebuilds the full matrix from
   `evidence.services` with a 0.0 default).

## Input / Output

- **Consumes**: six pre-split frames — `normal_metrics` / `abnormal_metrics` (long
  format: service col, `metric` name col, `value` col), `normal_traces` /
  `abnormal_traces` (span rows: service col, `duration`, `span_name`, a status col,
  and `trace_id`/`span_id`/`parent_span_id` + `time` for topology and self-duration),
  `normal_logs` / `abnormal_logs` (service col + a message col). An optional
  `components` allow-list restricts the service universe. The adapted layer derives
  the normal vs abnormal windows from an `AnomalyTime` **by time** before calling.
- **Returns** the `Features` plain dict (see `tools/featurization/README.md`):
  - `features = {"<feature_name>": {"<service>": <float>, ...}, ...}` (raw
    non-negative values; zeros omitted)
  - `method = "causal_evidence_features"`
  - `evidence = {services, trace_edges, enabled_modalities, enabled_features,
    normal_rows, abnormal_rows}` — note `evidence.services` (the full sorted service
    universe, needed to rebuild the dense matrix) and `evidence.trace_edges` (the
    `[parent, child]` call graph handed to `role_alignment`, analogous to how
    `multimodal_threshold` carries `modality_candidates`).
- **Entity level**: `component` (service). Keys have no `":"`.

### Feature vocabulary (by modality — names are a contract)

| Modality | Features |
|----------|----------|
| metric | `metric_max_z`, `metric_mean_z`, `metric_anomaly_count`, `metric_value_delta`, `metric_count_drop_shift`, `abnormal_metric_rows` |
| trace | `trace_duration_z`, `trace_duration_delta`, `trace_count_delta`, `trace_count_rise_shift`, `trace_count_drop_shift`, `trace_endpoint_shift`, `trace_error_rate`, `trace_status_code_shift`, `trace_self_duration_relative_shift`, `abnormal_trace_rows`, `topology_in_degree`, `topology_out_degree` |
| log | `log_count_delta`, `log_error_rate`, `log_template_delta` |

`enabled_features` is the subset for the enabled modalities. Disabled modalities
contribute none of their feature names.

## When to use / when not

- Use when the incident window is already known (split done by an upstream stage) and
  you want a **rich, multi-modal evidence vector per service** plus the call graph,
  to rank with `role_alignment` (the CERA pair) — topology-aware, role-graded
  ranking, not "sort by one feature".
- Works metric-only, trace-only, log-only, or any combination via
  `enabled_modalities` (the original CERA ablation subclasses collapse into this one
  parameter).
- Prefer `multimodal_threshold` → `weighted_voting` for per-modality detector hits +
  voting. Prefer the metric-level featurizers (`robust_scorer` / `z_score` /
  `stable_anomaly_recovery`) for a single per-`component:metric` deviation.

## Key parameters

| Parameter | Default | Meaning |
|-----------|---------|---------|
| `enabled_modalities` | `None` (= all of metric/trace/log) | Modalities to compute; replaces the per-ablation subclasses. |
| `service_columns` | k8s/service candidates (`service_name`, `service`, `instance`, `attr.k8s.*`) | Ordered candidate columns identifying a row's service. |
| `parent_service_column` | `"parent_service"` | Pre-resolved parent-service column (else derived from span linkage). |
| `span_name_column` | `"span_name"` | Endpoint/operation column for endpoint & status distribution shifts. |
| `duration_column` | `"duration"` | Span duration column. |
| `metric_name_column` / `metric_value_column` | `"metric"` / `"value"` | Long-format metric name / value columns. |
| `message_columns` | `message, body, content, log` | Candidate log message columns. |
| `status_error_columns` | `status_code, http.status_code, status` | Columns scanned for `trace_error_rate`. |
| `status_shift_columns` | http/status candidates (`attr.http.response.status_code`, `http.status_code`, `status_code`, `attr.status_code`, `status`) | Columns for the status-code distribution shift. |
| `log_error_keywords` | `error, exception, fail, timeout, critical, fatal` | Keywords marking an error log line. |
| `min_sample_count` | `5.0` | Minimum rows before a count-drop / distribution / self-duration shift is trusted. |
| `anomaly_z_threshold` | `3.0` | z above which a metric counts toward `metric_anomaly_count`. |

Column-name lists are schema-level defaults (override per dataset); the numeric
thresholds are sensible defaults, not a rigid contract.

## Interpretation

- High `metric_max_z` / `trace_duration_z` flags a service whose metric or latency
  moved far from baseline; `*_delta` are the raw absolute moves.
- `*_shift` features capture **distributional** change (which endpoints / status
  codes / request volumes changed), scaled by `log1p(sample_count)` so they stay
  robust on noisy low-traffic services.
- `topology_in_degree` / `topology_out_degree` summarize the service's position in
  the abnormal call graph; `evidence.trace_edges` is the graph itself.
- Values are **raw and non-negative** — do **not** `log1p` or weight them here; the
  ranker owns that. Keeping them raw makes each value directly interpretable.
- Graceful degradation: a modality with no frames simply yields no features for its
  names; with no resolvable `trace_edges` the ranker drops parent-context
  propagation (context weight 0) and degenerates to pure evidence-burden ordering.
- Zero handling: exact-zero values are omitted from `features` but the service still
  appears in `evidence.services`, so the ranker reconstructs a dense 0.0 default —
  reproduce this, or the matrix the ranker expects will be wrong.
