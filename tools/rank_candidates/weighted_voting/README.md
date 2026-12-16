# weighted_voting — position-weighted voting across modalities

Stage-4 (rank_candidates) ranker for multi-modal featurizers. Fuses several
per-modality ranked candidate lists by giving each candidate a vote that decays
with its rank position and scales with its modality's trust weight, then sums the
votes per component.

## Core idea

When metrics, traces, and logs each independently nominate a ranked shortlist of
suspects, a component that several modalities place near the top is more credible
than one a single modality ranks first. Rank position carries most of the
information (the exact detector scores are on incommensurable scales), so each
modality "votes" using only rank: high rank = many votes, decaying linearly. A
per-modality weight lets you trust one signal more than another. Cross-modal
agreement therefore surfaces naturally as a high summed vote.

## Procedure

1. Read the per-modality candidate lists from `evidence.modality_candidates`:
   `{modality: [candidate, ...]}`, each list already ranked best-first, each
   `candidate = {component, score, evidence, ...}`.
2. For each modality, take its first `top_k_per_modality` candidates. For the
   candidate at **0-based position `i`**, with modality weight `w`:
   `vote = (top_k_per_modality - i) * w`. So rank 1 (i=0) earns `top_k * w`,
   decaying by `w` per position down to `1 * w` at the bottom of the window.
3. Accumulate votes per `component` **summed across all modalities**:
   `score(component) = Σ_modality vote_in_that_modality`. Unknown modalities use
   weight `1.0`.
4. Sort components by total votes descending; truncate to `top_n`; set
   `confidence = score / top_score`.
5. Record per-modality breakdown (each modality's vote, the candidate's original
   rank and raw score) as evidence.

## Input / Output

- **Input** — a `Features` dict carrying
  `evidence.modality_candidates = {modality: [{component, score, evidence}, ...]}`
  (the shape `multimodal_threshold` emits). The `features` block is not used by
  this ranker.
- **Output** — `Candidate_RCs`, the list contract from
  `tools/rank_candidates/README.md`:
  `[{component, metric, entity_id, score, rank, confidence, evidence}]`, sorted by
  `score` descending. This ranker is **component-level**: `metric` is `None` and
  `entity_id == component`. `evidence.modality_scores` gives each modality's vote
  contribution; `evidence.modalities` carries the per-modality raw score, original
  rank, and detector evidence.

## When to use / when not

- The natural ranker for `featurization/multimodal_threshold`, whose evidence
  packs the per-modality candidate lists this ranker consumes.
- Any time you have several already-ranked candidate lists to fuse by rank
  position rather than by a shared numeric scale.
- Not for a single feature family (use `max_feature`) or for tiered causal
  evidence over a call graph (use `role_alignment`).

## Key parameters

| Parameter | Default | Meaning |
|-----------|---------|---------|
| `top_k_per_modality` | `5` | Candidates considered per modality (also the top vote value). |
| `modality_weights` | `{metrics: 1.2, traces: 1.0, logs: 1.0}` | Per-modality vote weight; unknown modalities default to `1.0`. |
| `top_n` (call arg) | `None` | Truncate the ranked list. |

## Interpretation

- A score driven by **multiple** modalities is stronger than the same score from
  one modality — inspect `evidence.modality_scores` to see the spread.
- Raise `modality_weights["metrics"]` (or whichever) when that signal is the most
  trustworthy in your dataset; the default already nudges metrics slightly.
- Votes encode rank agreement, not magnitude — a component that is rank 1 in one
  modality but absent elsewhere can still lose to one that is rank 2–3 everywhere.
  Treat the ranking as a lead and confirm with stage-5 reasoning.
