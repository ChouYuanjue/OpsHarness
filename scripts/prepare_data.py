#!/usr/bin/env python3
# Copyright (c) 2026 ByteDance Ltd. and/or its affiliates
# SPDX-License-Identifier: MIT

"""Validate local telemetry and emit an OpsHarness dataset configuration (stdlib).

This preparation tool validates downloaded telemetry without reading labels.
Conversions and source bindings are recorded in the generated manifest.
"""

from __future__ import annotations

import argparse
import copy
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import random
import re
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / "configs/benchmarks/datasets.json"
MODALITIES = ("metrics", "logs", "traces")
OWNED_FILES = ("dataset_profile.yaml", "_config.json", "data_manifest.json",
               "knowledge/L1/prepared_layout.md")
MAX_METRICS_BYTES = 128 * 1024 * 1024


def read_json(path: Path):
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def json_text(value):
    return json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n"


def variants(config, modality):
    source = config.get("source_schemas", {}).get(modality, {})
    return {modality: source} if "file_pattern" in source else source


def allowed_sources(config, entry):
    """Reuse schema bindings, excluding indexes and locally derived evidence."""
    result = {}
    for modality in MODALITIES:
        result[modality] = {}
        for name, schema in variants(config, modality).items():
            if name in entry.get("excluded_variants", []):
                continue
            schema = copy.deepcopy(schema)
            schema.pop("missing_cases", None)  # Dataset-copy-specific, not a rule.
            if schema.get("file_pattern"):
                result[modality][name] = schema
    return result


def plain_file(path: Path, root: Path):
    """Never follow telemetry symlinks into labels or other source directories."""
    relative = path.relative_to(root)
    cursor = root
    for part in relative.parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise ValueError(f"Telemetry symlink is unsupported: {relative}")
    if not path.is_file():
        raise ValueError(f"Expected regular telemetry file: {relative}")


def csv_header(path: Path):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        header = next(csv.reader(handle), None)
    if not header or len(header) != len(set(header)):
        raise ValueError(f"Missing or duplicate CSV column names in {path.name}")
    return header


def validate_csv(path: Path, schema):
    header = csv_header(path)
    # These alternate fields do not have to coexist with the canonical field.
    ignored = {"alternate_timestamp_col", "high_resolution_timestamp_col"}
    required = {value for key, value in schema.items()
                if key.endswith("_col") and key not in ignored and isinstance(value, str)}
    required.update(schema.get("metric_columns", []))
    missing = sorted(required - set(header))
    if missing:
        raise ValueError(f"Schema mismatch in {path.name}; missing columns: {', '.join(missing)}")
    return {"columns": header, "validation": "CSV header only"}


def number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def validate_metrics(path: Path):
    if path.stat().st_size > MAX_METRICS_BYTES:
        raise ValueError(f"{path.name} exceeds the 128 MiB per-file JSON validation limit")
    raw = read_json(path)
    if not isinstance(raw, dict) or not raw:
        raise ValueError("metrics.json must be a nonempty object of metric series")
    low, high, points = None, None, 0
    for key, series in raw.items():
        if not isinstance(key, str) or "_" not in key or not isinstance(series, list):
            raise ValueError("Expected metric keys component_metric and arrays of [timestamp, value]")
        for point in series:
            if (not isinstance(point, list) or len(point) != 2 or not number(point[0])
                    or (point[1] is not None and not number(point[1]))):
                raise ValueError("Expected finite numeric timestamps/values; missing values must be null")
            low = point[0] if low is None else min(low, point[0])
            high = point[0] if high is None else max(high, point[0])
            points += 1
    if not points:
        raise ValueError("metrics.json contains no telemetry samples")
    return {"metric_series": len(raw), "points": points,
            "time_range_seconds": [low, high], "validation": "all JSON series and samples"}


