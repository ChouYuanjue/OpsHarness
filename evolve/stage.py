# Copyright (c) 2026 ByteDance Ltd. and/or its affiliates
# SPDX-License-Identifier: MIT

"""Stage environments — isolated sandboxes where an *evolved harness* is built and tested.

The evolve loop must never test proposals on the live harness. A **stage environment**
is a self-contained copy of the harness under ``.stage/<stage_id>/`` (gitignored):
shared code + skills + agents + hooks + the active dataset's configs — **minus**
``configs/<DS>/evolve/`` state, so no verification bed B truth or proposal text can leak into a
staged diagnosis. The copy is a valid plugin root: ``claude --plugin-dir <stage_root>``
runs the evolved harness directly, with the ground-truth guard hook intact.

Lifecycle (driven by the evolver / verifier roles, see ``skills/evolve/SKILL.md``):

    create   → pristine copy of the live harness (stage.json manifest, rounds=0)
    (apply)  → /ops-harness:apply writes proposals into the stage's knowledge tree
    run      → headless ``/ops-harness:diagnose`` per test case, in parallel, inside
               the stage (each run is a normal, ground-truth-blind session whose
               rollout observability can rebuild and evaluate can label)
    diff     → what the stage changed vs the live knowledge tree
    bump     → count an evolver / verifier round against the stage's retry limits
    promote  → after the verifier gate passes: back up + sync the stage's knowledge
               tree onto the live harness (the only path by which evolve output
               reaches the live harness)
    destroy  → remove the stage

Pure mechanics — every judgement (what to propose, whether a gate passes, what to
write in the ledger) stays with the agent roles.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

STAGE_DIRNAME = ".stage"
MANIFEST = "stage.json"
DEFAULT_LIMITS = {"max_evolver_rounds": 3, "max_verifier_rounds": 3}

# Transient API failures worth waiting out + retrying (a fresh diagnosis session)
# instead of recording the staged case as a hard failure — the 500 "Internal server
# error" is the common one; overloaded/503/529/network blips are the same class.
# Rate/usage limits need a longer cooldown. Matched case-insensitively against the
# headless session's stderr/stdout/result. Tunable via OPSHARNESS_HEADLESS_* env.
_TRANSIENT_MARKERS = (
    "internal server error", "api error: 5", "500 internal", "502 bad", "503 service",
    "504 gateway", "overloaded", "overloaded_error", "service unavailable",
    "bad gateway", "gateway timeout", "econnreset", "connection reset",
    "connection error", "socket hang up", "fetch failed", "network error", "etimedout",
)
_LIMIT_MARKERS = ("rate limit", "rate_limit", "usage limit", "usage_limit",
                  "too many requests", "quota")

# Stderr also contains timestamps, load averages and token counts. Bare digit
# substrings in those values are not rate limits or service overloads.
_HTTP_STATUS = re.compile(
    r"""(?:^\s*|\b(?:http(?:/\d+(?:\.\d+)?)?|status(?:[ _-]code)?|error|code)\b["']?\s*[:=]?\s*["']?)"""
    r"(429|529)\b(?!\.\d)", re.MULTILINE,
)


def _classify_failure(text: str):
    low = (text or "").lower()
    codes = _HTTP_STATUS.findall(low)
    if "429" in codes or any(m in low for m in _LIMIT_MARKERS):
        return "limit"
    if "529" in codes or any(m in low for m in _TRANSIENT_MARKERS):
        return "transient"
    return None

# Top-level harness pieces a stage needs to run as a plugin root. configs/<DS> is
# handled separately (evolve/ state is excluded); everything else is copied as-is.
_COPY_FILES = ("AGENTS.md", "CLAUDE.md", "pyproject.toml", "evaluation/public_verdict.py")
_COPY_DIRS = (".claude-plugin", ".codex-plugin", ".codex", ".agents", "agents",
              "hooks", "skills", "tools", "evolve", "observability", "scripts")
_IGNORE = shutil.ignore_patterns(
    "__pycache__", "*.pyc", ".DS_Store", "output", ".pytest_cache")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _read_manifest(stage_root: Path) -> dict:
    p = Path(stage_root) / MANIFEST
    if not p.exists():
        raise FileNotFoundError(f"not a stage environment (no {MANIFEST}): {stage_root}")
    return json.loads(p.read_text())


def _write_manifest(stage_root: Path, manifest: dict) -> None:
    temp = Path(stage_root) / (MANIFEST + ".tmp")
    temp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(Path(stage_root) / MANIFEST)


def resolve_stage(source_root: str | Path, stage: str) -> Path:
    """Accept a stage id or a path; return the stage root containing stage.json."""
    cand = Path(stage).expanduser()
    if (cand / MANIFEST).exists():
        return cand.resolve()
    cand = Path(source_root) / STAGE_DIRNAME / stage
    if (cand / MANIFEST).exists():
        return cand.resolve()
    raise FileNotFoundError(f"no stage environment {stage!r} (looked in {cand.parent})")


def knowledge_fingerprint(root: str | Path, dataset: str) -> str:
    """Stable hash of a harness's knowledge tree — detects stale baselines."""
    kdir = Path(root) / "configs" / dataset / "knowledge"
    h = hashlib.sha256()
    if kdir.is_dir():
        for f in sorted(p for p in kdir.rglob("*") if p.is_file()):
            h.update(str(f.relative_to(kdir)).encode())
            h.update(f.read_bytes())
    return h.hexdigest()[:12]


# --------------------------------------------------------------------------- #
# create / list / destroy
# --------------------------------------------------------------------------- #
def copy_harness(source_root: Path, stage_root: Path, dataset: str) -> None:
    """Copy only harness inputs and active dataset, excluding stage reports."""
    for name in _COPY_FILES:
        src = source_root / name
        if src.exists():
            (stage_root / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, stage_root / name)
    for name in _COPY_DIRS:
        src = source_root / name
        if src.is_dir():
            shutil.copytree(src, stage_root / name, symlinks=True, ignore=_IGNORE)

    # The active dataset's configs, EXCLUDING evolve/ state (verification bed B truths,
    # proposals, ledger) — a staged diagnosis must stay ground-truth-blind.
    ds_src = source_root / "configs" / dataset
    if ds_src.is_dir():
        shutil.copytree(ds_src, stage_root / "configs" / dataset, symlinks=True,
                        ignore=shutil.ignore_patterns(
                            "evolve", "__pycache__", "*.pyc", ".DS_Store"))


def create_stage(source_root: str | Path, dataset: str,
                 limits: dict | None = None) -> dict:
    source_root = Path(source_root).resolve()
    stage_id = f"{dataset}-{datetime.now(timezone.utc):%Y%m%d-%H%M%S}"
    stage_root = source_root / STAGE_DIRNAME / stage_id
    if stage_root.exists():
        raise ValueError(f"stage already exists: {stage_root}")
    stage_root.mkdir(parents=True)

    copy_harness(source_root, stage_root, dataset)

    # The stage must know its active dataset even though _active.json is local state.
    active = stage_root / "tools" / "_active.json"
    active.parent.mkdir(parents=True, exist_ok=True)
    active.write_text(json.dumps({"dataset_name": dataset}, indent=2),
                      encoding="utf-8")

    manifest = {
        "stage_id": stage_id,
        "dataset": dataset,
        "created_at": _now(),
        "source_root": str(source_root),
        "status": "staged",          # staged → verifying → promoted | rejected
        "rounds": {"evolver": 0, "verifier": 0},
        "limits": {**DEFAULT_LIMITS, **(limits or {})},
        "base_fingerprint": knowledge_fingerprint(source_root, dataset),
        "history": [],
    }
    _write_manifest(stage_root, manifest)
    return {"stage_id": stage_id, "stage_root": str(stage_root), **manifest}


def list_stages(source_root: str | Path) -> list[dict]:
    base = Path(source_root) / STAGE_DIRNAME
    out = []
    if base.is_dir():
        for d in sorted(base.iterdir()):
            if (d / MANIFEST).exists():
                m = _read_manifest(d)
                out.append({"stage_id": m.get("stage_id", d.name),
                            "stage_root": str(d), "status": m.get("status"),
                            "dataset": m.get("dataset"), "rounds": m.get("rounds"),
                            "created_at": m.get("created_at")})
    return out


def destroy_stage(source_root: str | Path, stage: str) -> dict:
    stage_root = resolve_stage(source_root, stage)
    # Preserve the cost trail before the tree vanishes: nested stage-run diagnoses
    # are separate headless processes whose spend is recorded only in .runs/.
    runs = []
    dataset = None
    try:
        dataset = _read_manifest(stage_root).get("dataset")
    except (OSError, json.JSONDecodeError):
        pass
    for f in stage_root.glob(".runs/*/*.json"):
        try:
            d = json.loads(f.read_text())
        except (OSError, json.JSONDecodeError):
            continue
        if d.get("session_id") or d.get("total_cost_usd") is not None:
            runs.append({"tag": f.parent.name, "case_id": d.get("case_id"),
                         "session_id": d.get("session_id"),
                         "total_cost_usd": d.get("total_cost_usd"),
                         "duration_ms": d.get("duration_ms")})
    if dataset and runs:
        out = (Path(source_root).resolve() / "configs" / dataset / "evolve"
               / "stage_run_costs.json")
        try:
            hist = json.loads(out.read_text()) if out.exists() else []
        except (OSError, json.JSONDecodeError):
            hist = []
        hist.append({"stage_id": stage_root.name, "destroyed_at": _now(),
                     "n_runs": len(runs),
                     "total_cost_usd": round(sum(r.get("total_cost_usd") or 0
                                                 for r in runs), 2),
                     "runs": runs})
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(hist, ensure_ascii=False, indent=2),
                       encoding="utf-8")
    # Archive the evaluation DETAIL durably before the tree vanishes — the per-case
    # self-test + verify diagnoses (.runs/, each with the answer + session_id + cost) and
    # the agent-written gate reports/aggregates (verify_report_r*.md, *_gate_*.json,
    # applied_proposals.json, stage.json, promotion.json) at the stage root. Lives under
    # configs/<DS>/evolve/stage_archive/<stage_id>/ (excluded from future stage copies, so
    # no bloat/leak) so a destroyed stage stays fully reviewable.
    archived_to = None
    if dataset:
        archive_dir = (Path(source_root).resolve() / "configs" / dataset / "evolve"
                       / "stage_archive" / stage_root.name)
        try:
            archive_dir.mkdir(parents=True, exist_ok=True)
            runs_src = stage_root / ".runs"
            if runs_src.is_dir():
                shutil.copytree(runs_src, archive_dir / ".runs", dirs_exist_ok=True)
            for f in list(stage_root.glob("*.md")) + list(stage_root.glob("*.json")):
                if f.is_file():
                    shutil.copy2(f, archive_dir / f.name)
            archived_to = str(archive_dir)
        except OSError:
            pass
    shutil.rmtree(stage_root)
    return {"destroyed": str(stage_root), "runs_cost_recorded": len(runs),
            "archived_to": archived_to}


