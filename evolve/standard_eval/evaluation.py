# Copyright (c) 2026 ByteDance Ltd. and/or its affiliates
# SPDX-License-Identifier: MIT
#
# Copied from TestOpsHarness/utils/evaluation.py at 02b68ca.

from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable


SCHEMA_VERSION = 1
FIELD_TIME = "root cause occurrence datetime"
FIELD_COMPONENT = "root cause component"
FIELD_REASON = "root cause reason"
ROOT_CAUSE_FIELDS = (FIELD_TIME, FIELD_COMPONENT, FIELD_REASON)
DATETIME_FORMAT = "%Y-%m-%d %H:%M:%S"
DATETIME_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")
MAX_PREDICTION_ROOT_CAUSES = 5
TOPK_VALUES = (1, 3, 5)
MERGED_REASON_LABEL = "network issue"
NETWORK_REASON_MERGE_GROUPS = {
    ("openrca", "bank"): {
        "network latency",
        "network packet loss",
    },
    ("openrca", "market"): {
        "container network packet retransmission",
        "container network packet corruption",
        "container network latency",
        "container packet loss",
    },
    ("openrca", "market-cloudbed-1"): {
        "container network packet retransmission",
        "container network packet corruption",
        "container network latency",
        "container packet loss",
    },
    ("openrca", "market-cloudbed-2"): {
        "container network packet retransmission",
        "container network packet corruption",
        "container network latency",
        "container packet loss",
    },
    ("openrca", "telecom"): {
        "network delay",
        "network loss",
    },
    ("aiops2025", "aiops2025"): {
        "network corrupt",
        "network delay",
        "network loss",
    },
}

OPENRCA_QUERY_FILES = {
    "bank": "bank-query.csv",
    "telecom": "telecom-query.csv",
    "market-cloudbed-1": "market1-query.csv",
    "market-cloudbed-2": "market2-query.csv",
}
RCAEVAL_SUBSETS = ("ob", "ss", "tt")
RCABENCH_FAULT_TYPE_REASON = {
    "0": "pod-kill",
    "1": "pod-failure",
    "2": "container-kill",
    "5": "request-abort",
    "6": "response-abort",
    "7": "request-delay",
    "8": "response-delay",
    "9": "response-replace-body",
    "10": "response-patch-body",
    "11": "request-replace-path",
    "12": "request-replace-method",
    "13": "response-replace-code",
    "15": "dns",
    "16": "time",
    "17": "network-delay",
    "18": "network-loss",
    "20": "network-corrupt",
    "21": "network-bandwidth",
    "22": "network-partition",
    "23": "latency",
    "24": "return",
    "25": "exception",
    "27": "cpu-stress",
    "28": "memory-stress",
    "29": "mysql-latency",
}


@dataclass(frozen=True)
class EvalReport:
    cases: list[dict[str, Any]]
    summary: list[dict[str, Any]]


