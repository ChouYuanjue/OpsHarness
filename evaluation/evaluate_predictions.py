#!/usr/bin/env python3
# Copyright (c) 2026 ByteDance Ltd. and/or its affiliates
# SPDX-License-Identifier: MIT

"""Offline, evaluator-only scoring with an explicit complete method/run inventory."""

from __future__ import annotations

import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))
from evolve.standard_eval import evaluation as E  # noqa: E402
from evolve.standard_eval import predictions as P  # noqa: E402

KEY_FIELDS = ("dataset", "system", "incident_id", "query_id")
METRICS = tuple(f"A@{k}" for k in E.TOPK_VALUES)
NORMALIZERS = {
    "openrca": P.normalize_openrca_prediction,
    "rcaeval": P.normalize_rcaeval_prediction,
    "rcabench": P.normalize_rcabench_prediction,
    "aiops2025": P.normalize_aiops2025_prediction,
}
STATUSES = {"ok", "error", "timeout", "invalid_output", "missing"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, f"duplicate JSON object key: {key}")
        result[key] = value
    return result


def _reject_constant(value):
    raise ValueError(f"non-finite JSON number: {value}")


def load_rows(path):
    """JSON array or JSONL; reject duplicate object keys rather than overwriting."""
    path = Path(path)
    text = path.read_text(encoding="utf-8")
    kwargs = {"object_pairs_hook": _unique_object, "parse_constant": _reject_constant}
    if path.suffix.lower() in {".jsonl", ".ndjson"}:
        rows = [json.loads(line, **kwargs) for line in text.splitlines() if line.strip()]
    else:
        rows = json.loads(text, **kwargs)
    require(isinstance(rows, list) and rows, f"{path}: expected nonempty rows")
    require(all(isinstance(row, dict) for row in rows), f"{path}: every row must be an object")
    return rows


def identifier(row, field):
    value = row.get(field)
    require(isinstance(value, str) and value and value == value.strip(),
            f"{field} must be a nonempty string without surrounding whitespace")
    return value


def query_key(row):
    key = tuple(identifier(row, name) for name in KEY_FIELDS)
    require(key[0] in NORMALIZERS, f"unsupported dataset family: {key[0]}")
    return key


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":")).encode()).hexdigest()


def file_digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def validate_roots(roots, *, truth):
    require(isinstance(roots, list), "root_causes must be a list")
    if truth:
        require(bool(roots), "truth root_causes cannot be empty")
    else:
        require(len(roots) <= 5, "predictions support at most five ranked roots")
    allowed = set(E.ROOT_CAUSE_FIELDS) | ({"time_tolerance_minutes"} if truth else set())
    for root in roots:
        require(isinstance(root, dict), "each root cause must be an object")
        require(not (set(root) - allowed), f"unknown root cause fields: {set(root) - allowed}")
        for field in E.ROOT_CAUSE_FIELDS:
            value = root.get(field)
            valid = value is None or isinstance(value, str)
            if field == E.FIELD_COMPONENT and isinstance(value, list):
                valid = bool(value) and all(isinstance(x, str) and x.strip() for x in value)
            require(valid, f"invalid value for {field}: {value!r}")
        if truth:
            require(any(E.has_value(root.get(f)) for f in E.ROOT_CAUSE_FIELDS),
                    "each truth root must contain at least one scored field")
            if E.has_value(root.get(E.FIELD_TIME)):
                require(E.parse_datetime(root[E.FIELD_TIME]) is not None,
                        "truth time must use YYYY-MM-DD HH:MM:SS")
            if "time_tolerance_minutes" in root:
                tolerance = root["time_tolerance_minutes"]
                require(type(tolerance) is int and tolerance > 0,
                        "per-root time_tolerance_minutes must be a positive integer")


def prediction_roots(row):
    status = row.get("status")
    require(isinstance(status, str) and status in STATUSES,
            f"status must be one of {sorted(STATUSES)}")
    sources = [name for name in ("answer", "root_causes") if name in row]
    if status != "ok":
        require(not sources or all(row[name] in ({}, [], None) for name in sources),
                "failed prediction rows must not carry an answer")
        return []
    require(len(sources) == 1, "ok prediction needs exactly one of answer or root_causes")
    if sources[0] == "root_causes":
        roots = row["root_causes"]
        validate_roots(roots, truth=False)
        require(bool(roots), "empty ok prediction: use status=invalid_output")
        return roots
    answer = row["answer"]
    require(isinstance(answer, dict) and 1 <= len(answer) <= 5,
            "answer must be a rank-keyed object with 1 to 5 entries")
    require(set(answer) == {str(i) for i in range(1, len(answer) + 1)},
            "answer ranks must be consecutive string keys starting at 1")
    validate_roots(list(answer.values()), truth=False)
    normalized = json.loads(NORMALIZERS[row["dataset"]](json.dumps(answer)))
    return E.root_causes_from_normalized_prediction(row["dataset"], normalized)


def summarize_groups(rows, fields):
    groups = defaultdict(list)
    for row in rows:
        groups[tuple(row[name] for name in fields)].append(row)
    result = []
    for key, members in sorted(groups.items()):
        result.append({
            **dict(zip(fields, key)),
            "n_queries": len(members),
            "n_incidents": len({tuple(row[name] for name in KEY_FIELDS[:3]) for row in members}),
            "metrics": {name: sum(row["metrics"][name] for row in members) / len(members)
                        for name in METRICS},
        })
    return result


