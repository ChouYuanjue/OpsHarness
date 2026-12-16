#!/usr/bin/env python3
# Copyright (c) 2026 ByteDance Ltd. and/or its affiliates
# SPDX-License-Identifier: MIT

"""Select verification bed B from resolved history for the Outer Gate."""
from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path


FIELDS = ("dataset", "system", "incident_id", "query_id", "fault_family",
          "fault_template", "start", "end", "resolved_at", "status", "task")
PUBLIC_FIELDS = ("dataset", "system", "incident_id", "query_id", "start", "end",
                 "resolved_at", "task")


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def instant(value):
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"timestamp requires explicit UTC offset: {value!r}")
    return parsed.astimezone(timezone.utc)


def normalized_time(value):
    return instant(value).isoformat().replace("+00:00", "Z")


def incident_key(row):
    return row["dataset"], row["system"], row["incident_id"]


def query_key(row):
    return row["dataset"], row["system"], row["incident_id"], row["query_id"]


def load_catalog(path):
    """Accept JSON records or {records: [...]}; project out extra private columns."""
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    rows = payload.get("records") if isinstance(payload, dict) else payload
    if not isinstance(rows, list):
        raise ValueError(f"{path}: expected a JSON list or an object with records[]")
    result = []
    for index, raw in enumerate(rows):
        if not isinstance(raw, dict):
            raise ValueError(f"{path}: row {index} must be an object")
        row = {k: raw.get(k) for k in FIELDS}
        for k in FIELDS:
            if k == "resolved_at" and row.get("status") != "resolved" and row[k] is None:
                continue
            if not isinstance(row[k], str) or not row[k].strip():
                raise ValueError(f"{path}: row {index}: {k} must be a nonempty string")
        row["fault_family"] = row["fault_family"].strip().upper()
        for k in ("start", "end", "resolved_at"):
            if row[k] is not None:
                row[k] = normalized_time(row[k])
        if instant(row["start"]) >= instant(row["end"]):
            raise ValueError(f"{path}: row {index}: start must precede end")
        if row["status"] == "resolved" and instant(row["resolved_at"]) < instant(row["end"]):
            raise ValueError(f"{path}: row {index}: resolution precedes incident end")
        result.append(row)
    # Multiple questions per incident are legitimate; inconsistent incident metadata is not.
    seen = {}
    incident_fields = tuple(k for k in FIELDS if k not in ("query_id", "task"))
    for row in result:
        key = incident_key(row)
        metadata = tuple(row[k] for k in incident_fields)
        if key in seen and seen[key] != metadata:
            raise ValueError(f"inconsistent metadata for incident {key}")
        seen[key] = metadata
    return result


def load_ids(path):
    value = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(value, dict):
        value = value.get("incident_ids")
    if not isinstance(value, list) or any(not isinstance(x, str) or not x for x in value):
        raise ValueError("source IDs must be a JSON string list or {incident_ids: [...]}")
    return set(value)