def normalize_space(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def normalized_text(value: Any) -> str:
    return normalize_space(value).lower()


def merged_reason_text(dataset: Any, subset: Any, reason: Any) -> Any:
    text = normalized_text(reason)
    if not text:
        return reason
    merge_group = NETWORK_REASON_MERGE_GROUPS.get(
        (normalized_text(dataset), normalized_text(subset))
    )
    if merge_group and text in merge_group:
        return MERGED_REASON_LABEL
    return reason


def record_with_merged_reason_families(record: dict[str, Any]) -> dict[str, Any]:
    merged = dict(record)
    roots = []
    for root in record.get("root_causes") or []:
        if not isinstance(root, dict):
            roots.append(root)
            continue
        root_copy = dict(root)
        root_copy[FIELD_REASON] = merged_reason_text(
            record.get("dataset"),
            record.get("subset"),
            root_copy.get(FIELD_REASON),
        )
        roots.append(root_copy)
    merged["root_causes"] = roots
    return merged


def records_with_merged_reason_families(
    records: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    return [record_with_merged_reason_families(record) for record in records]


def canonical_component_text(value: Any) -> str:
    text = normalized_text(value)
    if not text:
        return ""

    if text.endswith("-grpc"):
        text = text[: -len("-grpc")]

    replica_match = re.fullmatch(r"(.+)-\d+", text)
    if replica_match:
        base = replica_match.group(1)
        if "service" in base or base.startswith("tidb-"):
            text = base

    if text.endswith("-grpc"):
        text = text[: -len("-grpc")]
    return text


def has_value(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, list):
        return any(has_value(item) for item in value)
    return bool(str(value).strip())


def component_set(value: Any) -> set[str]:
    if isinstance(value, list):
        return {
            component
            for item in value
            if (component := canonical_component_text(item))
        }
    component = canonical_component_text(value)
    return {component} if component else set()


def normalized_component(value: Any) -> Any:
    components = sorted(component_set(value))
    if not components:
        return ""
    if len(components) == 1:
        return components[0]
    return components


def component_matches(predicted: Any, expected: Any) -> bool:
    predicted_components = component_set(predicted)
    expected_components = component_set(expected)
    return bool(predicted_components and expected_components and predicted_components & expected_components)


def output_value(value: Any) -> Any:
    if isinstance(value, list):
        return [output_value(item) for item in value]
    if isinstance(value, dict):
        return {str(key): output_value(item) for key, item in value.items()}
    if value is None:
        return None
    text = normalize_space(value)
    return text or None


def compact_json(value: Any) -> str:
    return json.dumps(output_value(value), ensure_ascii=False, sort_keys=True)


def parse_datetime(value: Any) -> datetime | None:
    text = normalize_space(value)
    if not DATETIME_PATTERN.fullmatch(text):
        return None
    try:
        return datetime.strptime(text, DATETIME_FORMAT)
    except ValueError:
        return None


def case_key(dataset: str, subset: str, query_index: int, case_id: str) -> str:
    return f"{dataset}/{subset}/{query_index}/{case_id}"


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as file:
        for line_number, line in enumerate(file, 1):
            if not line.strip():
                continue
            item = json.loads(line)
            if not isinstance(item, dict):
                raise ValueError(f"{path}:{line_number} is not a JSON object")
            rows.append(item)
    return rows


def write_jsonl(path: Path, rows: Iterable[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as file:
        for row in rows:
            json.dump(row, file, ensure_ascii=False)
            file.write("\n")


def root_cause_with_id(root_cause_id: str) -> dict[str, Any]:
    return {
        "root_cause_id": root_cause_id,
        FIELD_TIME: None,
        FIELD_COMPONENT: None,
        FIELD_REASON: None,
    }


def parse_openrca_scoring_points(scoring_points: str) -> list[dict[str, Any]]:
    roots: dict[int, dict[str, Any]] = {}

    def ensure_root(index: int) -> dict[str, Any]:
        if index not in roots:
            roots[index] = root_cause_with_id(f"gt-{index}")
        return roots[index]

    time_patterns = (
        re.compile(
            r"^The only root cause occurrence time is within "
            r"(?P<tolerance>\d+) minutes?.* of (?P<time>\d{4}-\d{2}-\d{2} "
            r"\d{2}:\d{2}:\d{2})$",
            re.IGNORECASE,
        ),
        re.compile(
            r"^The (?P<index>\d+)-th root cause occurrence time is within "
            r"(?P<tolerance>\d+) minutes?.* of (?P<time>\d{4}-\d{2}-\d{2} "
            r"\d{2}:\d{2}:\d{2})$",
            re.IGNORECASE,
        ),
    )
    component_patterns = (
        re.compile(
            r"^The only predicted root cause component is (?P<value>.+)$",
            re.IGNORECASE,
        ),
        re.compile(
            r"^The (?P<index>\d+)-th predicted root cause component is (?P<value>.+)$",
            re.IGNORECASE,
        ),
    )
    reason_patterns = (
        re.compile(
            r"^The only predicted root cause reason is (?P<value>.+)$",
            re.IGNORECASE,
        ),
        re.compile(
            r"^The (?P<index>\d+)-th predicted root cause reason is (?P<value>.+)$",
            re.IGNORECASE,
        ),
    )

    for raw_line in str(scoring_points or "").splitlines():
        line = normalize_space(raw_line)
        if not line:
            continue

        matched = False
        for pattern in time_patterns:
            match = pattern.match(line)
            if not match:
                continue
            index = int(match.groupdict().get("index") or 1)
            root = ensure_root(index)
            root[FIELD_TIME] = match.group("time")
            root["time_tolerance_minutes"] = int(match.group("tolerance"))
            matched = True
            break
        if matched:
            continue

        for pattern, field in (
            (component_patterns[0], FIELD_COMPONENT),
            (component_patterns[1], FIELD_COMPONENT),
            (reason_patterns[0], FIELD_REASON),
            (reason_patterns[1], FIELD_REASON),
        ):
            match = pattern.match(line)
            if not match:
                continue
            index = int(match.groupdict().get("index") or 1)
            ensure_root(index)[field] = normalize_space(match.group("value"))
            matched = True
            break

        if not matched:
            raise ValueError(f"Unsupported OpenRCA scoring point line: {line}")

    return [roots[index] for index in sorted(roots)]


def build_openrca_groundtruth(all_label_root: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    openrca_root = all_label_root / "OpenRCA"
    for subset, filename in OPENRCA_QUERY_FILES.items():
        path = openrca_root / filename
        if not path.exists():
            continue
        with path.open("r", encoding="utf-8", newline="") as file:
            for query_index, row in enumerate(csv.DictReader(file)):
                case_id = normalize_space(row.get("task_index") or str(query_index))
                records.append(
                    {
                        "schema_version": SCHEMA_VERSION,
                        "dataset": "openrca",
                        "subset": subset,
                        "query_index": query_index,
                        "case_id": case_id,
                        "case_key": case_key("openrca", subset, query_index, case_id),
                        "root_causes": parse_openrca_scoring_points(
                            row.get("scoring_points", "")
                        ),
                        "source": {"path": str(path), "row": query_index},
                    }
                )
    return records


def build_rcaeval_groundtruth(all_label_root: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    label_root = all_label_root / "RCAEval-V2-Label"
    for subset in RCAEVAL_SUBSETS:
        path = label_root / f"anonymization_mapping_{subset}.csv"
        if not path.exists():
            continue
        with path.open("r", encoding="utf-8", newline="") as file:
            for query_index, row in enumerate(csv.DictReader(file)):
                case_id = normalize_space(row.get("new_name") or str(query_index))
                root = root_cause_with_id("gt-1")
                root[FIELD_COMPONENT] = normalize_space(row.get("component"))
                root[FIELD_REASON] = normalize_space(row.get("reason"))
                root[FIELD_TIME] = normalize_space(row.get("fault_time_readable"))
                records.append(
                    {
                        "schema_version": SCHEMA_VERSION,
                        "dataset": "rcaeval",
                        "subset": subset,
                        "query_index": query_index,
                        "case_id": case_id,
                        "case_key": case_key("rcaeval", subset, query_index, case_id),
                        "root_causes": [root],
                        "source": {"path": str(path), "row": query_index},
                    }
                )
    return records


def json_list(value: Any) -> list[str]:
    text = normalize_space(value)
    if not text:
        return []
    parsed = json.loads(text)
    if isinstance(parsed, list):
        return [normalize_space(item) for item in parsed if normalize_space(item)]
    if parsed is None:
        return []
    return [normalize_space(parsed)]


def rcabench_reason(row: dict[str, str]) -> str:
    fault_type_text = normalize_space(row.get("fault_type"))
    if fault_type_text and not fault_type_text.isdigit():
        return fault_type_text
    fault_type_id = normalize_space(row.get("fault_type_id") or fault_type_text)
    reason = RCABENCH_FAULT_TYPE_REASON.get(fault_type_id)
    if reason:
        return reason
    name = normalize_space(row.get("injection_name") or row.get("original_case"))
    tokens = name.split("-")
    if tokens and re.fullmatch(r"ts\d+", tokens[0]):
        tokens = tokens[1:]
    if tokens:
        tokens = tokens[:-1]
    if not tokens:
        return ""
    return "-".join(tokens[-2:]) if len(tokens) > 1 else tokens[0]


def build_rcabench_groundtruth(all_label_root: Path) -> list[dict[str, Any]]:
    path = all_label_root / "RCABench" / "0-label" / "ground_truth.csv"
    if not path.exists():
        return []

    records: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8", newline="") as file:
        for query_index, row in enumerate(csv.DictReader(file)):
            case_id = normalize_space(row.get("incident_id") or str(query_index))
            components = json_list(row.get("gt_service"))
            if not components:
                components = json_list(row.get("gt_container"))
            root = root_cause_with_id("gt-1")
            root[FIELD_COMPONENT] = components
            root[FIELD_REASON] = rcabench_reason(row)
            records.append(
                {
                    "schema_version": SCHEMA_VERSION,
                    "dataset": "rcabench",
                    "subset": "rcabench",
                    "query_index": query_index,
                    "case_id": case_id,
                    "case_key": case_key("rcabench", "rcabench", query_index, case_id),
                    "root_causes": [root],
                    "source": {"path": str(path), "row": query_index},
                }
            )
    return records


def aiops_locations(row: dict[str, Any]) -> Any:
    instance = row.get("instance")
    if has_value(instance):
        return instance
    service = normalize_space(row.get("service"))
    if service:
        return service
    source = normalize_space(row.get("source"))
    destination = normalize_space(row.get("destination"))
    if source and destination:
        return [source, destination]
    return source or destination


def build_aiops2025_groundtruth(all_label_root: Path) -> list[dict[str, Any]]:
    path = all_label_root / "AIOPS25" / "groundtruth.jsonl"
    if not path.exists():
        return []

    records: list[dict[str, Any]] = []
    for query_index, row in enumerate(read_jsonl(path)):
        case_id = normalize_space(row.get("uuid") or str(query_index))
        root = root_cause_with_id("gt-1")
        root[FIELD_COMPONENT] = aiops_locations(row)
        root[FIELD_REASON] = normalize_space(row.get("fault_type"))
        records.append(
            {
                "schema_version": SCHEMA_VERSION,
                "dataset": "aiops2025",
                "subset": "aiops2025",
                "query_index": query_index,
                "case_id": case_id,
                "case_key": case_key("aiops2025", "aiops2025", query_index, case_id),
                "root_causes": [root],
                "source": {"path": str(path), "row": query_index},
            }
        )
    return records


def build_unified_groundtruth(all_label_root: Path) -> list[dict[str, Any]]:
    records = []
    records.extend(build_openrca_groundtruth(all_label_root))
    records.extend(build_rcaeval_groundtruth(all_label_root))
    records.extend(build_rcabench_groundtruth(all_label_root))
    records.extend(build_aiops2025_groundtruth(all_label_root))
    return records


def load_groundtruth_jsonl(path: Path) -> list[dict[str, Any]]:
    records = read_jsonl(path)
    missing = [index for index, row in enumerate(records) if "case_key" not in row]
    if missing:
        raise ValueError(f"{path}: records missing case_key at rows {missing[:5]}")
    return records


def load_prediction_jsonl(paths: Iterable[Path]) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for path in paths:
        records.extend(read_jsonl(path))
    return records


def non_empty_scoring_fields(root_cause: dict[str, Any]) -> list[str]:
    return [field for field in ROOT_CAUSE_FIELDS if has_value(root_cause.get(field))]


def field_match(
    gt_root: dict[str, Any],
    pred_root: dict[str, Any],
    field: str,
    *,
    default_time_tolerance_minutes: int,
) -> bool:
    return field_comparison(
        gt_root,
        pred_root,
        field,
        default_time_tolerance_minutes=default_time_tolerance_minutes,
    )["matched"]


def field_comparison(
    gt_root: dict[str, Any],
    pred_root: dict[str, Any],
    field: str,
    *,
    default_time_tolerance_minutes: int,
) -> dict[str, Any]:
    expected = gt_root.get(field)
    predicted = pred_root.get(field)
    detail: dict[str, Any] = {
        "field": field,
        "expected": output_value(expected),
        "predicted": output_value(predicted),
        "matched": False,
    }
    if not has_value(expected):
        detail["why"] = "GT has no scoring value for this field."
        return detail

    if field == FIELD_COMPONENT:
        detail["normalized_expected"] = normalized_component(expected)
        detail["normalized_predicted"] = normalized_component(predicted)
        detail["matched"] = component_matches(predicted, expected)
        detail["why"] = (
            "component matches after normalization"
            if detail["matched"]
            else "component mismatch after normalization"
        )
        return detail

    if field == FIELD_REASON:
        detail["normalized_expected"] = normalized_text(expected)
        detail["normalized_predicted"] = normalized_text(predicted)
        detail["matched"] = (
            detail["normalized_predicted"] == detail["normalized_expected"]
        )
        detail["why"] = (
            "reason matches after normalization"
            if detail["matched"]
            else "reason mismatch after normalization"
        )
        return detail

    if field == FIELD_TIME:
        pred_time = parse_datetime(predicted)
        gt_time = parse_datetime(expected)
        tolerance = int(
            gt_root.get("time_tolerance_minutes") or default_time_tolerance_minutes
        )
        detail["tolerance_minutes"] = tolerance
        if pred_time is None or gt_time is None:
            detail["why"] = (
                "prediction time is missing or not in YYYY-MM-DD HH:MM:SS"
                if pred_time is None
                else "GT time is not in YYYY-MM-DD HH:MM:SS"
            )
            return detail
        delta_seconds = int(abs((pred_time - gt_time).total_seconds()))
        detail["delta_seconds"] = delta_seconds
        detail["matched"] = delta_seconds <= tolerance * 60
        detail["why"] = (
            f"time delta {delta_seconds}s is within {tolerance} minute tolerance"
            if detail["matched"]
            else f"time delta {delta_seconds}s exceeds {tolerance} minute tolerance"
        )
        return detail

    detail["why"] = "unsupported scoring field"
    return detail


def pair_score(
    gt_root: dict[str, Any],
    pred_root: dict[str, Any],
    *,
    default_time_tolerance_minutes: int,
) -> dict[str, Any]:
    field_details: list[dict[str, Any]] = []
    for field in non_empty_scoring_fields(gt_root):
        field_details.append(
            field_comparison(
                gt_root,
                pred_root,
                field,
                default_time_tolerance_minutes=default_time_tolerance_minutes,
            )
        )
    field_hits = {detail["field"]: detail["matched"] for detail in field_details}
    return {
        "matched_points": sum(1 for hit in field_hits.values() if hit),
        "field_hits": field_hits,
        "field_details": field_details,
    }


def best_root_cause_assignment(
    gt_roots: list[dict[str, Any]],
    pred_roots: list[dict[str, Any]],
    *,
    default_time_tolerance_minutes: int = 1,
) -> dict[str, Any]:
    pair_scores = [
        [
            pair_score(
                gt_root,
                pred_root,
                default_time_tolerance_minutes=default_time_tolerance_minutes,
            )
            for gt_root in gt_roots
        ]
        for pred_root in pred_roots
    ]
    pred_count = len(pred_roots)
    gt_count = len(gt_roots)

    @lru_cache(maxsize=None)
    def solve(pred_index: int, gt_mask: int) -> tuple[int, tuple[tuple[int, int], ...]]:
        if pred_index >= pred_count:
            return 0, ()

        best_points, best_pairs = solve(pred_index + 1, gt_mask)
        for gt_index in range(gt_count):
            if gt_mask & (1 << gt_index):
                continue
            points = pair_scores[pred_index][gt_index]["matched_points"]
            if points <= 0:
                continue
            next_points, next_pairs = solve(
                pred_index + 1,
                gt_mask | (1 << gt_index),
            )
            candidate_points = points + next_points
            candidate_pairs = ((pred_index, gt_index), *next_pairs)
            if (
                candidate_points > best_points
                or (
                    candidate_points == best_points
                    and len(candidate_pairs) > len(best_pairs)
                )
            ):
                best_points = candidate_points
                best_pairs = candidate_pairs
        return best_points, best_pairs

    matched_points, pairs = solve(0, 0)
    matches = []
    for pred_index, gt_index in pairs:
        detail = pair_scores[pred_index][gt_index]
        matches.append(
            {
                "prediction_index": pred_index,
                "gt_index": gt_index,
                "matched_points": detail["matched_points"],
                "field_hits": detail["field_hits"],
                "field_details": detail["field_details"],
            }
        )
    return {"matched_points": matched_points, "matches": matches}


def root_for_output(root: dict[str, Any]) -> dict[str, Any]:
    output: dict[str, Any] = {}
    if root.get("root_cause_id"):
        output["root_cause_id"] = output_value(root.get("root_cause_id"))
    for field in ROOT_CAUSE_FIELDS:
        output[field] = output_value(root.get(field))
    if root.get("time_tolerance_minutes") is not None:
        output["time_tolerance_minutes"] = root.get("time_tolerance_minutes")
    return output


def numbered_root_values(mapping: dict[str, Any]) -> list[dict[str, Any]]:
    def sort_key(value: Any) -> tuple[int, Any]:
        text = str(value)
        return (0, int(text)) if text.isdigit() else (1, text)

    return [
        value
        for key, value in sorted(mapping.items(), key=lambda item: sort_key(item[0]))
        if str(key).isdigit() and isinstance(value, dict)
    ]


def standard_root_cause_values(mapping: dict[str, Any]) -> list[dict[str, Any]]:
    raw = None
    for key in ("root_causes", "root causes"):
        value = mapping.get(key)
        if value is not None:
            raw = value
            break

    if isinstance(raw, list):
        return [item for item in raw if isinstance(item, dict)]
    if isinstance(raw, dict):
        if any(str(key).isdigit() for key in raw):
            return numbered_root_values(raw)
        return [raw]

    numbered = numbered_root_values(mapping)
    if numbered and any(
        any(field in item for field in ROOT_CAUSE_FIELDS) for item in numbered
    ):
        return numbered
    return []


def standard_prediction_roots(mapping: dict[str, Any]) -> list[dict[str, Any]]:
    roots = []
    for item in standard_root_cause_values(mapping):
        roots.append(
            {
                FIELD_TIME: item.get(FIELD_TIME)
                or item.get("fault_time_readable")
                or item.get("fault time readable")
                or None,
                FIELD_COMPONENT: item.get(FIELD_COMPONENT)
                or item.get("component")
                or item.get("location")
                or None,
                FIELD_REASON: item.get(FIELD_REASON)
                or item.get("reason")
                or item.get("anomaly type")
                or None,
            }
        )
    return roots[:MAX_PREDICTION_ROOT_CAUSES]


def root_total_points(root: dict[str, Any]) -> int:
    return len(non_empty_scoring_fields(root))


def comparison_line(detail: dict[str, Any]) -> str:
    status = "OK" if detail.get("matched") else "MISS"
    return (
        f"{detail.get('field')}: {status} "
        f"(pred={compact_json(detail.get('predicted'))}, "
        f"gt={compact_json(detail.get('expected'))}; {detail.get('why', '')})"
    )


def best_candidate_for_gt(
    gt_root: dict[str, Any],
    pred_roots: list[dict[str, Any]],
    *,
    default_time_tolerance_minutes: int,
) -> tuple[int, dict[str, Any]] | None:
    best: tuple[int, dict[str, Any]] | None = None
    for pred_index, pred_root in enumerate(pred_roots):
        detail = pair_score(
            gt_root,
            pred_root,
            default_time_tolerance_minutes=default_time_tolerance_minutes,
        )
        if best is None:
            best = (pred_index, detail)
            continue
        best_index, best_detail = best
        if (
            detail["matched_points"] > best_detail["matched_points"]
            or (
                detail["matched_points"] == best_detail["matched_points"]
                and pred_index < best_index
            )
        ):
            best = (pred_index, detail)
    return best


def build_case_diagnostics(
    gt_roots: list[dict[str, Any]],
    pred_roots: list[dict[str, Any]],
    assignment: dict[str, Any],
    *,
    default_time_tolerance_minutes: int,
) -> dict[str, Any]:
    matched_pred_indices = {
        int(match["prediction_index"]) for match in assignment.get("matches", [])
    }
    matched_gt_indices = {
        int(match["gt_index"]) for match in assignment.get("matches", [])
    }

    field_details: list[dict[str, Any]] = []
    match_details: list[dict[str, Any]] = []
    for match in assignment.get("matches", []):
        pred_index = int(match["prediction_index"])
        gt_index = int(match["gt_index"])
        detail = {
            "source": "matched_assignment",
            "prediction_index": pred_index,
            "gt_index": gt_index,
            "matched_points": match["matched_points"],
            "total_points": root_total_points(gt_roots[gt_index]),
            "fields": match.get("field_details", []),
        }
        match_details.append(detail)
        field_details.append(detail)

    unmatched_gt: list[dict[str, Any]] = []
    for gt_index, gt_root in enumerate(gt_roots):
        if gt_index in matched_gt_indices:
            continue
        unmatched_detail: dict[str, Any] = {
            "gt_index": gt_index,
            "expected": root_for_output(gt_root),
            "why": "no prediction root cause was assigned to this GT root cause",
        }
        best = best_candidate_for_gt(
            gt_root,
            pred_roots,
            default_time_tolerance_minutes=default_time_tolerance_minutes,
        )
        if best is None:
            unmatched_detail["why"] = "no prediction root cause was available"
        else:
            pred_index, best_detail = best
            unmatched_detail.update(
                {
                    "best_prediction_index": pred_index,
                    "best_candidate_matched_points": best_detail["matched_points"],
                    "best_candidate_total_points": root_total_points(gt_root),
                    "best_candidate_fields": best_detail["field_details"],
                }
            )
            field_details.append(
                {
                    "source": "unmatched_gt_best_candidate",
                    "prediction_index": pred_index,
                    "gt_index": gt_index,
                    "matched_points": best_detail["matched_points"],
                    "total_points": root_total_points(gt_root),
                    "fields": best_detail["field_details"],
                }
            )
        unmatched_gt.append(unmatched_detail)

    unmatched_predictions = [
        {
            "prediction_index": pred_index,
            "predicted": root_for_output(pred_root),
            "why": "extra prediction root cause was not part of the best assignment",
        }
        for pred_index, pred_root in enumerate(pred_roots)
        if pred_index not in matched_pred_indices
    ]

    return {
        "matches": match_details,
        "field_details": field_details,
        "unmatched_gt": unmatched_gt,
        "unmatched_predictions": unmatched_predictions,
    }


def build_evaluation_reason(
    *,
    status: str,
    total_points: int,
    matched_points: int,
    score: float,
    correct: bool,
    partial: bool,
    diagnostics: dict[str, Any],
) -> str:
    if total_points <= 0:
        return "invalid_gt: GT has no non-empty scoring fields."
    if status == "missing":
        return f"missing prediction: matched 0/{total_points} scoring fields."
    if status != "ok":
        return (
            f"prediction status is {status}; root_causes were ignored, "
            f"matched 0/{total_points} scoring fields."
        )

    verdict = "correct" if correct else "partial" if partial else "incorrect"
    lines = [
        f"{verdict}: matched {matched_points}/{total_points} scoring fields "
        f"(score={score})."
    ]

    for match in diagnostics.get("matches", []):
        field_text = "; ".join(
            comparison_line(item) for item in match.get("fields", [])
        )
        lines.append(
            f"pred#{match['prediction_index'] + 1}->gt#{match['gt_index'] + 1}: "
            f"{field_text}."
        )

    for item in diagnostics.get("unmatched_gt", []):
        if "best_prediction_index" not in item:
            lines.append(f"gt#{item['gt_index'] + 1} unmatched: {item['why']}.")
            continue
        field_text = "; ".join(
            comparison_line(field) for field in item.get("best_candidate_fields", [])
        )
        lines.append(
            f"gt#{item['gt_index'] + 1} unmatched; best pred#"
            f"{item['best_prediction_index'] + 1} has "
            f"{item['best_candidate_matched_points']}/"
            f"{item['best_candidate_total_points']}: {field_text}."
        )

    for item in diagnostics.get("unmatched_predictions", []):
        lines.append(f"pred#{item['prediction_index'] + 1} unused: {item['why']}.")

    return " ".join(lines)


def score_root_prefix(
    *,
    gt_roots: list[dict[str, Any]],
    pred_roots: list[dict[str, Any]],
    status: str,
    total_points: int,
    time_tolerance_minutes: int,
) -> dict[str, Any]:
    assignment = best_root_cause_assignment(
        gt_roots,
        pred_roots,
        default_time_tolerance_minutes=time_tolerance_minutes,
    )
    matched_points = assignment["matched_points"]
    score = round(matched_points / total_points, 2) if total_points else 0.0
    correct = score == 1.0
    partial = score > 0
    diagnostics = build_case_diagnostics(
        gt_roots,
        pred_roots,
        assignment,
        default_time_tolerance_minutes=time_tolerance_minutes,
    )
    reason = build_evaluation_reason(
        status=status,
        total_points=total_points,
        matched_points=matched_points,
        score=score,
        correct=correct,
        partial=partial,
        diagnostics=diagnostics,
    )
    return {
        "MatchedPoints": matched_points,
        "Score": score,
        "Correct": correct,
        "Partial": partial,
        "assignment": assignment,
        "diagnostics": diagnostics,
        "EvaluationReason": reason,
    }


def score_case(
    gt_record: dict[str, Any],
    pred_record: dict[str, Any] | None,
    *,
    time_tolerance_minutes: int = 1,
) -> dict[str, Any]:
    gt_roots = list(gt_record.get("root_causes") or [])
    pred_roots = []
    status = "missing"
    if pred_record is not None:
        status = normalize_space(pred_record.get("status") or "ok") or "ok"
        if status == "ok":
            pred_roots = list(pred_record.get("root_causes") or [])

    total_points = sum(len(non_empty_scoring_fields(root)) for root in gt_roots)
    if total_points <= 0:
        result = {
            "dataset": gt_record.get("dataset", ""),
            "subset": gt_record.get("subset", ""),
            "query_index": gt_record.get("query_index", ""),
            "case_id": gt_record.get("case_id", ""),
            "case_key": gt_record.get("case_key", ""),
            "status": "invalid_gt",
            "TotalPoints": 0,
            "MatchedPoints": 0,
            "Score": 0.0,
            "Correct": False,
            "Partial": False,
            "best_assignment": [],
            "gt_root_causes": [root_for_output(root) for root in gt_roots],
            "pred_root_causes": [],
            "field_details": [],
            "unmatched_gt": [],
            "unmatched_predictions": [],
            "EvaluationReason": "invalid_gt: GT has no non-empty scoring fields.",
        }
        for top_k in TOPK_VALUES:
            result[f"Top{top_k}MatchedPoints"] = 0
            result[f"Top{top_k}Score"] = 0.0
            result[f"Top{top_k}Correct"] = False
            result[f"Top{top_k}Partial"] = False
        return result

    full_score = score_root_prefix(
        gt_roots=gt_roots,
        pred_roots=pred_roots[:MAX_PREDICTION_ROOT_CAUSES],
        status=status,
        total_points=total_points,
        time_tolerance_minutes=time_tolerance_minutes,
    )
    diagnostics = full_score["diagnostics"]
    result = {
        "dataset": gt_record.get("dataset", ""),
        "subset": gt_record.get("subset", ""),
        "query_index": gt_record.get("query_index", ""),
        "case_id": gt_record.get("case_id", ""),
        "case_key": gt_record.get("case_key", ""),
        "status": status,
        "TotalPoints": total_points,
        "MatchedPoints": full_score["MatchedPoints"],
        "Score": full_score["Score"],
        "Correct": full_score["Correct"],
        "Partial": full_score["Partial"],
        "best_assignment": full_score["assignment"]["matches"],
        "gt_root_causes": [root_for_output(root) for root in gt_roots],
        "pred_root_causes": [
            root_for_output(root) for root in pred_roots[:MAX_PREDICTION_ROOT_CAUSES]
        ],
        "field_details": diagnostics["field_details"],
        "unmatched_gt": diagnostics["unmatched_gt"],
        "unmatched_predictions": diagnostics["unmatched_predictions"],
        "EvaluationReason": full_score["EvaluationReason"],
    }
    for top_k in TOPK_VALUES:
        top_score = score_root_prefix(
            gt_roots=gt_roots,
            pred_roots=pred_roots[:top_k],
            status=status,
            total_points=total_points,
            time_tolerance_minutes=time_tolerance_minutes,
        )
        result[f"Top{top_k}MatchedPoints"] = top_score["MatchedPoints"]
        result[f"Top{top_k}Score"] = top_score["Score"]
        result[f"Top{top_k}Correct"] = top_score["Correct"]
        result[f"Top{top_k}Partial"] = top_score["Partial"]
    return result


def summary_row(
    rows: list[dict[str, Any]],
    *,
    group: str,
    dataset: str = "",
    subset: str = "",
) -> dict[str, Any]:
    total = len(rows)
    correct = sum(1 for row in rows if row["Correct"])
    partial = sum(1 for row in rows if row["Partial"])
    score = round(sum(float(row["Score"]) for row in rows), 2)
    elapsed_values = [
        float(row["elapsed_seconds"])
        for row in rows
        if row.get("elapsed_seconds") is not None
    ]
    token_values = [
        int(row["tokens"])
        for row in rows
        if row.get("tokens") is not None
    ]
    summary = {
        "Group": group,
        "Dataset": dataset,
        "Subset": subset,
        "Total": total,
        "Correct": correct,
        "Partial": partial,
        "Score": score,
        "Accuracy": round(correct / total, 4) if total else 0.0,
        "Partial Accuracy": round(partial / total, 4) if total else 0.0,
        "Avg Score": round(score / total, 2) if total else 0.0,
        "Elapsed Seconds": round(sum(elapsed_values), 2) if elapsed_values else None,
        "Avg Elapsed Seconds": (
            round(sum(elapsed_values) / len(elapsed_values), 2)
            if elapsed_values
            else None
        ),
        "Tokens": sum(token_values) if token_values else None,
        "Avg Tokens": (
            round(sum(token_values) / len(token_values), 2) if token_values else None
        ),
    }
    for top_k in TOPK_VALUES:
        top_correct = sum(1 for row in rows if row.get(f"Top{top_k}Correct", False))
        top_partial = sum(1 for row in rows if row.get(f"Top{top_k}Partial", False))
        top_score = round(
            sum(float(row.get(f"Top{top_k}Score", 0.0) or 0.0) for row in rows),
            2,
        )
        summary.update(
            {
                f"Top{top_k} Correct": top_correct,
                f"Top{top_k} Partial": top_partial,
                f"Top{top_k} Score": top_score,
                f"Top{top_k} Accuracy": round(top_correct / total, 4)
                if total
                else 0.0,
                f"Top{top_k} Partial Accuracy": round(top_partial / total, 4)
                if total
                else 0.0,
                f"Top{top_k} Avg Score": round(top_score / total, 2)
                if total
                else 0.0,
            }
        )
    return summary


def summarize_scores(case_scores: list[dict[str, Any]]) -> list[dict[str, Any]]:
    valid_scores = [row for row in case_scores if row["status"] != "invalid_gt"]
    summary = [summary_row(valid_scores, group="overall")]

    datasets = sorted({str(row["dataset"]) for row in valid_scores})
    for dataset in datasets:
        dataset_rows = [row for row in valid_scores if row["dataset"] == dataset]
        summary.append(summary_row(dataset_rows, group="dataset", dataset=dataset))
        subsets = sorted({str(row["subset"]) for row in dataset_rows})
        for subset in subsets:
            subset_rows = [row for row in dataset_rows if row["subset"] == subset]
            summary.append(
                summary_row(
                    subset_rows,
                    group="subset",
                    dataset=dataset,
                    subset=subset,
                )
            )
    return summary


def evaluate(
    gt_records: list[dict[str, Any]],
    pred_records: list[dict[str, Any]],
    time_tolerance_minutes: int = 1,
    merge_reason_families: bool = False,
) -> EvalReport:
    if merge_reason_families:
        gt_records = records_with_merged_reason_families(gt_records)
        pred_records = records_with_merged_reason_families(pred_records)

    predictions_by_key = {
        str(record.get("case_key")): record
        for record in pred_records
        if record.get("case_key")
    }
    case_scores = [
        score_case(
            gt_record,
            predictions_by_key.get(str(gt_record.get("case_key"))),
            time_tolerance_minutes=time_tolerance_minutes,
        )
        for gt_record in gt_records
    ]
    return EvalReport(cases=case_scores, summary=summarize_scores(case_scores))


def write_eval_outputs(report: EvalReport, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    write_jsonl(out_dir / "eval_cases.jsonl", report.cases)

    def csv_value(value: Any) -> Any:
        if isinstance(value, (dict, list)):
            return json.dumps(value, ensure_ascii=False)
        return value

    case_fields = [
        "dataset",
        "subset",
        "query_index",
        "case_id",
        "case_key",
        "status",
        "TotalPoints",
        "MatchedPoints",
        "Score",
        "Correct",
        "Partial",
        "Top1MatchedPoints",
        "Top1Score",
        "Top1Correct",
        "Top1Partial",
        "Top3MatchedPoints",
        "Top3Score",
        "Top3Correct",
        "Top3Partial",
        "Top5MatchedPoints",
        "Top5Score",
        "Top5Correct",
        "Top5Partial",
        "elapsed_seconds",
        "tokens",
        "EvaluationReason",
        "gt_root_causes",
        "pred_root_causes",
        "field_details",
    ]
    with (out_dir / "eval_cases.csv").open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=case_fields)
        writer.writeheader()
        for row in report.cases:
            writer.writerow(
                {field: csv_value(row.get(field, "")) for field in case_fields}
            )

    with (out_dir / "eval_summary.json").open("w", encoding="utf-8") as file:
        json.dump(report.summary, file, ensure_ascii=False, indent=2)
        file.write("\n")

    summary_fields = [
        "Group",
        "Dataset",
        "Subset",
        "Total",
        "Correct",
        "Partial",
        "Score",
        "Accuracy",
        "Partial Accuracy",
        "Avg Score",
        "Top1 Correct",
        "Top1 Partial",
        "Top1 Score",
        "Top1 Accuracy",
        "Top1 Partial Accuracy",
        "Top1 Avg Score",
        "Top3 Correct",
        "Top3 Partial",
        "Top3 Score",
        "Top3 Accuracy",
        "Top3 Partial Accuracy",
        "Top3 Avg Score",
        "Top5 Correct",
        "Top5 Partial",
        "Top5 Score",
        "Top5 Accuracy",
        "Top5 Partial Accuracy",
        "Top5 Avg Score",
        "Elapsed Seconds",
        "Avg Elapsed Seconds",
        "Tokens",
        "Avg Tokens",
    ]
    with (out_dir / "eval_summary.csv").open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=summary_fields)
        writer.writeheader()
        for row in report.summary:
            writer.writerow(row)


def root_causes_from_normalized_prediction(
    dataset: str,
    normalized_prediction: dict[str, Any],
) -> list[dict[str, Any]]:
    standard_roots = standard_prediction_roots(normalized_prediction)
    if standard_roots:
        return standard_roots

    if dataset == "openrca":
        roots = []
        def openrca_key(value: Any) -> tuple[int, Any]:
            text = str(value)
            return (0, int(text)) if text.isdigit() else (1, text)

        for key in sorted(normalized_prediction, key=openrca_key):
            value = normalized_prediction[key]
            if isinstance(value, dict):
                roots.append(
                    {
                        FIELD_TIME: value.get(FIELD_TIME) or None,
                        FIELD_COMPONENT: value.get(FIELD_COMPONENT) or None,
                        FIELD_REASON: value.get(FIELD_REASON) or None,
                    }
                )
        return roots[:MAX_PREDICTION_ROOT_CAUSES]

    if dataset == "rcaeval":
        return [
            {
                FIELD_TIME: normalized_prediction.get("fault_time_readable") or None,
                FIELD_COMPONENT: normalized_prediction.get("component") or None,
                FIELD_REASON: normalized_prediction.get("reason") or None,
            }
        ][:MAX_PREDICTION_ROOT_CAUSES]

    if dataset == "rcabench":
        return [
            {
                FIELD_TIME: None,
                FIELD_COMPONENT: normalized_prediction.get("component") or None,
                FIELD_REASON: normalized_prediction.get("reason") or None,
            }
        ][:MAX_PREDICTION_ROOT_CAUSES]

    if dataset == "aiops2025":
        locations = [
            item.get("location")
            for item in normalized_prediction.get("root cause", [])
            if isinstance(item, dict) and item.get("location")
        ]
        return [
            {
                FIELD_TIME: None,
                FIELD_COMPONENT: locations,
                FIELD_REASON: normalized_prediction.get("anomaly type") or None,
            }
        ][:MAX_PREDICTION_ROOT_CAUSES]

    return []


def prediction_case_id(dataset: str, case: Any) -> str:
    if dataset == "openrca":
        return normalize_space(case.metadata.get("task_index") or case.case_id)
    return normalize_space(case.case_id)


def prediction_record_from_normalized(
    *,
    case: Any,
    normalized_prediction: dict[str, Any],
    agent: str = "codex",
    run_id: str = "",
    status: str = "ok",
) -> dict[str, Any]:
    dataset = str(case.dataset.key)
    subset = dataset
    if dataset in {"bank", "telecom", "market-cloudbed-1", "market-cloudbed-2"}:
        dataset = "openrca"
        subset = str(case.dataset.key)
    elif dataset in RCAEVAL_SUBSETS:
        dataset = "rcaeval"
        subset = str(case.dataset.key)
    elif dataset == "rcabench":
        subset = "rcabench"
    elif dataset == "aiops2025":
        subset = "aiops2025"

    case_id = prediction_case_id(dataset, case)
    return {
        "schema_version": SCHEMA_VERSION,
        "agent": agent,
        "run_id": run_id,
        "dataset": dataset,
        "subset": subset,
        "query_index": int(case.index),
        "case_id": case_id,
        "case_key": case_key(dataset, subset, int(case.index), case_id),
        "root_causes": root_causes_from_normalized_prediction(
            dataset,
            normalized_prediction,
        ),
        "status": status,
    }


def upsert_prediction_record(path: Path, record: dict[str, Any]) -> None:
    rows: dict[str, dict[str, Any]] = {}
    if path.exists() and path.stat().st_size > 0:
        for existing in read_jsonl(path):
            existing_key = str(existing.get("case_key", ""))
            if existing_key:
                rows[existing_key] = existing
    rows[str(record["case_key"])] = record
    ordered = sorted(
        rows.values(),
        key=lambda row: (
            str(row.get("dataset", "")),
            str(row.get("subset", "")),
            int(row.get("query_index", 0)),
            str(row.get("case_id", "")),
        ),
    )
    write_jsonl(path, ordered)