# --------------------------------------------------------------------------- #
# diff / promote
# --------------------------------------------------------------------------- #
def _knowledge_files(root: Path, dataset: str) -> dict[str, str]:
    kdir = root / "configs" / dataset / "knowledge"
    files = {}
    if kdir.is_dir():
        for f in kdir.rglob("*"):
            if f.is_file():
                files[str(f.relative_to(kdir))] = hashlib.sha256(
                    f.read_bytes()).hexdigest()
    return files


def diff_stage(source_root: str | Path, stage: str) -> dict:
    """What the stage's knowledge tree changed relative to the live harness."""
    source_root = Path(source_root).resolve()
    stage_root = resolve_stage(source_root, stage)
    m = _read_manifest(stage_root)
    live = _knowledge_files(source_root, m["dataset"])
    staged = _knowledge_files(stage_root, m["dataset"])
    added = sorted(set(staged) - set(live))
    deleted = sorted(set(live) - set(staged))
    modified = sorted(k for k in set(live) & set(staged) if live[k] != staged[k])
    return {"stage_id": m["stage_id"], "stage_root": str(stage_root),
            "knowledge_dir": f"configs/{m['dataset']}/knowledge",
            "added": added, "modified": modified, "deleted": deleted,
            "n_unchanged": len(set(live) & set(staged)) - len(modified),
            "live_fingerprint": knowledge_fingerprint(source_root, m["dataset"]),
            "base_fingerprint": m.get("base_fingerprint"),
            "live_changed_since_stage":
                knowledge_fingerprint(source_root, m["dataset"]) != m.get("base_fingerprint")}


