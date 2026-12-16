# role_alignment — ordinal-tier evidence energy + topology role alignment

Stage-4 (rank_candidates) ranker — the ranking half of **CERA** (Causal Evidence
Role Alignment). It does not sort by a feature; it scores each service through a
four-step pipeline (evidence-role tiers → synthesized energy ladder → endpoint
support gate → topology parent-context propagation), then ranks by the result.

## Core idea

Different evidence features carry different *causal weight*: a 500-status surge is
far more diagnostic of a root cause than a mild metric z-score. CERA encodes this
as an **ordinal tier per feature** and turns tiers into numeric energies **purely
from their ordering and count** — so the weighting reflects causal role, not
hand-tuned per-feature constants. It then fixes two failure modes: a trace
endpoint shift is only trusted when corroborated by status/rate shifts (the
**support gate**), and a true upstream root cause is credited with the burden it
induced downstream by **propagating parent evidence to children along the call
graph**, scaled by how sink-heavy the graph is. The result ranks the inducing
cause above noisy entry or leaf services.

## Procedure

Let services be the rows and the causal-evidence feature vocabulary the columns.

1. **Assemble the matrix.** Resolve the service universe (`evidence.services`, else
   the union of services in `features`). Order columns by the built-in tier-map
   order (present features first, extras appended sorted). Fill cell
   `M[service, feature] = features[feature][service]`, coerced to a **finite,
   non-negative** float (NaN / inf / negatives → 0). If `normalize` (default on),
   apply `log1p` to every cell.

2. **Evidence-role tiers → energy ladder.** Each feature maps to one ordinal tier
   `DISABLED(0) < BACKGROUND(1) < BASELINE(2) < SUPPORT(3) < LOCAL(4) < HIGH(5)
   < ROOT(6) < CRITICAL(7)` (unknown features → `BASELINE`). Synthesize a numeric
   energy per tier from ordering + count alone (no per-feature tuning):

   ```
   low = [BACKGROUND, BASELINE, SUPPORT, LOCAL]        # tier ints 1,2,3,4
   step = 1 / len(low)                                  # 0.25
   energy[DISABLED] = 0
   for t in low: energy[t] = 1.0 + step*(int(t) - int(BASELINE))   # 0.75,1.0,1.25,1.5
   root_floor       = energy[LOCAL] * len(low)          # 1.5 * 4 = 6.0
   energy[HIGH]     = root_floor                         # 6.0
   energy[ROOT]     = root_floor + len(low)              # 10.0
   energy[CRITICAL] = 2 ** ceil(log2(energy[ROOT]))      # 16.0
   ```

   yielding `{DISABLED:0, BACKGROUND:0.75, BASELINE:1.0, SUPPORT:1.25, LOCAL:1.5,
   HIGH:6.0, ROOT:10.0, CRITICAL:16.0}`. Weight the matrix column-wise:
   `W = M * energy[tier(feature)]`.

3. **Endpoint support gate** (default on). Needs columns `trace_endpoint_shift`,
   `trace_status_code_shift`, `trace_count_rise_shift` — if any is missing, or the
   endpoint column is all-zero, skip. Define a **positive-rank view** of a vector:
   among strictly-positive entries, rank them ascending by value and assign
   `rank / (#positives)` (largest positive → 1.0, smallest → `1/#pos`); zeros stay
   0. Compute the endpoint view and the two support views (status, rise). Weight
   each support by `cosine(endpoint_view, support_view)` (clamped to `[0,1]`; a
   degenerate/zero similarity → 0). If all cosines are 0, fall back to a binary
   "has any positive" indicator per support; if neither is active, skip. Normalize
   the support weights to sum 1, form `support = Σ w_k · support_col_k`, take its
   positive-rank view, and set
   `endpoint_factor = endpoint_view + support_view(support)`. Replace the endpoint
   column with `max(0, endpoint_col * endpoint_factor)`. (Corroborated endpoints are
   amplified; uncorroborated ones are not.)

4. **Evidence burden → topology alignment.** Row-sum the gated matrix into each
   service's `evidence_burden = Σ_features W[service, :]`. If `apply_parent_context`
   (default on) and `trace_edges` exist, parse edges `[[parent, child], ...]` (keep
   only edges with both endpoints in the service set and `parent != child`).
   Compute the **sink-heaviness** context weight
   `cw = |sink_nodes| / |services|`, where `sink_nodes = child_nodes − parent_nodes`
   (nodes that are only ever callees). For each service with at least one parent:

   ```
   root_energy[child] = (1 - cw) * burden[child] + cw * mean(burden[parents(child)])
   ```

   Services with no parent keep their own burden. Clamp results to be finite and
   `>= 0`. With no `trace_edges`, `cw = 0` and `root_energy == evidence_burden`
   (graceful degradation to pure evidence burden).

