# Copyright (c) 2026 ByteDance Ltd. and/or its affiliates
# SPDX-License-Identifier: MIT

"""Validated, immutable-by-convention shared resolved-incident history.

This module runs in the controller, before diagnosis. A history file is NOT a
test-label file: each query record contains a confirmed complete incident truth
and evaluated trajectories. ``select_history`` excludes the entire current
incident, locked test incidents, future feedback, and other datasets/systems.
The returned records are independent copies so learners cannot change the pool.

Export native observability trajectories and their ``label.json`` sidecars::

    python -m baselines.history export --manifest native.json --output history.jsonl

Manifest rows carry identity, task, resolved_at and trajectories containing
trajectory_path/label_path (relative to the manifest). Full native truth is used
preferentially. Query-scoped truth is never silently called complete: when no
full_ground_truth exists, supply an explicit complete ``ground_truth`` in the
manifest, or explicitly attest ``ground_truth_is_complete: true``.
"""

from __future__ import annotations

import argparse
import copy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

from evaluation.evaluate_predictions import query_key, validate_roots


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _unique_object(pairs):
    result = {}
    for name, value in pairs:
        _require(name not in result, f"duplicate JSON object key: {name}")
        result[name] = value
    return result


def _reject_constant(value):
    raise ValueError(f"non-finite JSON number: {value}")


def _loads(text):
    return json.loads(text, object_pairs_hook=_unique_object, parse_constant=_reject_constant)


def _rows(path):
    path = Path(path)
    content = path.read_text(encoding="utf-8")
    if path.suffix.lower() in {".jsonl", ".ndjson"}:
        rows = [_loads(line) for line in content.splitlines() if line.strip()]
    else:
        rows = _loads(content)
    _require(isinstance(rows, list), f"{path}: expected a JSON array or JSONL records")
    _require(all(isinstance(row, dict) for row in rows), f"{path}: each row must be an object")
    return rows


def key(record):
    """Canonical query identity, shared with the existing evaluator."""
    return query_key(record)


def incident_key(record):
    return key(record)[:3]


def parse_time(value):
    """Parse an explicit timezone-aware ISO timestamp and normalize to UTC."""
    if isinstance(value, datetime):
        result = value
    else:
        _require(isinstance(value, str) and value.strip() == value and bool(value),
                 "resolved_at/cutoff must be an ISO timestamp with a timezone")
        try:
            result = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError(f"invalid ISO timestamp: {value!r}") from exc
    _require(result.tzinfo is not None and result.utcoffset() is not None,
             "resolved_at/cutoff must include an explicit timezone")
    return result.astimezone(timezone.utc)


def _nonempty(value, name):
    _require(isinstance(value, str) and bool(value.strip()), f"{name} must be a nonempty string")


def _families(record):
    value = record.get("fault_family")
    if value is None:
        return set()
    values = [value] if isinstance(value, str) else value
    _require(isinstance(values, list) and bool(values), "fault_family must be a string or nonempty list")
    for family in values:
        _nonempty(family, "fault_family")
        _require(family == family.strip(), "fault_family must not contain surrounding whitespace")
    return set(values)


def _truth_signature(roots):
    # Incident truth is unordered; absent and null/empty unscored fields agree.
    canonical = []
    for root in roots:
        clean = {k: (sorted(v) if isinstance(v, list) else v)
                 for k, v in root.items() if v is not None and v != ""}
        canonical.append(json.dumps(clean, sort_keys=True, ensure_ascii=False, allow_nan=False))
    return tuple(sorted(canonical))