def evaluate_rows(truths, predictions, *, methods, runs, time_tolerance_minutes=1,
                  merge_reason_families=False):
    """Return query, incident, system, and macro results; never score an intersection."""
    require(type(time_tolerance_minutes) is int and time_tolerance_minutes >= 0,
            "time_tolerance_minutes must be a nonnegative integer")
    require(methods and runs, "explicit methods and runs inventories are required")
    for values, name in ((methods, "method"), (runs, "run_id")):
        require(len(set(values)) == len(values), f"duplicate {name} inventory")
        for value in values:
            identifier({name: value}, name)
    truth_by_key = {}
    for truth in truths:
        key = query_key(truth)
        require(key not in truth_by_key, f"duplicate truth query: {key}")
        validate_roots(truth.get("root_causes"), truth=True)
        if "subset" in truth:
            identifier(truth, "subset")
        truth_by_key[key] = truth
    require(bool(truth_by_key), "truth inventory cannot be empty")
    prediction_by_key = {}
    parsed = {}
    for row in predictions:
        key = query_key(row)
        method, run = identifier(row, "method"), identifier(row, "run_id")
        require(method in methods and run in runs, f"unexpected method/run: {(method, run)}")
        require(key in truth_by_key, f"prediction query absent from truth inventory: {key}")
        full_key = (method, run, *key)
        require(full_key not in prediction_by_key, f"duplicate prediction: {full_key}")
        truth = truth_by_key[key]
        require(row.get("subset", truth.get("subset", key[1])) == truth.get("subset", key[1]),
                f"prediction/truth subset mismatch: {key}")
        prediction_by_key[full_key] = row
        parsed[full_key] = prediction_roots(row)
    expected = {(method, run, *key) for method in methods for run in runs for key in truth_by_key}
    missing = expected - set(prediction_by_key)
    require(not missing, f"missing {len(missing)} predictions; first: {sorted(missing)[:3]}. "
            "Export explicit timeout/error/missing rows to include failed attempts as zero.")
    policy = {"scorer": "evolve.standard_eval.evaluation.score_case",
              "scorer_sha256": file_digest(REPO_ROOT / "evolve/standard_eval/evaluation.py"),
              "normalizer_sha256": file_digest(REPO_ROOT / "evolve/standard_eval/predictions.py"),
              "time_tolerance_minutes": time_tolerance_minutes,
              "merge_reason_families": merge_reason_families}
    scored = []
    for full_key in sorted(expected):
        method, run, *parts = full_key
        key = tuple(parts)
        truth, prediction = truth_by_key[key], prediction_by_key[full_key]
        subset = truth.get("subset", key[1])
        gt_record = {"dataset": key[0], "subset": subset, "case_key": json.dumps(key),
                     "case_id": key[2], "query_index": key[3], "root_causes": truth["root_causes"]}
        pred_record = {**gt_record, "root_causes": parsed[full_key], "status": prediction["status"]}
        if merge_reason_families:
            gt_record = E.record_with_merged_reason_families(gt_record)
            pred_record = E.record_with_merged_reason_families(pred_record)
        result = E.score_case(gt_record, pred_record, time_tolerance_minutes=time_tolerance_minutes)
        require(result["status"] != "invalid_gt", f"invalid truth: {key}")
        scored.append({
            "schema_version": 1, **dict(zip(KEY_FIELDS, key)), "subset": subset,
            "method": method, "run_id": run, "status": prediction["status"],
            "truth_digest": digest({"subset": subset, "root_causes": truth["root_causes"]}),
            "scoring_policy": policy,
            "metrics": {f"A@{k}": int(result[f"Top{k}Correct"]) for k in E.TOPK_VALUES},
            "score": result,
        })
    incidents = summarize_groups(scored, ("method", "run_id", *KEY_FIELDS[:3]))
    systems = summarize_groups(scored, ("method", "run_id", "dataset", "system"))
    macro = []
    for method in methods:
        for run in runs:
            members = [row for row in systems if row["method"] == method and row["run_id"] == run]
            macro.append({"method": method, "run_id": run, "n_systems": len(members),
                          "metrics": {name: sum(row["metrics"][name] for row in members) / len(members)
                                      for name in METRICS}})
    summary = {
        "schema_version": 1, "unit": "fraction", "methods": list(methods), "runs": list(runs),
        "n_queries_per_run": len(truths),
        "n_incidents_per_run": len({key[:3] for key in truth_by_key}),
        "aggregation": "unweighted mean across (dataset,system) of query-mean TopKCorrect",
        "scoring_policy": policy, "system_macro": macro,
        "note": "Incident rows are query means for audit; they do not replace query-weighted system scores.",
    }
    return {"scores": scored, "incidents": incidents, "systems": systems, "summary": summary}


def write_json(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                          encoding="utf-8")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--truths", type=Path, required=True, help="evaluator-only JSON/JSONL")
    parser.add_argument("--predictions", type=Path, required=True)
    parser.add_argument("--methods", nargs="+", required=True, help="complete planned method inventory")
    parser.add_argument("--runs", nargs="+", required=True, help="complete planned run ID inventory")
    parser.add_argument("--time-tolerance-minutes", type=int, default=1)
    parser.add_argument("--merge-reason-families", action="store_true")
    parser.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        output = evaluate_rows(load_rows(args.truths), load_rows(args.predictions),
                               methods=args.methods, runs=args.runs,
                               time_tolerance_minutes=args.time_tolerance_minutes,
                               merge_reason_families=args.merge_reason_families)
        output["summary"]["input_sha256"] = {
            "truths": file_digest(args.truths), "predictions": file_digest(args.predictions)}
        args.out_dir.mkdir(parents=True, exist_ok=True)
        for name in ("scores", "incidents", "systems"):
            (args.out_dir / f"{name}.jsonl").write_text(
                "".join(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n" for row in output[name]),
                encoding="utf-8")
        write_json(args.out_dir / "summary.json", output["summary"])
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(json.dumps(output["summary"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
