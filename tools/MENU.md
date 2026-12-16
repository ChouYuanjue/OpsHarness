# OpsHarness Diagnostic Tools

Tools are grouped by **what they compute**. Each is an **idea card** — a `README.md`
describing the core idea, procedure, and I/O contract. You read the card and **implement
the algorithm yourself** in efficient Python against the active dataset's schema (see its
L1 knowledge); there is no code to import. Read the category README first for the group's
plain-dict contract, then the algorithm card for how to compute it. Reach for a card when
it fits the analysis in front of you.

| Group | Output | Given |
|-------|--------|-------|
| [anomaly_time_detection](anomaly_time_detection/README.md) | `AnomalyTime` (List[TimeRange]) | symptom metrics → find when they deviate |
| [featurization](featurization/README.md) | `Features` ({feature: {entity: value}}) | an `AnomalyTime` → score how much each entity changed |
| [rank_candidates](rank_candidates/README.md) | `Candidate_RCs` ([(entity, score)]) | `Features` → fuse/sort into ranked suspects |

The plain-dict contracts that flow between groups are defined in each category README, and
the groups are decoupled: any anomaly-time detector feeds any featurizer that accepts its
`AnomalyTime`, and any featurizer feeds a compatible ranker. Combine them however the
evidence warrants.

## [anomaly_time_detection](anomaly_time_detection/README.md)

Given symptom metrics, find when they deviate. Output: `AnomalyTime`.

| Algorithm | Granularity | Use when |
|-----------|-------------|----------|
| [symptom_episodes](anomaly_time_detection/symptom_episodes/) | multivariate | Several separated latency bursts. Compare persistence and affected services before tracing individual calls. |
| [operation_onset](anomaly_time_detection/operation_onset/) | univariate | Test a sustained rise in slow requests on one operation when aggregate timings are ambiguous. |
| [flow_onset](anomaly_time_detection/flow_onset/) | multivariate | Joint timing of a sustained call volume drop and latency rise with recovery. |
| [z_score](anomaly_time_detection/z_score/) | univariate | Fast, robust onset detection; zero-baseline aware (errors from 0). |
| [bocpd](anomaly_time_detection/bocpd/) | multivariate | Several correlated symptoms; want one coherent change point. |
| [prepost_median_contrast](anomaly_time_detection/prepost_median_contrast/) | multivariate | Short incident windows; want the strongest local onset across symptoms. |
| [stable_anomaly_recovery](anomaly_time_detection/stable_anomaly_recovery/) | univariate | Transient bursts that spike then recover. |

## [featurization](featurization/README.md)

Given an `AnomalyTime`, split normal vs abnormal and score each entity. Output: `Features`.

| Algorithm | Entity level | Features |
|-----------|--------------|----------|
| [compact_evidence](featurization/compact_evidence/) | `component` | Short service incidents. Three metric contrasts plus five optional span and topology features. |
| [common_callers](featurization/common_callers/) | `service` | Compare two RPC episodes across shared callers, checking recovery and the last successful completions. |
| [replica_scope](featurization/replica_scope/) | `component` | Compare synchronized working-set increases across replicas with isolated restarts and host-wide shifts. |
| [process_phase](featurization/process_phase/) | `component` | For a single stalling caller, compare periodic starts and finishes across its call types and peers. |
| [poll_timing](featurization/poll_timing/) | `component` | Find a host whose normally periodic metrics arrive late together during a stall and recover together. Use original timestamps. |
| [resource_plateau](featurization/resource_plateau/) | `component:metric` | Compare a sustained, recovered resource change with the timing of a stall and competing transport evidence. |
| [paired_activity](featurization/paired_activity/) | `component:metric` | Short increases in read volume and operation rate on the same device, with onset bounds and capacity controls. |
| [latency_shape](featurization/latency_shape/) | `component` | Operation-level quantile changes for broad delay versus repeated long tails. |
| [datagram_errors](featurization/datagram_errors/) | `component` | Compare receive errors and buffer pressure alongside transport retries in separate episodes. |
| [endpoint_contrast](featurization/endpoint_contrast/) | `component` | Shared delay across independent receivers versus shared delay across independent senders. |
| [finish_alignment](featurization/finish_alignment/) | `component` | When direct links are sparse, compare service completion times to gateway access seconds and check another service. |
| [boundary_wait](featurization/boundary_wait/) | `component` | Matched parent/child gaps by receiver, outbound control and replica contrast. Useful when many upstream requests slow down. |
| [synchronous_waits](featurization/synchronous_waits/) | `component` | Rare simultaneous delays across callers to one receiver despite ordinary P90 and continuing traffic. |
| [replica_interruption](featurization/replica_interruption/) | `component` | Compare a temporary gap in local activity with connection changes on this replica and its peers. |
| [route_gap](featurization/route_gap/) | `component` | Compare access and internal timings on several routes, including excess one-second stalls, with an unrelated route as control. |
| [proxy_gap](featurization/proxy_gap/) | `component` | Match caller and receiver proxy timings to test whether a storage exception explains all the waiting. |
| [causal_evidence](featurization/causal_evidence/) | `component` | Fixed multi-modal causal-evidence feature vocabulary per service + trace-topology edges. Pairs with `role_alignment` (= CERA). |
| [robust_scorer](featurization/robust_scorer/) | `component:metric` | `metric_max_shift` (robust deviation). |
| [z_score](featurization/z_score/) | `component:metric` | `zscore_abs_severity` / `zscore_peak_value` / `zscore_duration`. |
| [stable_anomaly_recovery](featurization/stable_anomaly_recovery/) | `component:metric` | `sar_abs_jump` / `sar_abs_severity` / `sar_peak_value`. |
| [multimodal_threshold](featurization/multimodal_threshold/) | `component` | metric/trace/log detector scores + per-modality candidate lists. |

## [rank_candidates](rank_candidates/README.md)

Given `Features`, fuse/sort into ranked candidates. Output: `Candidate_RCs`.

| Algorithm | Expects | Idea |
|-----------|---------|------|
| [storage_contrast](rank_candidates/storage_contrast/) | device, memory, placement and capacity evidence | Separate host location from congestion, temporary writes and allocation. |
| [competing_groups](rank_candidates/competing_groups/) | event features and their controls | Two failures. Hold shared evidence fixed and check the disputed event against an independent alternative. |
| [role_alignment](rank_candidates/role_alignment/) | `causal_evidence` features + trace edges | Ordinal evidence-role energy + endpoint support gate + topology parent-context. For `causal_evidence`. |
| [max_feature](rank_candidates/max_feature/) | one feature family (or weighted fusion) | Sort entities by a feature value. For `robust_scorer` / `z_score` / SAR. |
| [weighted_voting](rank_candidates/weighted_voting/) | per-modality candidate lists | Position-weighted voting across modalities. For `multimodal_threshold`. |

`causal_evidence` / `role_alignment` use trace topology; when traces are absent they
degrade gracefully to pure evidence-burden ranking, and on a metrics-only dataset
`robust_scorer` + `max_feature` is a lighter fit.

> **Loading data is your own job** — there is no data-access tool. Use the dataset
> profile and L1 knowledge (on-disk layout, file patterns, schema, timestamp units) to
> write the queries you need. Keep them cheap: open only the partition(s) overlapping your
> window and filter on read — never load whole day/trace files into memory.