def promote_stage(source_root: str | Path, stage: str) -> dict:
    """Sync the stage's knowledge tree onto the live harness (with backups).

    The verifier calls this ONLY after its gate passes. Backups of every replaced
    or deleted live file go to configs/<DS>/evolve/applied/<stamp>/_backup_originals/
    so the promotion is reversible.
    """
    source_root = Path(source_root).resolve()
    stage_root = resolve_stage(source_root, stage)
    m = _read_manifest(stage_root)
    d = diff_stage(source_root, stage)
    if d["live_changed_since_stage"]:
        raise RuntimeError(
            "live knowledge changed since this stage was created "
            f"(base {d['base_fingerprint']} vs live {d['live_fingerprint']}); "
            "re-stage and re-verify before promoting")

    ds = m["dataset"]

    from evolve import verification
    verdict = verification.authorize(source_root, stage_root)

    live_k = source_root / "configs" / ds / "knowledge"
    stage_k = stage_root / "configs" / ds / "knowledge"
    stamp = f"{datetime.now(timezone.utc):%Y-%m-%d}_{m['stage_id']}"
    backup = source_root / "configs" / ds / "evolve" / "applied" / stamp / "_backup_originals"

    # Prepare a complete replacement on the same filesystem. Keep the original
    # tree for recovery, including in case a later receipt write fails.
    from tempfile import TemporaryDirectory
    backup.parent.mkdir(parents=True, exist_ok=True)
    if backup.exists():
        raise ValueError("existing promotion backup, review before retrying")
    m["status"] = "promoted"
    m["history"].append({"at": _now(), "event": "promoted",
                         "applied_dir": str(backup.parent),
                         "added": d["added"], "modified": d["modified"],
                         "deleted": d["deleted"]})
    record = {"stage_id": m["stage_id"], "promoted_at": _now(),
              "applied_dir": str(backup.parent),
              "exploratory_ungated": False, "verification": verdict,
              "added": d["added"], "modified": d["modified"], "deleted": d["deleted"],
              "new_live_fingerprint": knowledge_fingerprint(stage_root, ds)}
    receipt = backup.parent / "promotion.json"
    with TemporaryDirectory(dir=backup.parent) as tmp:
        candidate = Path(tmp) / "knowledge"
        shutil.copytree(stage_k, candidate)
        prepared = Path(tmp) / "promotion.json"
        prepared.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        if knowledge_fingerprint(source_root, ds) != m["base_fingerprint"]:
            raise ValueError("live knowledge changed during publication")
        live_k.rename(backup)
        try:
            candidate.rename(live_k)
            prepared.rename(receipt)
            _write_manifest(stage_root, m)
        except BaseException:
            if receipt.exists():
                receipt.rename(prepared)
            if live_k.exists():
                live_k.rename(candidate)
            backup.rename(live_k)
            raise
    return record