def select(rows, *, dataset, system, evolution_id, cutoff, seed, size=10,
           source_ids=(), excluded_families=(), time_bins=3, test_rows=None):
    if test_rows is None:
        raise ValueError("supply the frozen evaluation test catalog explicitly (test_rows)")
    if size < 3 or time_bins < 1:
        raise ValueError("size must be >= 3 (the verifier gate floor); time-bins must be >= 1")
    if not evolution_id.strip():
        raise ValueError("evolution-id must not be empty")
    cutoff = normalized_time(cutoff)
    sources = set(source_ids)
    excluded = {s.strip().upper() for s in excluded_families}
    scoped = [r for r in rows if (r["dataset"], r["system"]) == (dataset, system)]
    if not scoped:
        raise ValueError("catalog has no records for the requested dataset/system")
    missing = sources - {r["incident_id"] for r in scoped}
    if missing:
        raise ValueError(f"source IDs absent from the scoped catalog: {sorted(missing)}")
    tests = [r for r in test_rows if (r["dataset"], r["system"]) == (dataset, system)]
    if not tests:
        raise ValueError("test catalog has no records for the requested dataset/system")
    test_incidents = {r["incident_id"] for r in tests}
    test_queries = {query_key(r) for r in tests}
    if len(test_queries) != len(tests):
        raise ValueError("duplicate query IDs in evaluation test catalog")
    if sources & test_incidents:
        raise ValueError(f"source incidents overlap evaluation test T: {sorted(sources & test_incidents)}")
    for row in scoped:
        if row["incident_id"] in sources:
            if query_key(row) in test_queries:
                raise ValueError("source query overlaps evaluation test T")
            if row["status"] != "resolved" or instant(row["resolved_at"]) > instant(cutoff):
                raise ValueError(f"source incident {row['incident_id']} was not resolved at cutoff")
            if row["fault_family"] in excluded:
                raise ValueError(f"source incident {row['incident_id']} belongs to an excluded held-out family")
    qkeys = [query_key(r) for r in scoped]
    if len(qkeys) != len(set(qkeys)):
        raise ValueError("duplicate query IDs in catalog; audit/deduplicate before selection")
    pool = [r for r in scoped if r["status"] == "resolved"
            and instant(r["resolved_at"]) <= instant(cutoff)
            and r["incident_id"] not in sources and r["fault_family"] not in excluded
            and r["incident_id"] not in test_incidents and query_key(r) not in test_queries]
    by_incident = defaultdict(list)
    for row in pool:
        by_incident[incident_key(row)].append(row)
    if len(by_incident) < size:
        raise ValueError(f"only {len(by_incident)} eligible unique incidents for size {size}; no resampling with replacement")
    params = {"dataset": dataset, "system": system, "evolution_id": evolution_id,
              "cutoff": cutoff, "seed": seed, "size": size, "time_bins": time_bins,
              "source_incident_ids": sorted(sources), "excluded_families": sorted(excluded),
              "evaluation_test_incident_ids": sorted(test_incidents),
              "evaluation_test_query_keys": [list(key) for key in sorted(test_queries)]}
    # Hash ordering avoids PRNG implementation/version dependence and input-order dependence.
    def order(value):
        return digest([seed, evolution_id, value])
    representatives = [min(group, key=lambda r: order(["query", query_key(r)]))
                       for group in by_incident.values()]
    stamps = [instant(r["resolved_at"]).timestamp() for r in representatives]
    earliest, latest = min(stamps), max(stamps)
    strata = defaultdict(lambda: defaultdict(list))
    for row in representatives:
        stamp = instant(row["resolved_at"]).timestamp()
        bucket = 0 if earliest == latest else min(time_bins - 1, int((stamp - earliest) * time_bins / (latest - earliest)))
        strata[row["fault_family"]][bucket].append(row)
    families = sorted(strata, key=lambda f: order(["family", f]))
    # Balance families first; within each family round-robin resolution-time buckets.
    # Every occupied bucket/family is represented when its allocation is large enough.
    queues = {}
    for family in families:
        bins = sorted(strata[family], key=lambda b: order(["bucket", family, b]))
        for bucket in bins:
            strata[family][bucket].sort(key=lambda r: order(["incident", incident_key(r)]))
        queue = []
        while any(strata[family][b] for b in bins):
            for bucket in bins:
                if strata[family][bucket]:
                    queue.append(strata[family][bucket].pop(0))
        queues[family] = queue
    selected = []
    while len(selected) < size:
        for family in families:
            if queues[family] and len(selected) < size:
                selected.append(queues[family].pop(0))
    input_hash = digest(sorted(scoped, key=canonical))
    request_hash = digest({"parameters": params, "catalog_sha256": input_hash})
    return {"schema_version": 2, "kind": "opsharness.verification_bed-selection",
            "provenance": "generated_selection_not_a_historical_experiment_record",
            "algorithm": "sha256-family-then-resolution-time-round-robin-v2",
            "parameters": params, "catalog_sha256": input_hash,
            "request_sha256": request_hash, "eligible_incident_count": len(by_incident),
            "selected_incident_count": len(selected),
            "members": [{k: r[k] for k in PUBLIC_FIELDS} for r in selected],
            "truth_policy": "No labels, family/template annotations, predictions, or baselines in members; task text must be reviewed for answer leakage."}


def save_manifest(manifest, output):
    """Idempotent reuse; refusing any different request protects retry membership."""
    path = Path(output)
    if path.exists():
        existing = json.loads(path.read_text(encoding="utf-8"))
        if existing != manifest:
            raise ValueError(f"existing manifest differs: {path}; retries must reuse the original snapshot/parameters, next evolution needs a new ID/path")
        return "reused"
    path.parent.mkdir(parents=True, exist_ok=True)
    # Exclusive creation also prevents a concurrent retry from clobbering membership.
    with path.open("x", encoding="utf-8") as stream:
        stream.write(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    return "created"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", required=True)
    parser.add_argument("--dataset", required=True)
    parser.add_argument("--system", required=True)
    parser.add_argument("--evolution-id", required=True)
    parser.add_argument("--cutoff", required=True, help="inclusive resolution cutoff, ISO-8601 with offset")
    parser.add_argument("--seed", required=True, type=int)
    parser.add_argument("--size", type=int, default=10)
    parser.add_argument("--time-bins", type=int, default=3)
    parser.add_argument("--source-ids", required=True, help="JSON list of incident IDs for this evolution (explicit [] allowed)")
    parser.add_argument("--test-catalog", required=True, help="frozen T query catalog; excludes every query of its incidents")
    parser.add_argument("--exclude-family", action="append", default=[])
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    try:
        try:
            from .select_testbed import load_query_catalog
        except ImportError:
            from select_testbed import load_query_catalog
        result = select(load_catalog(args.catalog), dataset=args.dataset, system=args.system,
                        evolution_id=args.evolution_id, cutoff=args.cutoff, seed=args.seed,
                        size=args.size, source_ids=load_ids(args.source_ids),
                        excluded_families=args.exclude_family, time_bins=args.time_bins,
                        test_rows=load_query_catalog(args.test_catalog))
        status = save_manifest(result, args.output)
        print(json.dumps({"status": status, "manifest": args.output,
                          "selected_incidents": result["selected_incident_count"]}))
    except (OSError, ValueError, TypeError) as exc:
        parser.exit(2, f"error: {exc}\n")


if __name__ == "__main__":
    main()
