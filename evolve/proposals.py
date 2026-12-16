# Copyright (c) 2026 ByteDance Ltd. and/or its affiliates
# SPDX-License-Identifier: MIT

"""Compile atomic data-plane proposals against the original live knowledge."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from evolve import stage

TARGETS = {
    "SKEL": r"L2/playbook\.md",
    "RULE": r"L2/rules\.md",
    "OP": r"L2/operations/[a-z][a-z0-9_-]*\.md",
    "TOOL": r"L2/tools/[a-z][a-z0-9_-]*\.md",
}
SECTIONS = ("Trigger", "Inputs", "Method", "Check", "Fallback", "Budget")
# Conservative sentinels only. The verifier must still review semantic leakage.
LEAK = re.compile(
    r"\b\d{4}[-_/]\d{1,2}[-_/]\d{1,2}\b|(?:trajectory_id|case_id|ground_truth|truth_root_causes|\.label\.json|\.runs/|/Users/|/home/)",
    re.I,
)


def _validate_card(target, body):
    if not body.startswith(f"# {Path(target).stem} — "):
        raise ValueError("expected card title matching slug")
    sections = re.split(r"^## (.+?)\s*$", body, flags=re.M)
    content = dict(zip(sections[1::2], sections[2::2], strict=True))
    for heading in SECTIONS:
        if not content.get(heading, "").strip():
            raise ValueError(f"missing card section {heading}")


def _edit(text, edit):
    if (
        not isinstance(edit, dict)
        or set(edit) != {"kind", "action", "target", "before", "after"}
        or not all(isinstance(v, str) for v in edit.values())
    ):
        raise ValueError("expected kind/action/target/before/after strings")
    kind, action, target, before, after = (
        edit[k] for k in ("kind", "action", "target", "before", "after")
    )
    if kind not in TARGETS or not re.fullmatch(TARGETS[kind], target):
        raise ValueError("proposal kind and dataset-local path disagree")
    if LEAK.search(after):
        raise ValueError("remove incident dates, answer keys and local paths")
    if action == "add":
        if before or not after.strip() or after in text or (kind in {"TOOL", "OP"} and text):
            raise ValueError("invalid add or repeated content")
        updated = text + ("\n" if text and not text.endswith("\n") else "") + after
    elif action in ("update", "delete"):
        if (
            not before.strip()
            or text.count(before) != 1
            or before == after
            or (action == "delete" and after)
            or (action == "update" and not after.strip())
        ):
            raise ValueError("need a unique preimage and an effective change")
        updated = text.replace(before, after, 1)
    else:
        raise ValueError("unknown action")
    if not updated.strip():
        updated = ""
    if kind == "TOOL" and updated:
        _validate_card(target, updated)
    return updated


def _tree(path):
    if path.is_symlink() or any(p.is_symlink() for p in path.rglob("*")):
        raise ValueError("knowledge must not contain symlinks")
    return {p.relative_to(path).as_posix(): p.read_bytes() for p in path.rglob("*") if p.is_file()}


def _context(root, sr):
    m = stage._read_manifest(sr)
    ds = m["dataset"]
    if (
        sr.resolve() != root.resolve() / stage.STAGE_DIRNAME / m["stage_id"]
        or Path(m["source_root"]) != root.resolve()
        or m["status"] not in ("staged", "verifying")
    ):
        raise ValueError("wrong or closed stage")
    config = root.resolve() / "configs" / ds
    dest = sr / "configs" / ds / "knowledge"
    if config.resolve() != config.absolute() or dest.resolve() != dest.absolute():
        raise ValueError("unexpected linked dataset")
    live = _tree(config / "knowledge")
    old = _tree(dest)
    if stage.knowledge_fingerprint(root, ds) != m["base_fingerprint"]:
        raise ValueError("live knowledge changed, re-stage")
    return config / "evolve" / "proposals", dest, live, old


def _compile(folder, live, ids):
    if not ids or len(set(ids)) != len(ids):
        raise ValueError("need a complete set of unique proposal ids")
    updated = live.copy()
    records = []
    for key in ids:
        if not isinstance(key, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", key):
            raise ValueError("invalid proposal id")
        src = folder / key
        if not (src / "proposal.md").read_text().strip():
            raise ValueError("missing rationale")
        raw = (src / "edit.json").read_bytes()
        edit = json.loads(raw)
        target = edit.get("target") if isinstance(edit, dict) else None
        if not isinstance(target, str):
            raise ValueError("expected one proposal target")
        body = _edit(updated.get(target, b"").decode(), edit)
        if body:
            updated[target] = body.encode()
        else:
            updated.pop(target, None)
        records.append(
            dict(
                proposal=key,
                kind=edit["kind"],
                action=edit["action"],
                files=[target],
                sha256=hashlib.sha256(raw).hexdigest(),
            )
        )
    if any(live.get(r["files"][0]) == updated.get(r["files"][0]) for r in records):
        raise ValueError("proposal cancelled out")
    return updated, records


def audit(root, sr):
    folder, _, live, actual = _context(root, sr)
    receipt = sr / "applied_proposals.json"
    if not receipt.is_file():
        raise ValueError("missing applied proposal record")
    records = json.loads(receipt.read_text())
    expected, compiled = _compile(folder, live, [r["proposal"] for r in records])
    if expected != actual or compiled != records:
        raise ValueError("proposal or staged footprint changed")
    return records


def apply(root, sr, ids):
    """Rebuild from h_i each round, so omitted or narrowed proposals leave no residue."""
    folder, dest, live, old = _context(root, sr)
    receipt = sr / "applied_proposals.json"
    if receipt.exists():
        audit(root, sr)
    elif old != live:
        raise ValueError("unrecorded stage edits")
    updated, records = _compile(folder, live, ids)
    for target in sorted(old.keys() | updated.keys()):
        if updated.get(target) == old.get(target):
            continue
        path = dest / target
        if target in updated:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(updated[target])
        else:
            path.unlink()
    receipt.write_text(json.dumps(records, indent=2))
    return {"applied": audit(root, sr), "diff": stage.diff_stage(root, str(sr))}


def review_edits(root, sr):
    """Private inputs for the source review. Never copy rationale or edits into a report."""
    records = audit(root, sr)
    folder = root / "configs" / stage._read_manifest(sr)["dataset"] / "evolve" / "proposals"
    result = []
    for record in records:
        name = record["proposal"]
        raw = (folder / name / "edit.json").read_bytes()
        if hashlib.sha256(raw).hexdigest() != record["sha256"]:
            raise ValueError("proposal changed during review")
        edit = json.loads(raw)
        result.append(dict(proposal=name, target=edit["target"], after=edit["after"]))
    return result