def legacy_metrics(path: Path):
    """Lossless wide-to-series conversion; no filling, resampling, or filtering."""
    if path.stat().st_size > MAX_METRICS_BYTES:
        raise ValueError("simple_metrics.csv exceeds the 128 MiB conversion limit")
    header = csv_header(path)
    if "time" not in header:
        raise ValueError("Legacy simple_metrics.csv must contain the canonical time column")
    keys = [key for key in header if key != "time"]
    if not keys or any("_" not in key or not all(key.rsplit("_", 1)) for key in keys):
        raise ValueError("Legacy metric columns must be component_metric; no schema guessing is supported")
    data = {key: [] for key in keys}
    with path.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            if None in row or any(value is None for value in row.values()):
                raise ValueError("Malformed simple_metrics.csv row width")
            timestamp = float(row["time"])
            if not math.isfinite(timestamp):
                raise ValueError("Nonfinite metric timestamp")
            timestamp = int(timestamp) if timestamp.is_integer() else timestamp
            for key in keys:
                text = row[key].strip()
                value = None if text.lower() in ("", "nan", "null", "na") else float(text)
                if value is not None and not math.isfinite(value):
                    raise ValueError("Infinite metric value; apply and document an explicit upstream cleaning policy")
                data[key].append([timestamp, value])
    if not data[keys[0]]:
        raise ValueError("simple_metrics.csv contains no samples")
    return data


def digest(path: Path):
    value = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def inventory(root: Path, sources, checksum=False):
    files, observed, warnings = [], {}, []
    for modality, definitions in sources.items():
        observed[modality] = {}
        for name, schema in definitions.items():
            matched = sorted(root.glob(schema["file_pattern"]))
            if not matched:
                warnings.append(f"No files for {modality}/{name}")
                continue
            observed[modality][name] = schema
            for path in matched:
                plain_file(path, root)
                if (schema["file_pattern"].startswith("RCAEval-Incident-")
                        and not re.fullmatch(r"RCAEval-Incident-\d+", path.parent.name)):
                    raise ValueError("Normalized RCAEval partitions must have numeric, label-free incident names")
                detail = validate_metrics(path) if path.suffix == ".json" else validate_csv(path, schema)
                item = {"path": path.relative_to(root).as_posix(), "modality": modality,
                        "variant": name, "bytes": path.stat().st_size, **detail}
                if checksum:
                    item["sha256"] = digest(path)
                files.append(item)
    if not observed["metrics"]:
        raise ValueError("No supported metric files found; check --data-root and --layout against datasets.md")
    if any(item["path"].startswith("RCAEval-Incident-") for item in files):
        incidents = {path.parent for path in root.glob("RCAEval-Incident-*/*.csv")}
        for incident in incidents:
            if not (incident / "metrics.json").is_file():
                raise ValueError("An incident partition contains CSV telemetry but no metrics.json")
    return files, observed, warnings


def inside(child: Path, parent: Path):
    return child == parent or parent in child.parents


def stage_legacy(args, entry, sources):
    if entry["family"] != "rcaeval":
        raise ValueError("--layout re2-legacy is only supported for RCAEval")
    if not args.stage_root or not args.private_map:
        raise ValueError("re2-legacy requires --stage-root and --private-map")
    stage = args.stage_root.expanduser().resolve()
    private = args.private_map.expanduser().resolve()
    if stage.exists():
        raise ValueError("Stage root already exists; choose a fresh directory (even with --force)")
    if inside(stage, args.data_root) or inside(args.data_root, stage):
        raise ValueError("Stage and source roots must be separate")
    if inside(stage, args.output) or inside(args.output, stage):
        raise ValueError("Stage and output configuration must be separate directories")
    for public in (stage, args.output):
        if inside(private, public):
            raise ValueError("Private case map must be outside staged telemetry and output configuration")
    if private.exists():
        raise ValueError("Private map already exists; choose a new path")
    # Only the official two-level service_fault/repetition layout. Exclude
    # multi-source-data demos, nested ZIPs, label files, and precomputed series.
    candidates = sorted(path for path in args.data_root.glob("*/*/simple_metrics.csv")
                        if path.parent.name.isdecimal())
    if not candidates:
        raise ValueError("Expected RE2-XX/<service_fault>/<numeric run>/simple_metrics.csv")
    random.Random(args.seed).shuffle(candidates)
    plan, mapping = [], []
    for index, metric in enumerate(candidates, 1):
        incident = f"RCAEval-Incident-{index:03d}"
        plain_file(metric, args.data_root)
        legacy_metrics(metric)  # Validate before creating output directories.
        mapping.append({"incident": incident,
                        "source_directory": metric.parent.relative_to(args.data_root).as_posix()})
        plan.append((metric, Path(incident) / "metrics.json", "convert"))
        for modality, filename in (("logs", "logs.csv"), ("traces", "traces.csv")):
            source = metric.parent / filename
            if not source.exists():
                continue
            schemas = list(sources[modality].values())
            if not schemas:
                raise ValueError(f"Unexpected {filename} for this dataset; run setup to inspect its schema")
            plain_file(source, args.data_root)
            validate_csv(source, schemas[0])
            plan.append((source, Path(incident) / filename, args.stage_mode))
    if args.dry_run:
        return {"dry_run": True, "dataset": args.dataset, "incidents": len(mapping),
                "staged_files": len(plan), "telemetry_bytes_before_conversion": sum(p.stat().st_size for p, _, _ in plan),
                "message": "Validated legacy metrics and CSV headers; no files written"}
    stage.parent.mkdir(parents=True, exist_ok=True)
    temporary = Path(tempfile.mkdtemp(prefix=".prepare-data-", dir=stage.parent))
    try:
        for source, relative, mode in plan:
            target = temporary / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            if mode == "convert":
                with target.open("w", encoding="utf-8") as handle:
                    json.dump(legacy_metrics(source), handle, separators=(",", ":"), allow_nan=False)
                    handle.write("\n")
            elif mode == "hardlink":
                os.link(source, target)
            else:
                shutil.copy2(source, target)
        # Validate the finished layout before exposing it as the stage root.
        inventory(temporary, sources)
        private.parent.mkdir(parents=True, exist_ok=True)
        with private.open("x", encoding="utf-8") as handle:
            json.dump({"access_policy": "evaluator_only", "layout": "re2-legacy",
                       "dataset": args.dataset, "seed": args.seed, "cases": mapping}, handle, indent=2)
            handle.write("\n")
        os.chmod(private, 0o600)
        temporary.rename(stage)
    finally:
        if temporary.exists():
            shutil.rmtree(temporary)
    return stage


