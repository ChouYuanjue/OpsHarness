# Copyright (c) 2026 ByteDance Ltd. and/or its affiliates
# SPDX-License-Identifier: MIT

"""Stage environment lifecycle: create → modify → diff → promote → rounds → destroy."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from evolve import stage, verification  # noqa: E402

DS = "MiniDS"


@pytest.fixture()
def source_root(tmp_path):
    root = tmp_path / "harness"
    (root / "configs" / DS / "knowledge" / "L1").mkdir(parents=True)
    (root / "configs" / DS / "knowledge" / "L2").mkdir(parents=True)
    (root / "configs" / DS / "evolve").mkdir(parents=True)
    (root / "skills" / "diagnose").mkdir(parents=True)
    (root / "hooks").mkdir()
    (root / ".claude-plugin").mkdir()
    (root / "tools").mkdir()

    (root / "AGENTS.md").write_text("# agents\n")
    (root / "configs" / DS / "knowledge" / "L1" / "system.md").write_text("fact A\n")
    (root / "configs" / DS / "knowledge" / "L2" / "rules.md").write_text("| r1 |\n")
    (root / "configs" / DS / "knowledge" / "L2" / "stale.md").write_text("old\n")
    (root / "configs" / DS / "evolve" / "test_batch.json").write_text(
        json.dumps({"dataset": DS, "cases": [
            {"case_id": f"t{i}", "truth": "SECRET",
             "baseline": {"accuracy": "correct"}} for i in range(3)]}))
    (root / "skills" / "diagnose" / "SKILL.md").write_text("workflow\n")
    (root / "hooks" / "hooks.json").write_text("{}")
    (root / ".claude-plugin" / "plugin.json").write_text('{"name": "ops-harness"}')
    (root / "tools" / "_active.json").write_text(json.dumps({"dataset_name": DS}))
    return root


def test_create_copies_harness_but_not_evolve_state(source_root):
    info = stage.create_stage(source_root, DS)
    sr = Path(info["stage_root"])

    assert (sr / ".claude-plugin" / "plugin.json").exists()       # valid plugin root
    assert (sr / "hooks" / "hooks.json").exists()                 # guard ships along
    assert (sr / "skills" / "diagnose" / "SKILL.md").exists()
    assert (sr / "configs" / DS / "knowledge" / "L1" / "system.md").exists()
    assert json.loads((sr / "tools" / "_active.json").read_text())["dataset_name"] == DS
    # the leak check: no testbed truths / proposals inside the sandbox
    assert not (sr / "configs" / DS / "evolve").exists()
    assert info["status"] == "staged" and info["rounds"] == {"evolver": 0, "verifier": 0}


def test_diff_and_rejection_without_verified_replays(source_root):
    info = stage.create_stage(source_root, DS)
    sr = Path(info["stage_root"])
    k = sr / "configs" / DS / "knowledge"

    (k / "L1" / "system.md").write_text("fact A (corrected)\n")    # modified
    (k / "L2" / "operations").mkdir()
    (k / "L2" / "operations" / "new_op.md").write_text("op\n")     # added
    (k / "L2" / "stale.md").unlink()                                # deleted

    d = stage.diff_stage(source_root, info["stage_id"])
    assert d["modified"] == ["L1/system.md"]
    assert d["added"] == ["L2/operations/new_op.md"]
    assert d["deleted"] == ["L2/stale.md"]
    assert not d["live_changed_since_stage"]

    with pytest.raises(ValueError, match="missing replay evidence"):
        stage.promote_stage(source_root, info["stage_id"])
    live_k = source_root / "configs" / DS / "knowledge"
    assert (live_k / "L1" / "system.md").read_text() == "fact A\n"
    assert not (live_k / "L2" / "operations" / "new_op.md").exists()
    assert (live_k / "L2" / "stale.md").exists()
    assert json.loads((sr / "stage.json").read_text())["status"] == "staged"


def test_promote_refuses_when_live_moved_underneath(source_root):
    info = stage.create_stage(source_root, DS)
    (source_root / "configs" / DS / "knowledge" / "L1" / "system.md").write_text(
        "changed by someone else\n")
    with pytest.raises(RuntimeError, match="re-stage"):
        stage.promote_stage(source_root, info["stage_id"])


def test_rounds_and_retry_limits(source_root):
    info = stage.create_stage(source_root, DS,
                              limits={"max_evolver_rounds": 2,
                                      "max_verifier_rounds": 1})
    sid = info["stage_id"]
    assert stage.bump_round(source_root, sid, "evolver")["exhausted"] is False
    assert stage.bump_round(source_root, sid, "evolver")["exhausted"] is False
    assert stage.bump_round(source_root, sid, "evolver")["exhausted"] is True
    assert stage.bump_round(source_root, sid, "verifier")["exhausted"] is False
    assert stage.bump_round(source_root, sid, "verifier")["exhausted"] is True
    with pytest.raises(ValueError):
        stage.bump_round(source_root, sid, "judge")


def test_list_show_destroy(source_root):
    info = stage.create_stage(source_root, DS)
    assert [s["stage_id"] for s in stage.list_stages(source_root)] == [info["stage_id"]]
    stage.destroy_stage(source_root, info["stage_id"])
    assert stage.list_stages(source_root) == []
    with pytest.raises(FileNotFoundError):
        stage.resolve_stage(source_root, info["stage_id"])


def test_fingerprint_tracks_knowledge_only(source_root):
    fp0 = stage.knowledge_fingerprint(source_root, DS)
    (source_root / "AGENTS.md").write_text("# agents v2\n")         # not knowledge
    assert stage.knowledge_fingerprint(source_root, DS) == fp0
    (source_root / "configs" / DS / "knowledge" / "L2" / "rules.md").write_text("| r2 |\n")
    assert stage.knowledge_fingerprint(source_root, DS) != fp0


def test_promote_refuses_vacuous_testbed(source_root):
    # A testbed with no baselined cases makes non_regression vacuously true —
    # promotion must be blocked until the verifier bootstraps it.
    (source_root / "configs" / DS / "evolve" / "test_batch.json").write_text(
        json.dumps({"dataset": DS, "cases": [{"truth": "SECRET"}]}))
    info = stage.create_stage(source_root, DS)
    sr = Path(info["stage_root"])
    (sr / "configs" / DS / "knowledge" / "L2" / "rules.md").write_text("| r1 | new |\n")
    with pytest.raises(ValueError, match="requires an id and a truth-free task"):
        verification._bed(source_root, DS)
    with pytest.raises(ValueError, match="missing replay evidence"):
        stage.promote_stage(source_root, info["stage_id"])


def test_destroy_snapshots_run_costs(source_root):
    info = stage.create_stage(source_root, DS)
    sr = Path(info["stage_root"])
    runs = sr / ".runs" / "evolver-r1"
    runs.mkdir(parents=True)
    (runs / "c1.json").write_text(json.dumps(
        {"case_id": "c1", "session_id": "s1", "total_cost_usd": 1.5,
         "duration_ms": 60000}))
    out = stage.destroy_stage(source_root, info["stage_id"])
    assert out["runs_cost_recorded"] == 1
    hist = json.loads((source_root / "configs" / DS / "evolve"
                       / "stage_run_costs.json").read_text())
    assert hist[-1]["total_cost_usd"] == 1.5 and hist[-1]["n_runs"] == 1


def test_promote_env_override_cannot_bypass_floor(source_root, monkeypatch):
    # An evolve session must NOT be able to set OPSHARNESS_MIN_TESTBED=0 to bypass
    # the empty-testbed block.
    (source_root / "configs" / DS / "evolve" / "test_batch.json").write_text(
        json.dumps({"dataset": DS, "cases": []}))  # empty testbed
    monkeypatch.setenv("OPSHARNESS_MIN_TESTBED", "0")
    info = stage.create_stage(source_root, DS)
    sr = Path(info["stage_root"])
    (sr / "configs" / DS / "knowledge" / "L2" / "rules.md").write_text("| r1 | new |\n")
    with pytest.raises(ValueError, match="not enough resolved incidents"):
        verification._bed(source_root, DS)
    with pytest.raises(ValueError, match="missing replay evidence"):
        stage.promote_stage(source_root, info["stage_id"])