# --------------------------------------------------------------------------- #
# rounds / status
# --------------------------------------------------------------------------- #
def bump_round(source_root: str | Path, stage: str, role: str) -> dict:
    if role not in ("evolver", "verifier"):
        raise ValueError("role must be 'evolver' or 'verifier'")
    stage_root = resolve_stage(source_root, stage)
    m = _read_manifest(stage_root)
    m["rounds"][role] += 1
    limit = m["limits"][f"max_{role}_rounds"]
    _write_manifest(stage_root, m)
    return {"stage_id": m["stage_id"], "role": role, "rounds": m["rounds"],
            "limits": m["limits"], "exhausted": m["rounds"][role] > limit}


def set_status(source_root: str | Path, stage: str, status: str,
               note: str | None = None) -> dict:
    stage_root = resolve_stage(source_root, stage)
    m = _read_manifest(stage_root)
    m["status"] = status
    m["history"].append({"at": _now(), "event": status, "note": note})
    _write_manifest(stage_root, m)
    return {"stage_id": m["stage_id"], "status": status}


# --------------------------------------------------------------------------- #
# headless test runs inside the stage
# --------------------------------------------------------------------------- #
def _strip_nested_env(extra: dict | None = None) -> dict:
    """Environment for a nested headless agent — drop the parent session's vars."""
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("CLAUDE_CODE", "CLAUDECODE"))}
    if extra:
        env.update(extra)
    return env