def validate_history(records):
    """Validate the complete archive, including duplicate IDs and shared truths."""
    _require(isinstance(records, list), "history must be a list")
    query_ids, trajectory_ids, truths, incident_families = set(), set(), {}, {}
    for record in records:
        _require(isinstance(record, dict), "history record must be an object")
        record_key = key(record)
        _require(record_key not in query_ids, f"duplicate history query: {record_key}")
        query_ids.add(record_key)
        _nonempty(record.get("task"), "task")
        parse_time(record.get("resolved_at"))
        families = _families(record)
        roots = record.get("ground_truth")
        validate_roots(roots, truth=True)
        signature = _truth_signature(roots)
        incident = record_key[:3]
        _require(incident not in incident_families or incident_families[incident] == families,
                 f"discrepant fault_family metadata for incident: {incident}")
        incident_families[incident] = families
        _require(incident not in truths or truths[incident] == signature,
                 f"discrepant complete ground truths for incident: {incident}")
        truths[incident] = signature
        trajectories = record.get("trajectories")
        _require(isinstance(trajectories, list) and bool(trajectories),
                 f"{record_key}: at least one evaluated trajectory is required")
        for trajectory in trajectories:
            _require(isinstance(trajectory, dict), "trajectory must be an object")
            trajectory_id = trajectory.get("trajectory_id")
            _nonempty(trajectory_id, "trajectory_id")
            _require(trajectory_id == trajectory_id.strip(), "trajectory_id has surrounding whitespace")
            _require(trajectory_id not in trajectory_ids, f"duplicate trajectory_id: {trajectory_id}")
            trajectory_ids.add(trajectory_id)
            _require(type(trajectory.get("success")) is bool, "trajectory success must be a boolean")
            _nonempty(trajectory.get("text"), "trajectory text")
    # Also rejects non-JSON in-memory values/nonfinite floats in extra metadata.
    json.dumps(records, allow_nan=False)
    return records


def _ordered(records):
    return sorted(records, key=lambda row: (parse_time(row["resolved_at"]), key(row)))


def load_history(path):
    """Read strict JSONL/JSON history; an empty archive is a valid cold start."""
    return _ordered(validate_history(_rows(path)))


def select_history(records, task, cutoff, locked_incidents=None, excluded_families=()):
    """Return only resolved, eligible history strictly before ``cutoff``.

    ``task`` has the evaluator's four identity fields. ``locked_incidents`` is an
    iterable of (dataset, system, incident_id) tuples, normally the entire fixed
    test cohort. Family exclusion fails closed when an otherwise eligible record
    lacks a family. This is a data selector, not OS-level filesystem isolation.
    """
    validate_history(records)
    current = incident_key(task)
    cutoff_time = parse_time(cutoff)
    locked = set()
    for identity in locked_incidents or ():
        _require(isinstance(identity, (tuple, list)) and len(identity) == 3
                 and all(isinstance(part, str) and part for part in identity),
                 "locked_incidents must contain (dataset, system, incident_id) tuples")
        locked.add(tuple(identity))
    locked.add(current)
    _require(not isinstance(excluded_families, str), "excluded_families must be an iterable of names")
    excluded = set(excluded_families)
    for family in excluded:
        _nonempty(family, "excluded family")
    eligible = []
    for record in records:
        incident = incident_key(record)
        if incident[:2] != current[:2] or incident in locked:
            continue
        if parse_time(record["resolved_at"]) >= cutoff_time:
            continue
        families = _families(record)
        _require(not excluded or bool(families),
                 f"cannot enforce family exclusion without fault_family: {key(record)}")
        if families & excluded:
            continue
        eligible.append(copy.deepcopy(record))
    return _ordered(eligible)


