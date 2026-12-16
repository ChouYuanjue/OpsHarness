"""Vendored scoring core — the **single ruler** shared with TestOpsHarness.

``evaluation.py`` and ``predictions.py`` in this package are copied **verbatim** from
the standardized experiment framework so OpsHarness's evolve/evaluate scores RCA
predictions byte-for-byte identically to it:

    TestOpsHarness/utils/evaluation.py   -> standard_eval/evaluation.py
    TestOpsHarness/utils/predictions.py  -> standard_eval/predictions.py
    Vendored from TestOpsHarness @ 02b68ca

Both are stdlib-only and self-contained. **Do not edit them here** — divergence would
silently break the cross-framework consistency that is the whole point. To pick up an
upstream change, re-copy the two files and bump the commit above.

What they give us (used by ``evolve/score.py``):

* ``predictions.normalize_<family>_prediction`` — raw agent text → a clean, canonical
  prediction (best ``{...}`` candidate, reason normalized to the dataset's label set,
  numbered rank keys ``"1".."5"``, placeholders dropped).
* ``evaluation.root_causes_from_normalized_prediction`` — that dict → the standard
  ``root_causes`` list (the three ``root cause *`` fields).
* ``evaluation.score_case`` — field-point scoring of one (gt_record, pred_record):
  ``Score = MatchedPoints / TotalPoints`` with bitmask-DP optimal multi-fault
  assignment, plus Top-1/3/5 via prefix scoring.
* ``evaluation.summarize_scores`` — case rows → Acc@1/3/5, PAcc@1/3/5, AvgS@1/3/5.
* ``evaluation.records_with_merged_reason_families`` — the ``network issue`` merge variant.
"""
