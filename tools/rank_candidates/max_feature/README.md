# max_feature — rank entities by one feature family (fairly normalized)

Stage-4 (rank_candidates) ranker. Sorts entities by a single feature family,
optionally with per-metric normalization so different-scale metrics compete
fairly — or by a weighted fusion of several normalized families.

## Core idea

A single-feature detector already concentrates the signal into one number per
entity; ranking is then "sort by that number, descending". The only subtlety is
**scale**: when entities are `component:metric` pairs, a large-unit metric (bytes)
would otherwise swamp a small-unit one (a 0..1 rate). Normalizing **within each
metric group** removes the unit so the score answers "is this the most anomalous
entity *for its metric*", while the raw magnitude is kept for tie-breaking and as
evidence. Fusing several normalized families lets you blend, say, magnitude with
onset-earliness.

## Procedure

1. **Pick the feature family.** Default to the first family in `features`, or the
   one named by `feature_name`.
2. **Per-metric cross-metric normalization** (default on, single-family only). Split
   each `entity_id` on `":"` into `component[:metric]`; group entities by their
   `metric` part. Min-max each group independently to `[0, 1]`:
   `score = (v - lo) / (hi - lo)`. A group with one entity scores `1.0` (sole signal
   for that metric); a perfectly flat multi-entity group scores `0.0` (nobody stands
   out). Keep the raw value as the tie-breaker. Skip this step for component-level
   entities (no `:metric` to group by) and for weighted fusion.
3. **Sort** entities by `(score, raw_value)` descending; raw magnitude only breaks
   ties between equal normalized scores.
4. **Weighted fusion** (when `feature_weights={family: weight}` is given, overrides
   single-family): min-max each named family **globally** across all entities, then
   `score(entity) = Σ_family weight · normalized_value`. Record each family's weighted
   contribution as evidence.
5. **(Legacy) global normalize**: a single global min-max of the chosen family is a
   monotonic rescale and does **not** reorder a single family — prefer cross-metric
   normalization; it only matters when comparing fused inputs.
6. Truncate to `top_n`; set `confidence = score / top_score`.

## Input / Output

- **Input** — a `Features` dict from any stage-3 tool:
  `{"features": {family: {entity_id: value}}, "evidence": {...}}`. `entity_id`
  may be `component` or `component:metric` (split on the first `":"`).
- **Output** — `Candidate_RCs`, the list contract from
  `tools/rank_candidates/README.md`:
  `[{component, metric, entity_id, score, rank, confidence, evidence}]`, sorted by
  `score` descending, `rank` 1-based, `confidence` in `0..1`. `metric` is the part
  after `":"` (or `None` for component-level entities). `evidence` carries the
  entity's value in every present family plus its fusion contributions.

## When to use / when not

- The natural ranker for **single-feature detectors**: `robust_scorer`
  (`metric_max_shift`), `z_score` (`zscore_abs_severity`),
  `stable_anomaly_recovery` (`sar_abs_severity`).
- Use **weighted fusion** to blend a few comparable families into one order.
- Not for multi-modal vote lists (use `weighted_voting`) or for tiered causal
  evidence over a call graph (use `role_alignment`).
- Caveat: with cross-metric normalization on, several entities can legitimately
  tie at `1.0` (each tops its own metric) — read raw magnitude from
  `evidence.features` to disambiguate. With it off, a big-unit metric can dominate.

## Key parameters

| Parameter | Default | Meaning |
|-----------|---------|---------|
| `feature_name` | `None` | Family to rank by; `None` = first family in `features`. |
| `feature_weights` | `None` | `{family: weight}` for weighted fusion (overrides `feature_name`). |
| `cross_metric_normalize` | `True` | Min-max each metric group independently before ranking; ignored for fusion / component-level entities. |
| `normalize` | `False` | Global min-max of the chosen family (monotonic; does not reorder a single family). |
| `top_n` (call arg) | `None` | Truncate the ranked list. |

## Interpretation

- With cross-metric normalization on, `score` is a **within-metric** 0..1 value, not
  a raw magnitude — it ranks "most anomalous *for this metric*". Pull absolute size
  from `evidence.features`.
- `confidence = score / top_score` reads how dominant the leader is.
- Magnitude is a **lead, not a verdict**: also weigh onset timing and let stage-5
  topology / causal reasoning confirm the true root cause. A common pitfall is
  trusting a raw-magnitude leader that is simply a large-unit metric.