def profile(args, entry, observed, files):
    sources = {}
    for modality, schemas in observed.items():
        sources[modality] = {
            "available": bool(schemas),
            "layout_variants": schemas,
            "description": "Validated local files; consult data_manifest.json for exact relative paths and coverage.",
        }
        if len(schemas) == 1:
            sources[modality].update(next(iter(schemas.values())))
    return {
        "dataset": {"name": args.name, "path": str(args.data_root),
                    "organization": "case_based" if entry["family"] == "rcaeval" else "time_series",
                    "format": "mixed",
                    "external_knowledge_paths": [],
                    "description": "Prepared telemetry with bindings from configs/benchmarks/" + entry["schema_template"]},
        "time": {"timezone": entry["timezone"], "timestamp_unit": "mixed", "source_units": entry["source_units"]},
        "entities": {"description": "Use the validated source schema bindings; no candidate labels were read.", "types": {}},
        "sources": sources,
        "notes": ("Select telemetry by the requested time window; incident IDs identify storage partitions only. "
                  "Use each layout variant's explicit timestamp unit and source bindings. "
                  "Read knowledge/L1/prepared_layout.md and data_manifest.json alongside this profile."),
        "quality": {"known_issues": ["CSV validation checks headers, not every row or timestamp unit.",
                                     "Missing sources are recorded; inventory does not prove full benchmark coverage."]},
        "stats": {"telemetry_files": len(files), "telemetry_bytes": sum(f["bytes"] for f in files)},
        "tool_hints": {},
    }


