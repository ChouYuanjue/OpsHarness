#!/usr/bin/env python3
# Copyright (c) 2026 ByteDance Ltd. and/or its affiliates
# SPDX-License-Identifier: MIT

"""Select testbed T with the per-system chronological 80/20 query split."""
from __future__ import annotations

import argparse
from collections import defaultdict
import json
from pathlib import Path

try:
    from .select_verification_bed import canonical, digest, incident_key, instant, normalized_time, query_key
except ImportError:
    from select_verification_bed import canonical, digest, incident_key, instant, normalized_time, query_key


QUERY_FIELDS = ("dataset", "system", "incident_id", "query_id", "start", "end", "task")


def load_query_catalog(path):
    """Read label-free query metadata; ignore family, resolution and truth columns."""
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    rows = payload.get("records") if isinstance(payload, dict) else payload
    if not isinstance(rows, list):
        raise ValueError(f"{path}: expected a JSON list or an object with records[]")
    result = []
    seen = set()
    for index, raw in enumerate(rows):
        if not isinstance(raw, dict):
            raise ValueError(f"{path}: row {index} must be an object")
        row = {key: raw.get(key) for key in QUERY_FIELDS}
        for key, value in row.items():
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{path}: row {index}: {key} must be a nonempty string")
        for key in ("start", "end"):
            row[key] = normalized_time(row[key])
        if instant(row["start"]) >= instant(row["end"]):
            raise ValueError(f"{path}: row {index}: start must precede end")
        if query_key(row) in seen:
            raise ValueError(f"duplicate query ID: {query_key(row)}")
        seen.add(query_key(row))
        result.append(row)
    return result


def split_queries(rows):
    """Use occurrence time (start), never resolution time, family or observed scores.

    floor(4*n/5) queries enter history, with all remaining queries in T. Reject
    ambiguous boundaries rather than silently changing the split or its denominator.
    """
    if not rows:
        raise ValueError("query catalog is empty")
    scoped = defaultdict(list)
    seen = set()
    for raw in rows:
        row = {key: raw[key] for key in QUERY_FIELDS}
        row["start"], row["end"] = normalized_time(row["start"]), normalized_time(row["end"])
        if query_key(row) in seen:
            raise ValueError(f"duplicate query ID: {query_key(row)}")
        seen.add(query_key(row))
        scoped[(row["dataset"], row["system"])].append(row)
    history, test, counts = [], [], []
    for scope, group in sorted(scoped.items()):
        ordered = sorted(group, key=lambda r: (instant(r["start"]), r["incident_id"], r["query_id"]))
        boundary = len(ordered) * 4 // 5
        if not 0 < boundary < len(ordered):
            raise ValueError(f"{scope}: need nonempty history and test partitions")
        earlier, later = ordered[:boundary], ordered[boundary:]
        shared = {incident_key(r) for r in earlier} & {incident_key(r) for r in later}
        if shared:
            raise ValueError(f"{scope}: 80/20 boundary splits incident(s) {sorted(shared)}; supply the recorded partition, do not silently move queries")
        if instant(earlier[-1]["start"]) == instant(later[0]["start"]):
            raise ValueError(f"{scope}: occurrence-time tie crosses the 80/20 boundary; supply the recorded temporal partition")
        history.extend(earlier)
        test.extend(later)
        counts.append({"dataset": scope[0], "system": scope[1], "total_queries": len(group),
                       "history_queries": len(earlier), "test_queries": len(later),
                       "history_incidents": len({incident_key(r) for r in earlier}),
                       "test_incidents": len({incident_key(r) for r in later}),
                       "last_history_occurrence": earlier[-1]["start"],
                       "first_test_occurrence": later[0]["start"]})
    return {"schema_version": 1, "kind": "opsharness.testbed-selection",
            "provenance": "generated_selection_not_a_historical_experiment_record",
            "algorithm": "per-system-occurrence-time-query-80-20-v1",
            "parameters": {"group_by": ["dataset", "system"], "occurrence_field": "start",
                           "history_count": "floor(4 * system_query_count / 5)",
                           "test_count": "all remaining queries", "boundary_policy": "reject time ties and shared incidents"},
            "catalog_sha256": digest(sorted([r for group in scoped.values() for r in group], key=canonical)),
            "counts": counts, "history": history, "test": test,
            "test_query_count": len(test), "test_incident_count": len({incident_key(r) for r in test})}


def write_split(result, output_dir):
    """Idempotent output; keep a frozen split from being silently overwritten."""
    directory = Path(output_dir)
    outputs = {"testbed.json": result}
    for name in ("history", "test"):
        outputs[f"{name}.json"] = {"provenance": result["provenance"], "role": name,
                                  "split_catalog_sha256": result["catalog_sha256"], "records": result[name]}
    for name, payload in outputs.items():
        path = directory / name
        if path.exists() and json.loads(path.read_text(encoding="utf-8")) != payload:
            raise ValueError(f"existing split differs: {path}; use a new output directory")
    directory.mkdir(parents=True, exist_ok=True)
    for name, payload in outputs.items():
        path = directory / name
        if not path.exists():
            with path.open("x", encoding="utf-8") as stream:
                stream.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", required=True, help="one row per query; start is its occurrence time")
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args()
    try:
        result = split_queries(load_query_catalog(args.catalog))
        write_split(result, args.output_dir)
        print(json.dumps({"output_dir": args.output_dir, "test_queries": result["test_query_count"],
                          "test_incidents": result["test_incident_count"]}))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(2, f"error: {exc}\n")


if __name__ == "__main__":
    main()
