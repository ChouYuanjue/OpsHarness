# Rank Candidates

Stage-4 tools. Given a `Features` dict (from stage 3), fuse/sort the feature
values into a ranked list of root-cause candidate entities with scores.

Each algorithm lives in its own subfolder (`rank_candidates/<algorithm>/`) as an
**algorithm idea card** (`README.md`) you read and then implement yourself in Python —
there is no importable template. An implementation depends only on the `Features`
contract (not on a specific detector/featurizer) and **returns the `Candidate_RCs`
plain list below**.

## Input — `Features`

The plain dict produced by any stage-3 tool (`{"features": {...}, "evidence": {...}}`).
Ranking strategies are intentionally detector-agnostic: they read the documented
`Features` shape, so any featurizer's output can be fed into any ranker whose
expectations it satisfies.

## Output — `Candidate_RCs` (plain list of dicts)

```python
[
    {
        "component": "os_001",
        "metric": "cpu_usage",            # None / "" for component-level entities
        "entity_id": "os_001:cpu_usage",
        "score": 50.0,                    # ranking score (higher = stronger)
        "rank": 1,                        # 1-based
        "confidence": 1.0,                # score normalised to the top candidate (0..1)
        "evidence": { ... }               # contributing feature values / modality breakdown
    },
    ...
]
```

`Entity` = `(component, metric)`; each candidate is `(Entity, score)` plus rank
and evidence. The list is sorted by `score` descending.

## How downstream uses it

Stage 5 (final reasoning, done by the agent) takes `Candidate_RCs` and applies
ops knowledge / topology / causal analysis to pick the true root cause and infer
its fault type.

## Available algorithms

| Algorithm | Expects | Idea |
|-----------|---------|------|
| [storage_contrast](storage_contrast/) | storage and host features | Check queue pressure against peer I/O wait, allocation, memory and recovery. |
| [competing_groups](competing_groups/) | candidate events with episode-local support | Compare alternatives for a pair of failures while holding shared evidence fixed. |
| `max_feature` | one chosen feature family `{entity: value}` | Sort entities by that feature value. The natural ranker for single-feature detectors (`robust_scorer`, `z_score`, `stable_anomaly_recovery`). Min-max normalises **per metric** by default so different-scale metrics compare fairly; can also rank by a weighted fusion of several normalised feature families. |
| `weighted_voting` | per-modality ranked candidate lists (in `Features.evidence.modality_candidates`) | Position-weighted voting across modalities (metrics/traces/logs). The ranker for `multimodal_threshold`. |
| `role_alignment` | the `causal_evidence` feature vocabulary + `Features.evidence.trace_edges` | Ordinal evidence-role tiers → energy ladder + endpoint support gate + topology parent-context propagation. The ranker for `causal_evidence` (= CERA). |
