# Copyright (c) 2026 ByteDance Ltd. and/or its affiliates
# SPDX-License-Identifier: MIT

"""The two evolve gates: evolver's strictly-better vs verifier's non-regression.

Both gate on the aligned headline metric **Top-1 accuracy** (the agent's #1 answer), with
mean tokens as the cost axis. **Avg Score** is reported separately.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from evolve import evaluate  # noqa: E402


def agg(top1_acc, avg_score, tokens):
    return {"top1_accuracy": top1_acc, "avg_score": avg_score,
            "accuracy": top1_acc, "mean_total_tokens": tokens,
            "mean_duration_ms": 1000.0}


def test_strict_improvement_passes_both_gates():
    c = evaluate.compare_batches(agg(0.5, 0.6, 100_000), agg(0.75, 0.8, 95_000))
    assert c["strictly_better"] is True and c["pass"] is True
    assert c["non_regression"] is True


def test_flat_result_is_non_regression_but_not_strictly_better():
    # verifier accepts (testbed may legitimately stay flat); evolver must keep going
    c = evaluate.compare_batches(agg(0.6, 0.7, 100_000), agg(0.6, 0.7, 101_000))
    assert c["non_regression"] is True
    assert c["strictly_better"] is False


def test_avg_score_gain_alone_is_not_strictly_better():
    c = evaluate.compare_batches(agg(0.6, 0.6, 100_000), agg(0.6, 0.72, 100_000))
    assert c["non_regression"] is True
    assert c["strictly_better"] is False


def test_token_reduction_at_equal_accuracy_is_strictly_better():
    # Top-1 accuracy flat but Avg Score up (better ranking / partial coverage) + cheaper
    c = evaluate.compare_batches(agg(0.6, 0.6, 100_000), agg(0.6, 0.72, 99_000))
    assert c["strictly_better"] is True


def test_accuracy_regression_fails_both_gates():
    c = evaluate.compare_batches(agg(0.8, 0.8, 100_000), agg(0.6, 0.7, 50_000))
    assert c["accuracy_not_regressed"] is False
    assert c["non_regression"] is False and c["strictly_better"] is False


def test_cost_blowup_blocks_both_gates_even_with_accuracy_gain():
    c = evaluate.compare_batches(agg(0.5, 0.5, 100_000), agg(0.9, 0.9, 140_000))
    assert c["cost_not_increased"] is False
    assert c["non_regression"] is False
    assert c["strictly_better"] is False


def test_small_cost_drift_within_5pct_tolerated():
    c = evaluate.compare_batches(agg(0.5, 0.5, 100_000), agg(0.7, 0.7, 104_000))
    assert c["cost_not_increased"] is True and c["strictly_better"] is True
