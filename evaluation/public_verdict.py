#!/usr/bin/env python3
# Copyright (c) 2026 ByteDance Ltd. and/or its affiliates
# SPDX-License-Identifier: MIT

"""Project evaluator aggregates onto the only fields an evolver may receive."""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from evolve.evaluate import compare_batches


def public_verdict(before: dict, after: dict, round_number: int) -> dict:
    if type(round_number) is not int or round_number < 1:
        raise ValueError("round must be a positive integer")
    clean = []
    for aggregate in (before, after):
        if not isinstance(aggregate, dict):
            raise ValueError("input must be an aggregate object")
        for field in ("unlabeled", "missing_baseline", "stale_baseline"):
            if field in aggregate and aggregate[field] != []:
                raise ValueError(f"{field} must be empty before an outer-gate verdict")
        a = aggregate.get("aggregate", aggregate.get("baseline_aggregate", aggregate))
        if not isinstance(a, dict):
            raise ValueError("aggregate must be an object")
        accuracy, n = a.get("top1_accuracy"), a.get("n_cases", a.get("n_scored"))
        if isinstance(accuracy, bool) or not isinstance(accuracy, (int, float)) or not math.isfinite(accuracy) or not 0 <= accuracy <= 1:
            raise ValueError("top1_accuracy must be finite and in [0, 1]")
        if type(n) is not int or n < 1:
            raise ValueError("n_cases (or n_scored) must be a positive integer")
        for field in ("n_cases", "n_scored", "n_labels"):
            if field in a and (type(a[field]) is not int or a[field] != n):
                raise ValueError("case/scored/label counts disagree; resolve invalid or missing observations")
        for field in ("n_cases", "n_trajectories", "n_labeled"):
            if field in aggregate and (type(aggregate[field]) is not int or aggregate[field] != n):
                raise ValueError("outer inventory differs from scored count; resolve missing observations")
        clean.append(({"top1_accuracy": accuracy,
                       "mean_total_tokens": a.get("mean_total_tokens")}, n))
    (before_metrics, n), (after_metrics, m) = clean
    if n != m:
        raise ValueError("before/after case counts differ; verify the same frozen verification bed B")
    gate = compare_batches(before_metrics, after_metrics)
    # Explicit allowlist: never forward private case-level reports or paths.
    fields = ("before", "after", "delta")
    return {"schema_version": 2, "round": round_number, "n_cases": n,
            "non_regression": gate["non_regression"],
            "accuracy_not_regressed": gate["accuracy_not_regressed"],
            "cost_not_increased": gate["cost_not_increased"],
            "top1_accuracy": {k: gate["top1_accuracy"][k] for k in fields},
            "tokens": {k: gate["tokens"][k] for k in fields}}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--before", required=True, type=Path)
    p.add_argument("--after", required=True, type=Path)
    p.add_argument("--round", required=True, type=int)
    p.add_argument("--output", required=True, type=Path)
    args = p.parse_args()
    try:
        out = public_verdict(json.loads(args.before.read_text()), json.loads(args.after.read_text()), args.round)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(out, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        print(json.dumps(out, allow_nan=False))
    except (ValueError, OSError) as exc:
        p.exit(2, f"error: {exc}\n")


if __name__ == "__main__":
    main()
