# Copyright (c) 2026 ByteDance Ltd. and/or its affiliates
# SPDX-License-Identifier: MIT

"""Validate an isolated author's evidence and save one private, unexecuted draft."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory

from evolve import proposals, verification


def schema(refine=False):
    def obj(**fields):
        return {
            "type": "object",
            "properties": fields,
            "required": list(fields),
            "additionalProperties": False,
        }

    def choice(*values):
        return dict(type="string", enum=list(values))

    string = {"type": "string"}
    return obj(
        decision=choice("abstain", "propose"),
        rationale=string,
        references=dict(
            type="array",
            items=obj(
                query=string,
                side=choice("candidate" if refine else "original", "baseline"),
                event=dict(type="integer"),
                role=choice("support", "control"),
            ),
        ),
        edit=obj(
            kind=choice("", *proposals.TARGETS),
            action=choice("", "add", "update", "delete"),
            target=string,
            before=string,
            after=string,
        ),
    )


def check_result(packet, brief, knowledge):
    if (
        not isinstance(packet, dict)
        or not isinstance(packet.get("edit"), dict)
        or not isinstance(packet.get("references"), list)
    ):
        raise ValueError("expected a structured response")
    if not isinstance(packet.get("rationale"), str) or not packet["rationale"].strip():
        raise ValueError("missing rationale")
    if packet.get("decision") not in ("propose", "abstain"):
        raise ValueError("unknown decision")
    groups = {
        r["query"]: r["group"] for r in json.loads((brief / "index.json").read_text())["queries"]
    }
    support = set()
    for ref in packet["references"]:
        if (
            not isinstance(ref, dict)
            or set(ref) != {"query", "role", "event", "side"}
            or ref["role"] not in ("support", "control")
            or type(ref["event"]) is not int
            or not isinstance(ref["query"], str)
        ):
            raise ValueError("invalid tool reference")
        q = ref["query"]
        if (
            q not in groups
            or not re.fullmatch("q[0-9]{4}", q)
            or ref["side"] not in ("baseline", "original", "candidate")
        ):
            raise ValueError("unknown source reference")
        pair = json.loads((brief / (q + ".json")).read_text())
        if ref["side"] not in pair:
            raise ValueError("reference is not part of this source comparison")
        events = pair[ref["side"]]
        found = [e for e in events if e["event"] == ref["event"]]
        if (
            len(found) != 1
            or found[0]["kind"] != "tool_call"
            or found[0]["error"]
            or not str(found[0].get("output") or "").strip()
        ):
            raise ValueError("expected a successful public tool observation")
        if ref["role"] == "support":
            if groups[q] is not None:
                support.add(groups[q])
    if packet["decision"] == "abstain":
        if any(packet["edit"].values()):
            raise ValueError("abstention must not include an edit")
        return dict(decision="abstain", support=len(support))
    if len(support) < 2:
        raise ValueError("insufficient independent support")
    edit = packet["edit"]
    if not isinstance(edit.get("target"), str) or not isinstance(edit.get("after"), str):
        raise ValueError("invalid edit")
    if re.search(r"\bq\d{4}\b", edit["after"], re.I):
        raise ValueError("remove source reference from runtime text")
    text = proposals._tree(knowledge).get(edit["target"], b"").decode()
    proposals._edit(text, edit)
    return dict(decision="propose", support=len(support), kind=edit["kind"], target=edit["target"])


def edit_bytes(edit):
    """Wire representation used by stage draft and exact-match replay reports."""
    return (json.dumps(edit, ensure_ascii=False, indent=2) + "\n").encode()


def draft(root, sr, name, response_path, brief_digest, sources=None):
    """Recheck the source evidence in the host. Leave deployment to stage apply."""
    if not isinstance(name, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", name):
        raise ValueError("use a fresh proposal id")
    if not brief_digest or not response_path:
        raise ValueError("supply --response and --brief-digest from the reviewed packet")
    packet = (
        verification.refinement(root, sr)
        if sources is None
        else verification.review(root, sr, sources, brief=True)
    )
    if packet["digest"] != brief_digest:
        raise ValueError("source evidence changed since the author's decision")
    response = json.loads(Path(response_path).read_text())
    folder, _, _, _ = proposals._context(root, sr)
    verdict = check_result(response, Path(packet["directory"]), folder.parent.parent / "knowledge")
    if verdict["decision"] == "abstain":
        return verdict
    if folder.resolve() != folder.absolute():
        raise ValueError("unexpected linked proposal directory")
    target = folder / name
    if target.exists() or target.is_symlink():
        raise ValueError("proposal id already in use")
    folder.mkdir(parents=True, exist_ok=True)
    private = [f"# {name}", "", response["rationale"], "", f"Source digest {brief_digest}", ""]
    for r in response["references"]:
        private.append(f"- {r['role']} · {r['query']} · {r['side']} · {r['event']}")
    raw = edit_bytes(response["edit"])
    with TemporaryDirectory(dir=folder) as tmp:
        dest = Path(tmp) / "draft"
        dest.mkdir(mode=0o700)
        (dest / "edit.json").write_bytes(raw)
        (dest / "proposal.md").write_text("\n".join(private) + "\n")
        dest.rename(target)
    return dict(verdict, proposal=name, sha256=hashlib.sha256(raw).hexdigest())