def _run_one_case(stage_root: Path, case: dict, runs_dir: Path, timeout: int,
                  model: str | None, agent_cli: str, extra_args: list[str],
                  dataset: str | None = None, effort: str | None = None) -> dict:
    # Inject the dataset's answer-format hints (rank "1".."5" schema + reason vocab) so the
    # staged diagnosis emits a standardized, scorable answer — identical to how the
    # framework's runners build the prompt. Task stays truth-free.
    from evolve import measurement, prompting
    if dataset:
        prompt = prompting.build_diagnose_prompt(stage_root, dataset, case["task"])
    else:
        prompt = '/ops-harness:diagnose "{}"'.format(case["task"].replace('"', "'"))
    case_env = {"OPSHARNESS_DATASET": dataset} if dataset else None
    if agent_cli == "codex":
        cmd = [os.environ.get("OPSHARNESS_CODEX", "codex"), "exec", "--cd", str(stage_root),
               "--skip-git-repo-check", "--json", "--disable", "memories",
               "--disable", "multi_agent", "--sandbox", "read-only"]
        if model:
            cmd += ["--model", model]
        if effort:
            cmd += ["-c", "model_reasoning_effort=" + json.dumps(effort)]
        prompt = prompt.replace("/ops-harness:", "$")
    else:
        cmd = ["claude", "-p",
               "--plugin-dir", str(stage_root),
               "--permission-mode", "bypassPermissions",
               "--output-format", "json"]
        if model:
            cmd += ["--model", model]
        if effort:  # reasoning effort: low|medium|high|xhigh|max
            cmd += ["--effort", effort]
    cmd += extra_args
    cmd.append(prompt)

    def _attempt() -> tuple[dict, str | None]:
        """One headless diagnosis → (record, failure_kind). kind is 'transient',
        'limit', or None (ok / non-retryable)."""
        started = _now()
        tic = time.monotonic()
        try:
            res = subprocess.run(cmd, cwd=stage_root, env=_strip_nested_env(case_env),
                                 capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            return ({"case_id": case["case_id"], "task": case["task"], "cmd": cmd,
                     "started_at": started, "finished_at": _now(),
                     "returncode": None, "error": f"timeout after {timeout}s"}, None)
        out = {"case_id": case["case_id"], "task": case["task"], "cmd": cmd,
               "started_at": started, "finished_at": _now(),
               "returncode": res.returncode, "stderr_tail": res.stderr[-2000:]}
        if res.returncode and res.stderr.rstrip().endswith("RuntimeError: Low disk space"):
            out.update(is_error=True, error_kind="low_disk")
            return out, None
        if agent_cli == "claude":
            try:
                payload = json.loads(res.stdout)
                out.update({
                    "session_id": payload.get("session_id"),
                    "is_error": payload.get("is_error"),
                    "num_turns": payload.get("num_turns"),
                    "duration_ms": payload.get("duration_ms"),
                    "total_cost_usd": payload.get("total_cost_usd"),
                    "usage": payload.get("usage"),
                    "result_tail": (payload.get("result") or "")[-4000:],
                })
                ok = not payload.get("is_error") and res.returncode == 0
                if ok:
                    answer = payload.get("result") or ""
                    traj = measurement._trajectory(
                        "claude", case["task"], model, payload.get("duration_ms"),
                        payload.get("session_id"), payload.get("usage"), answer,
                        [{"kind": "text", "text": answer}])
                    measurement.save_trajectory(runs_dir, case, traj)
                kind = None if ok else _classify_failure(
                    (payload.get("result") or "") + res.stderr)
            except (ValueError, TypeError):
                out["is_error"] = True
                out["stdout_tail"] = res.stdout[-4000:]
                kind = _classify_failure(res.stderr + res.stdout)
        else:
            try:
                if res.returncode:
                    raise ValueError("Codex failed")
                traj = measurement.codex_trajectory(
                    (json.loads(s) for s in res.stdout.splitlines() if s.strip()),
                    case["task"], model, round((time.monotonic() - tic) * 1000))
                measurement.save_trajectory(runs_dir, case, traj)
                out.update(session_id=traj["session_id"], duration_ms=traj["duration_ms"],
                           is_error=False, usage=measurement.checked_usage(traj["stats"]),
                           result_tail=traj["final_text"][-4000:])
                kind = None
            except (KeyError, ValueError, TypeError) as exc:
                out.update(is_error=True, error=str(exc))
                if res.returncode and measurement.routing_session(res.stdout.splitlines()):
                    # Retain even the last failed attempt. Keep verifier events inside its wave.
                    incomplete = runs_dir / "incomplete"
                    incomplete.mkdir(exist_ok=True, mode=0o700)
                    archive = incomplete / f"routing-{uuid4().hex}.jsonl"
                    archive.write_text(res.stdout, encoding="utf-8")
                    out.update(error_kind="routing", routing_archive=archive.name)
                    return out, "routing"
                kind = _classify_failure(res.stderr + res.stdout[-2000:])
        return out, kind

    max_retries = int(os.environ.get("OPSHARNESS_HEADLESS_RETRIES", "5"))
    base = float(os.environ.get("OPSHARNESS_HEADLESS_BACKOFF_BASE", "20"))
    cap = float(os.environ.get("OPSHARNESS_HEADLESS_BACKOFF_CAP", "300"))
    limit_wait = float(os.environ.get("OPSHARNESS_HEADLESS_LIMIT_WAIT", "900"))
    out = None
    for attempt in range(1, max_retries + 2):
        out, kind = _attempt()
        if kind not in ("transient", "limit", "routing") or attempt >= max_retries + 1:
            if attempt > 1 and not out.get("is_error") and out.get("returncode") == 0:
                out["recovered_after_retries"] = attempt - 1
            break
        wait = limit_wait if kind == "limit" else min(cap, base * (2 ** (attempt - 1)))
        if kind != "routing":
            print(f"  [stage._run_one_case {case['case_id']}] {kind} API failure "
                  f"(attempt {attempt}); waiting {int(wait)}s then retrying",
                  file=sys.stderr, flush=True)
        time.sleep(wait)

    (runs_dir / f"{case['case_id']}.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    return out


def run_cases(source_root: str | Path, stage: str, cases: list[dict], *,
              tag: str, parallel: int = 1, timeout: int = 2400,
              model: str | None = None, agent_cli: str = "claude",
              extra_args: list[str] | None = None,
              effort: str | None = None) -> dict:
    """Run ``/ops-harness:diagnose`` headlessly inside the stage, one process per
    case, in parallel. Each run is a fresh, ground-truth-blind session whose rollout
    lands under the stage cwd's project dir — reconstruct + label it afterwards with
    ``run.py materialise --project <stage_root> --session-id <sid>`` and ``label``.

    ``cases``: [{"case_id": ..., "task": "<time range, symptom description>"}].
    The task string is passed to diagnose verbatim — it must NEVER contain the truth.

    Model resolution: explicit ``model`` arg, else the ``OPSHARNESS_STAGE_MODEL``
    environment variable. Stage measurements are compared against baselines, so they
    must run on the same model as the baseline pipeline — an unpinned model silently
    confounds the gates (and usually costs more).
    """
    model = model or os.environ.get("OPSHARNESS_STAGE_MODEL")
    effort = effort or os.environ.get("OPSHARNESS_STAGE_EFFORT")
    stage_root = resolve_stage(source_root, stage)
    dataset = _read_manifest(stage_root).get("dataset")
    runs_dir = stage_root / ".runs" / tag
    runs_dir.mkdir(parents=True, exist_ok=True)
    for i, c in enumerate(cases):
        c.setdefault("case_id", f"case_{i+1:02d}")

    results = []
    with ThreadPoolExecutor(max_workers=max(1, parallel)) as pool:
        futs = {pool.submit(_run_one_case, stage_root, c, runs_dir, timeout,
                            model, agent_cli, list(extra_args or []), dataset,
                            effort): c
                for c in cases}
        for fut in as_completed(futs):
            results.append(fut.result())
    results.sort(key=lambda r: r["case_id"])

    summary = {"stage_root": str(stage_root), "tag": tag, "runs_dir": str(runs_dir),
               "n_cases": len(results),
               "n_failed": sum(1 for r in results
                               if r.get("error") or r.get("is_error")
                               or (r.get("returncode") not in (0, None))),
               "results": results}
    (runs_dir / "_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary
