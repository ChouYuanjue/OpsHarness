# Copyright (c) 2026 ByteDance Ltd. and/or its affiliates
# SPDX-License-Identifier: MIT

"""label.json carries the FULL incident truth for mining, while the score stays
query-aware. A reason-only query: the score grades only reason (component truth is null),
but ``full_truth`` still records the true component so evolve can mine localization.
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from evolve import run as evrun  # noqa: E402

# Standardized final answer (rank-keyed JSON) — what diagnose now emits.
REPORT = ("## RCA Report\nFinal answer:\n```json\n"
          + json.dumps({"1": {"root cause occurrence datetime": "",
                              "root cause component": "docker_003",
                              "root cause reason": "CPU fault"}})
          + "\n```\n")


def _label_args(traj_path, **over):
    base = dict(trajectory=str(traj_path), component=None, reason=None, rc_time=None,
                root_causes=None, time_tolerance_minutes=None,
                gt_source="test", match_note="ck", correct="yes", notes=None,
                full_truth=None)
    base.update(over)
    return argparse.Namespace(**base)


def _write_traj(tmp_path):
    p = tmp_path / "trajectory_1.json"
    p.write_text(json.dumps({"type": "diagnose", "command_args": "telecom case",
                             "final_text": REPORT}))
    return p


def test_full_truth_stored_score_query_scoped(tmp_path):
    traj = _write_traj(tmp_path)
    ft = {"component": "docker_003", "reason": "CPU fault",
          "rc_time": "2020-04-11 00:05:00", "provenance": "unique"}
    # query asked ONLY reason -> scored GT has reason, no component
    out = evrun.cmd_label(
        _label_args(traj, reason="CPU fault", full_truth=json.dumps(ft)),
        "openrca-telecom-telemetry")
    label = out["label"]
    # full_ground_truth carries the COMPLETE incident as root_causes (all elements)
    ft_root = label["full_ground_truth"]["root_causes"][0]
    assert ft_root["root cause component"] == "docker_003"
    assert ft_root["root cause reason"] == "CPU fault"
    assert label["full_ground_truth"]["provenance"] == "unique"
    # the scored ground truth (query-scoped) must NOT carry a component
    root = label["ground_truth"]["root_causes"][0]
    assert root["root cause component"] is None
    assert root["root cause reason"] == "CPU fault"
    # reason-only scoring: 1 point, and the agent's reason matched -> correct
    assert label["score"]["TotalPoints"] == 1
    assert label["verdict"]["final_correct"] is True


def test_no_full_truth_flag_leaves_label_clean(tmp_path):
    traj = _write_traj(tmp_path)
    out = evrun.cmd_label(_label_args(traj, reason="CPU fault"),
                          "openrca-telecom-telemetry")
    assert out["label"]["full_ground_truth"] is None
    assert "full_truth_error" not in out["label"]


def test_bad_full_truth_json_is_flagged_not_fatal(tmp_path):
    traj = _write_traj(tmp_path)
    out = evrun.cmd_label(_label_args(traj, reason="CPU fault", full_truth="{not json"),
                          "openrca-telecom-telemetry")
    assert out["label"].get("full_truth_error")


def test_multifault_root_causes_arg(tmp_path):
    traj = _write_traj(tmp_path)
    roots = [{"root cause component": "docker_003", "root cause reason": "CPU fault"},
             {"root cause component": "docker_004", "root cause reason": "db close"}]
    out = evrun.cmd_label(
        _label_args(traj, root_causes=json.dumps(roots), correct="auto"),
        "openrca-telecom-telemetry")
    gt = out["label"]["ground_truth"]["root_causes"]
    assert len(gt) == 2 and gt[1]["root cause component"] == "docker_004"