5. **Rank** by `root_energy` descending (ties broken by service name ascending for
   determinism); `confidence = score / top_score`.

### Built-in CERA tier map

| Tier | Features |
|------|----------|
| `CRITICAL` | `trace_status_code_shift` |
| `HIGH` | `metric_count_drop_shift`, `trace_count_rise_shift`, `trace_endpoint_shift` |
| `LOCAL` | `trace_self_duration_relative_shift`, `log_count_delta`, `log_error_rate` |
| `SUPPORT` | `topology_in_degree`, `abnormal_metric_rows`, `abnormal_trace_rows` |
| `BASELINE` | `trace_duration_delta`, `trace_count_delta`, `trace_count_drop_shift`, `trace_error_rate` |
| `BACKGROUND` | `metric_max_z`, `metric_mean_z`, `metric_anomaly_count`, `metric_value_delta`, `log_template_delta` |
| `DISABLED` | `trace_duration_z`, `topology_out_degree` |

Unknown / extra features default to `BASELINE`. (`ROOT` exists on the ladder for
ordering but no default feature occupies it.)

## Input / Output

- **Input** — a `Features` dict (any featurizer satisfying the shape, but the tier
  map is tuned for `causal_evidence`):
  - `features[feature_name][service] -> value` (raw, non-negative)
  - `evidence.services` — full service universe (optional; else the union seen in
    `features`)
  - `evidence.trace_edges` — `[[parent, child], ...]` call-graph edges (optional;
    absent → no propagation, `topology_context_weight = 0`)
- **Output** — `Candidate_RCs`, the list contract from
  `tools/rank_candidates/README.md`:
  `[{component, metric, entity_id, score, rank, confidence, evidence}]`, sorted by
  `score` descending. This ranker is **service / component-level**: `metric` is
  `None` and `entity_id == component` (no `":metric"` suffix). Per candidate,
  `evidence` carries `evidence_burden` (pre-propagation row sum),
  `topology_context_weight` (the sink-heaviness `cw`), and `top_features` (the
  highest weighted, gated feature contributions, up to `top_features_in_evidence`).

## When to use / when not

- The ranker for the **`causal_evidence` featurizer** — the pair reconstructs CERA.
  It interprets that featurizer's exact feature names as ordinal evidence roles.
- Use it when you want **topology-aware** ranking: an upstream root cause should
  accumulate the burden it induced downstream rather than be out-scored by a noisy
  entry/leaf service.
- Not for single-feature detectors (use `max_feature`) or per-modality vote lists
  (use `weighted_voting`). The tier map assumes the causal-evidence vocabulary;
  feeding arbitrary feature names makes most columns fall to `BASELINE` and erodes
  the tiering's value.

## Key parameters

| Parameter | Default | Meaning |
|-----------|---------|---------|
| `normalize` | `True` | `log1p` the feature matrix before energy weighting (matches CERA). |
| `apply_endpoint_support_gate` | `True` | Gate/amplify `trace_endpoint_shift` by corroborating status / rise shifts. |
| `apply_parent_context` | `True` | Propagate parent burden to children along `trace_edges`. |
| `feature_tiers` | `None` (built-in CERA tiers) | Override the feature→tier map as `{feature_name: tier_int 0..7}`. |
| `top_features_in_evidence` | `5` | How many top weighted features to surface per candidate. |
| `top_n` (call arg) | `None` | Truncate the ranked list. |

## Interpretation

- `evidence_burden` is the service's **own** weighted, gated evidence; `score` is
  that burden **after** topology alignment. Compare the two:
  - `score > evidence_burden` → the service **inherited** burden from upstream
    callers (it is upstream of where the symptoms surfaced — a root-cause signature).
  - `score < evidence_burden` → it **leaked** burden toward sinks (more likely a
    downstream victim that called the real culprit).
- `top_features` explains *why* a service scored high — the tiered features that
  contributed most after weighting and gating. `CRITICAL`/`HIGH` features
  (`trace_status_code_shift`, `metric_count_drop_shift`, `trace_endpoint_shift`,
  `trace_count_rise_shift`) dominate when present; pure background metrics rarely
  rank a service alone.
- Pitfalls: with `trace_edges` absent the ranking is pure evidence burden (no
  upstream credit), so an entry service may out-rank the real cause — confirm with
  stage-5 topology reasoning. An uncorroborated endpoint shift is intentionally
  *not* amplified, so a lone endpoint anomaly will not float to the top by itself.