def prepare(args):
    registry = read_json(REGISTRY)
    entry = registry["datasets"][args.dataset]
    args.data_root = args.data_root.expanduser().resolve()
    args.output = args.output.expanduser().resolve()
    args.name = args.name or args.dataset + "-prepared"
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", args.name):
        raise ValueError("--name must be a simple dataset identifier")
    if not args.data_root.is_dir():
        raise ValueError("--data-root is not a directory")
    if args.output.exists() and not args.output.is_dir():
        raise ValueError("--output must be a directory")
    if inside(args.output, args.data_root) or inside(args.data_root, args.output):
        raise ValueError("Output configuration and data root must be separate directories")
    for relative in OWNED_FILES:
        path = args.output / relative
        if path.exists() and not args.force:
            raise ValueError(f"Refusing to overwrite {relative}; use another --output or --force")
        cursor = path
        while cursor != args.output.parent:
            if cursor.is_symlink():
                raise ValueError("Output paths must not contain symlinks")
            cursor = cursor.parent
    schema_path = REGISTRY.parent / entry["schema_template"]
    config = read_json(schema_path)
    sources = allowed_sources(config, entry)
    if args.layout == "re2-legacy":
        result = stage_legacy(args, entry, sources)
        if isinstance(result, dict):
            return result
        args.data_root = result
    elif args.stage_root or args.private_map:
        raise ValueError("--stage-root and --private-map require --layout re2-legacy")
    files, observed, warnings = inventory(args.data_root, sources, args.sha256)
    if args.dry_run:
        return {"dry_run": True, "dataset": args.dataset, "telemetry_files": len(files), "warnings": warnings}
    config["dataset_name"] = args.name
    config["source_schemas"] = observed
    config["benchmark"] = {"family": entry["family"], "subset": args.dataset.split("-", 1)[1]}
    manifest = {"schema_version": 1, "dataset": args.dataset, "dataset_name": args.name,
                "layout": args.layout, "source": registry["sources"][entry["family"]],
                "preparation_script_sha256": digest(Path(__file__).resolve()),
                "schema_template": schema_path.relative_to(ROOT).as_posix(),
                "schema_template_sha256": digest(schema_path),
                "path_base": "telemetry root supplied to prepare_data.py (not embedded)",
                "sha256_enabled": args.sha256, "warnings": warnings, "files": files}
    layout = ("# Prepared telemetry layout\n\n"
              "Read dataset_profile.yaml and _config.json in this dataset's config directory for the local root and source bindings.\n"
              "All data_manifest.json paths are relative to that root. It includes only supported telemetry files.\n"
              "Select partitions by the requested time window; incident IDs are storage partitions, not queries.\n"
              "RCAEval manifest entries include telemetry time ranges in Unix seconds; OpenRCA is date partitioned.\n"
              "Use CSV parsers and chunked reads for logs/traces. Raw epoch timestamps are UTC; answer datetimes use Asia/Shanghai.\n"
              "Ground truth, injection times, original case names, query tables, and private case maps belong to the evaluator.\n"
              "The diagnosis agent implements data loading and tool idea cards using this profile and the source bindings.\n"
              "Use /ops-harness:setup to enrich the profile and L1 domain knowledge when needed.\n")
    # Bind the algorithm guidance without copying sample paths or persistent state.
    profile_id = {"openrca-bank": "openrca-bank-telemetry",
                  "openrca-telecom": "openrca-telecom-telemetry",
                  "rcaeval-ss": "ss"}.get(args.dataset, args.dataset)
    notes = ROOT / "examples" / "profiles" / profile_id / "knowledge" / "L1"
    manifest["reference_notes"] = []
    for note in sorted(notes.glob("*.md")):
        manifest["reference_notes"].append({"path": note.relative_to(ROOT).as_posix(),
                                            "sha256": digest(note)})
        layout += ("\n---\n\nReference for the public benchmark. Local schemas, paths, coverage "
                   "and time ranges in your manifest take precedence over all examples. "
                   "Use telemetry only. Never look up a query or label table.\n\n"
                   + note.read_text(encoding="utf-8"))
    contents = {"dataset_profile.yaml": json_text(profile(args, entry, observed, files)),
                "_config.json": json_text(config), "data_manifest.json": json_text(manifest),
                "knowledge/L1/prepared_layout.md": layout}
    for relative, content in contents.items():
        target = args.output / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    return {"dataset_name": args.name, "telemetry_files": len(files),
            "telemetry_bytes": sum(f["bytes"] for f in files), "warnings": warnings,
            "output": str(args.output), "active_dataset_changed": False}


def parser():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--dataset", required=True, choices=sorted(read_json(REGISTRY)["datasets"]))
    cli.add_argument("--data-root", required=True, type=Path, help="Extracted telemetry root; see datasets.md")
    cli.add_argument("--output", required=True, type=Path, help="Destination dataset config directory; never implicit")
    cli.add_argument("--name", help="Generated harness dataset name (default: DATASET-prepared)")
    cli.add_argument("--layout", choices=("normalized", "re2-legacy"), default="normalized")
    cli.add_argument("--stage-root", type=Path, help="New telemetry-only directory for legacy RCAEval")
    cli.add_argument("--private-map", type=Path, help="Evaluator-only mapping outside stage/config directories")
    cli.add_argument("--stage-mode", choices=("copy", "hardlink"), default="copy")
    cli.add_argument("--seed", type=int, default=0, help="Deterministic legacy partition shuffle; recorded privately")
    cli.add_argument("--sha256", action="store_true", help="Hash all supported telemetry (can be slow)")
    cli.add_argument("--dry-run", action="store_true", help="Validate without creating any output")
    cli.add_argument("--force", action="store_true", help="Replace generated config files, never an existing stage/map")
    return cli


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        print(json_text(prepare(args)), end="")
    except (ValueError, OSError, json.JSONDecodeError, csv.Error) as error:
        print(f"prepare_data: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
