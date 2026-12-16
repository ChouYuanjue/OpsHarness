# Copyright (c) 2026 ByteDance Ltd. and/or its affiliates
# SPDX-License-Identifier: MIT

"""Standardized RCA scoring for evolve — a thin adapter over the vendored ``standard_eval`` core.

evolve scores **exactly** the way the standardized experiment framework (TestOpsHarness)
does: a diagnosis's final answer is the standardized JSON (rank keys ``"1".."5"``, each
``{root cause occurrence datetime, root cause component, root cause reason}``); ground
truth is a unified ``root_causes`` list; scoring is **field-point** —
``Score = MatchedPoints / TotalPoints`` — with bitmask-DP optimal multi-fault assignment
and Top-1/3/5 prefix scoring. All of that logic lives in ``evolve/standard_eval/``
(unchanged from TestOpsHarness apart from file headers). This module only:

* maps an evolve dataset name → ``(family, subset)`` so the right reason normalizer and
  network-reason **merge group** apply (``family`` ∈ openrca / rcaeval / rcabench / aiops2025),
* turns a diagnose trajectory's final text into the standardized prediction ``root_causes``
  (via ``predictions.normalize_<family>_prediction`` + ``root_causes_from_normalized_prediction``),
* builds the ``(gt_record, pred_record)`` pair and calls ``standard_eval.score_case``.

The old prose / bilingual / markdown-table parsing and the bespoke
``{correct,partial,wrong}`` verdict were removed: diagnose now emits the standardized JSON,
so a single ruler — identical to TestOpsHarness — replaces them.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from evolve.standard_eval import evaluation as E
from evolve.standard_eval import predictions as P

_PROJECT_ROOT = Path(__file__).resolve().parent.parent

# family → the normalizer that canonicalizes raw agent text into a standard prediction
# (best ``{...}`` candidate, reason mapped to the dataset's label set, ranks "1".."5").
_NORMALIZERS = {
    "openrca": P.normalize_openrca_prediction,
    "rcaeval": P.normalize_rcaeval_prediction,
    "rcabench": P.normalize_rcabench_prediction,
    "aiops2025": P.normalize_aiops2025_prediction,
}

# Built-in evolve-dataset-name → (family, subset). ``subset`` must match the keys in
# ``NETWORK_REASON_MERGE_GROUPS`` / ``RCAEVAL_SUBSETS`` so the merge-families variant and
# the per-subset summary grouping line up with the standard framework.
_NAME_TO_FAMILY = {
    "openrca-bank-telemetry": ("openrca", "bank"),
    "openrca-bank": ("openrca", "bank"),
    "openrca-market": ("openrca", "market"),
    "openrca-market-telemetry": ("openrca", "market"),
    "openrca-telecom-telemetry": ("openrca", "telecom"),
    "openrca-telecom": ("openrca", "telecom"),
    "rcaeval-ob": ("rcaeval", "ob"),
    "rcaeval-ss": ("rcaeval", "ss"),
    "ss": ("rcaeval", "ss"),
    "rcaeval-tt": ("rcaeval", "tt"),
    "rcabench-anonymized": ("rcabench", "rcabench"),
    "rcabench": ("rcabench", "rcabench"),
    "aiops2025": ("aiops2025", "aiops2025"),
    "AIOPS2025": ("aiops2025", "aiops2025"),
}


def _active_dataset() -> str | None:
    try:
        from tools import _utils  # local import: avoid a hard dep at module load
        return _utils.active_dataset()
    except Exception:
        try:
            active = json.loads((_PROJECT_ROOT / "tools" / "_active.json").read_text())
            return active.get("dataset_name")
        except Exception:
            return None


def _infer_family(name: str) -> tuple[str, str]:
    low = (name or "").lower()
    if low.startswith("openrca"):
        for key in ("bank", "telecom", "market"):
            if key in low:
                return ("openrca", key)
        return ("openrca", "")
    if low.startswith("rcaeval") or low in ("ob", "ss", "tt"):
        for key in ("ob", "ss", "tt"):
            if key in low:
                return ("rcaeval", key)
        return ("rcaeval", "")
    if "rcabench" in low:
        return ("rcabench", "rcabench")
    if "aiops" in low:
        return ("aiops2025", "aiops2025")
    return (low or "", "")


def family_for(dataset: str | None = None) -> tuple[str, str]:
    """Resolve an evolve dataset name → ``(family, subset)``.

    Resolution order: an explicit ``benchmark: {family, subset}`` block in
    ``configs/<dataset>/_config.json`` (the standardized configs may declare it), else the
    built-in table, else name-prefix inference. ``family`` selects the reason normalizer +
    merge group; ``subset`` keys the merge group and the summary grouping.
    """
    ds = dataset or os.environ.get("OPSHARNESS_DATASET") or _active_dataset()
    if not ds:
        return ("", "")
    try:
        cfg = json.loads((_PROJECT_ROOT / "configs" / ds / "_config.json").read_text())
        bench = cfg.get("benchmark") or {}
        if bench.get("family"):
            return (str(bench["family"]), str(bench.get("subset") or ""))
    except Exception:
        pass
    if ds in _NAME_TO_FAMILY:
        return _NAME_TO_FAMILY[ds]
    return _infer_family(ds)


# --------------------------------------------------------------------------- #
# Prediction parsing — diagnose final text → standardized root_causes
# --------------------------------------------------------------------------- #
def _component_str(value: Any) -> Any:
    """Render a component (possibly a list, e.g. RCABench/AIOps) as a display string."""
    if isinstance(value, list):
        return ", ".join(str(x) for x in value if x) or None
    return value


def parse_prediction(text: str, dataset: str | None = None) -> dict:
    """Standardized prediction extracted from a diagnose trajectory's final text.

    Picks the active dataset's family normalizer, canonicalizes the raw text into the
    standard shape, and returns the ``root_causes`` list plus Top-1 convenience fields
    (``component`` / ``reason`` / ``rc_time``) and the ranked candidate component list so
    labels and report renderers can show a single headline answer.
    """
    family, _subset = family_for(dataset)
    normalizer = _NORMALIZERS.get(family, P.normalize_openrca_prediction)
    normalized_raw = normalizer(text or "")
    normalized: Any = {}
    if normalized_raw and normalized_raw.strip().startswith("{"):
        try:
            normalized = json.loads(normalized_raw)
        except (json.JSONDecodeError, ValueError):
            normalized = {}
    if not isinstance(normalized, dict):
        normalized = {}

    roots = E.root_causes_from_normalized_prediction(family, normalized)
    top = roots[0] if roots else {}
    return {
        "root_causes": roots,
        "component": _component_str(top.get(E.FIELD_COMPONENT)),
        "reason": top.get(E.FIELD_REASON),
        "rc_time": top.get(E.FIELD_TIME),
        "candidates": [_component_str(r.get(E.FIELD_COMPONENT)) for r in roots],
        "parsed": any(E.has_value(r.get(f)) for r in roots for f in E.ROOT_CAUSE_FIELDS),
        "family": family,
    }


# --------------------------------------------------------------------------- #
# Truth normalization + scoring
# --------------------------------------------------------------------------- #
def _unified_root(r: dict) -> dict:
    """One ground-truth root in the standard shape, accepting flat aliases.

    Reads the canonical ``root cause *`` keys; falls back to the flat
    ``component`` / ``reason`` / ``rc_time`` (+ ``time``) the evaluate CLI passes. A
    ``None`` field means "this axis is not scored for this case" — which is exactly how
    query-aware datasets (telecom reason-only, bank time-only) are handled.
    """
    def pick(*keys):
        for k in keys:
            if r.get(k) is not None:
                return r.get(k)
        return None

    out = {
        E.FIELD_TIME: pick(E.FIELD_TIME, "rc_time", "time"),
        E.FIELD_COMPONENT: pick(E.FIELD_COMPONENT, "component"),
        E.FIELD_REASON: pick(E.FIELD_REASON, "reason"),
    }
    tol = r.get("time_tolerance_minutes")
    if tol is not None:
        out["time_tolerance_minutes"] = tol
    return out


def normalize_truth(truth: Any) -> list[dict]:
    """Coerce supplied truth into a unified ``root_causes`` list.

    Accepts (a) a list of unified roots (e.g. a ``unified_groundtruth.jsonl`` row's
    ``root_causes``), or (b) a single flat ``{component, reason, rc_time}`` dict.
    """
    if truth is None:
        return []
    if isinstance(truth, dict) and isinstance(truth.get("root_causes"), list):
        truth = truth["root_causes"]
    if isinstance(truth, list):
        return [_unified_root(r) for r in truth if isinstance(r, dict)]
    if isinstance(truth, dict):
        return [_unified_root(truth)]
    return []


def _record(roots: list[dict], dataset: str | None, *, case_key: str = "case",
            status: str = "ok") -> dict:
    family, subset = family_for(dataset)
    return {"dataset": family, "subset": subset, "query_index": 0,
            "case_id": case_key, "case_key": case_key,
            "root_causes": roots, "status": status}


def score_prediction(pred_roots: list[dict], truth: Any, dataset: str | None = None, *,
                     time_tolerance_minutes: int = 1, merge: bool = False,
                     status: str = "ok") -> dict:
    """Score already-parsed prediction roots against truth → standard per-case score dict
    (``TotalPoints``, ``MatchedPoints``, ``Score``, ``Correct``/``Partial``, and the
    ``Top{1,3,5}{Score,Correct,Partial}`` fields)."""
    gt_roots = normalize_truth(truth)
    gt = _record(gt_roots, dataset)
    pred = _record(list(pred_roots or []), dataset, status=status)
    if merge:
        gt = E.record_with_merged_reason_families(gt)
        pred = E.record_with_merged_reason_families(pred)
    return E.score_case(gt, pred, time_tolerance_minutes=time_tolerance_minutes)


def score_text(text: str, truth: Any, dataset: str | None = None, *,
               time_tolerance_minutes: int = 1, merge: bool = False) -> dict:
    """**The single ruler.** A diagnose final text + its truth → the standard per-case
    score (same fields as ``standard_eval.score_case``), with the parsed ``prediction``
    attached under ``"prediction"``. Used by both ``evolve/evaluate.py`` and the testbench
    so every measurement is produced identically.
    """
    pred = parse_prediction(text, dataset)
    result = score_prediction(pred["root_causes"], truth, dataset,
                              time_tolerance_minutes=time_tolerance_minutes, merge=merge)
    result["prediction"] = pred
    return result