def digest(records):
    """SHA256 of the canonical, chronologically sorted full history snapshot."""
    validate_history(records)
    encoded = json.dumps(_ordered(records), sort_keys=True, ensure_ascii=False,
                         separators=(",", ":"), allow_nan=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _file_digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _check_native_identity(native, row, description):
    """Check identity fields when emitted by the native trajectory/label schema."""
    for field in ("system", "incident_id", "query_id"):
        if native.get(field) is not None:
            _require(native[field] == row[field], f"{description}: mismatched {field}")
    native_task = native.get("task")
    if isinstance(native_task, dict):
        native_task = native_task.get("command_args")
    if native_task is None:
        native_task = native.get("command_args")
    if native_task is not None:
        _require(isinstance(native_task, str) and native_task.strip() == row["task"].strip(),
                 f"{description}: mismatched task")
    if native.get("family") is not None:
        _require(native["family"] == row["dataset"], f"{description}: mismatched dataset family")
    native_dataset = native.get("dataset")
    if native_dataset is not None:
        from evolve.score import family_for
        family, subset = family_for(native_dataset)
        _require(family == row["dataset"], f"{description}: mismatched dataset")
        expected_subset = str(row.get("subset") or row["system"]).casefold()
        if subset:
            _require(expected_subset == subset.casefold()
                     or expected_subset.startswith(subset.casefold() + "-"),
                     f"{description}: mismatched dataset subset/system")
        if row.get("profile"):
            _require(native_dataset == row["profile"], f"{description}: mismatched profile")


def _truth_from_label(label, row):
    full = label.get("full_ground_truth")
    if full:
        roots = full.get("root_causes") if isinstance(full, dict) else full
        validate_roots(roots, truth=True)
        if row.get("ground_truth") is not None:
            validate_roots(row["ground_truth"], truth=True)
            _require(_truth_signature(roots) == _truth_signature(row["ground_truth"]),
                     "manifest truth disagrees with native full_ground_truth")
        source = "full_ground_truth"
    elif row.get("ground_truth") is not None:
        roots, source = row["ground_truth"], "manifest.ground_truth"
    else:
        _require(row.get("ground_truth_is_complete") is True,
                 "native label has no full_ground_truth; supply complete manifest ground_truth "
                 "or explicitly attest ground_truth_is_complete=true")
        block = label.get("ground_truth")
        roots = block.get("root_causes") if isinstance(block, dict) else block
        source = "ground_truth_attested_complete"
    validate_roots(roots, truth=True)
    return roots, source


def export_native(manifest_path):
    """Convert native evaluated trajectories without truncating events or text."""
    manifest_path = Path(manifest_path)
    rows = _rows(manifest_path)
    output = []
    for row in rows:
        key(row)
        _nonempty(row.get("task"), "manifest task")
        parse_time(row.get("resolved_at"))
        references = row.get("trajectories")
        _require(isinstance(references, list) and bool(references), "manifest needs trajectories")
        result = copy.deepcopy({name: value for name, value in row.items()
                                if name not in {"trajectories", "ground_truth_is_complete"}})
        result["trajectories"] = []
        truth_signature = None
        for reference in references:
            _require(isinstance(reference, dict), "trajectory reference must be an object")
            for field in ("trajectory_path", "label_path"):
                _nonempty(reference.get(field), field)
            traj_path = (manifest_path.parent / reference["trajectory_path"]).resolve()
            label_path = (manifest_path.parent / reference["label_path"]).resolve()
            trajectory = _loads(traj_path.read_text(encoding="utf-8"))
            label = _loads(label_path.read_text(encoding="utf-8"))
            _require(isinstance(trajectory, dict) and isinstance(label, dict),
                     "native trajectory and label must be JSON objects")
            _check_native_identity(trajectory, row, "trajectory")
            _check_native_identity(label, row, "label")
            trajectory_id = trajectory.get("trajectory_id") or reference.get("trajectory_id")
            _nonempty(trajectory_id, "native trajectory_id (or explicit reference trajectory_id)")
            if label.get("trajectory_id") is not None:
                _require(label["trajectory_id"] == trajectory_id, "trajectory/label ID mismatch")
            verdict = label.get("verdict")
            _require(isinstance(verdict, dict) and type(verdict.get("final_correct")) is bool,
                     "native label must have boolean verdict.final_correct; no inferred positives")
            roots, truth_source = _truth_from_label(label, row)
            signature = _truth_signature(roots)
            _require(truth_signature is None or truth_signature == signature,
                     "native trajectories disagree on complete incident truth")
            truth_signature = signature
            result["ground_truth"] = copy.deepcopy(roots)
            result["trajectories"].append({
                "trajectory_id": trajectory_id,
                "success": verdict["final_correct"],
                "text": json.dumps(trajectory, ensure_ascii=False, sort_keys=True, indent=2,
                                   allow_nan=False),
                "provenance": {
                    "trajectory_path": reference["trajectory_path"],
                    "label_path": reference["label_path"],
                    "trajectory_sha256": _file_digest(traj_path),
                    "label_sha256": _file_digest(label_path),
                    "truth_source": truth_source,
                    "native_label": label,
                },
            })
        output.append(result)
    return _ordered(validate_history(output))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    export = commands.add_parser("export", help="export native evaluated history")
    export.add_argument("--manifest", required=True)
    export.add_argument("--output", required=True)
    args = parser.parse_args(argv)
    records = export_native(args.manifest)
    destination = Path(args.output)
    _require(destination.resolve() != Path(args.manifest).resolve(), "output must not overwrite manifest")
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.suffix.lower() in {".jsonl", ".ndjson"}:
        text = "".join(json.dumps(record, ensure_ascii=False, allow_nan=False) + "\n" for record in records)
    else:
        text = json.dumps(records, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    destination.write_text(text, encoding="utf-8")
    print(json.dumps({"output": str(destination), "queries": len(records),
                      "history_sha256": digest(records)}))


if __name__ == "__main__":
    main()
