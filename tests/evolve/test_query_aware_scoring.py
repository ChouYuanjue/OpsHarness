# Copyright (c) 2026 ByteDance Ltd. and/or its affiliates
# SPDX-License-Identifier: MIT

"""Query-aware scoring: only the axes a query actually asks (non-null GT fields) score.

OpenRCA queries ask for different field subsets (telecom reason-only, bank time-only,
market component+reason). The standardized scorer counts ``TotalPoints`` from the GT's
non-empty scoring fields, so a correct reason-only answer is fully ``Correct`` (it has no
component truth to miss), and a GT with no scoring fields is ``invalid_gt``.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from evolve import score  # noqa: E402


def _answer(component="", reason="", time=""):
    import json
    obj = {"1": {"root cause occurrence datetime": time,
                 "root cause component": component, "root cause reason": reason}}
    return "```json\n" + json.dumps(obj) + "\n```"


def test_reason_only_correct_is_full_correct():
    sc = score.score_text(_answer(component="docker_003", reason="CPU fault"),
                          [{"root cause component": None, "root cause reason": "CPU fault"}],
                          "openrca-telecom-telemetry")
    assert sc["TotalPoints"] == 1 and sc["Correct"] is True


def test_component_plus_reason_partial_when_only_reason_hits():
    sc = score.score_text(_answer(component="wrongsvc", reason="container memory load"),
                          [{"root cause component": "rightsvc",
                            "root cause reason": "container memory load"}],
                          "openrca-market")
    assert sc["Partial"] is True and sc["Correct"] is False
    assert sc["MatchedPoints"] == 1 and sc["TotalPoints"] == 2


def test_component_plus_reason_correct_when_both_hit():
    sc = score.score_text(_answer(component="rightsvc", reason="container memory load"),
                          [{"root cause component": "rightsvc",
                            "root cause reason": "container memory load"}],
                          "openrca-market")
    assert sc["Correct"] is True


def test_time_only_within_tolerance():
    sc = score.score_text(_answer(time="2021-03-04 14:57:30"),
                          [{"root cause occurrence datetime": "2021-03-04 14:57:00",
                            "root cause component": None, "root cause reason": None}],
                          "openrca-bank-telemetry", time_tolerance_minutes=1)
    assert sc["TotalPoints"] == 1 and sc["Correct"] is True


def test_no_scoring_fields_is_invalid_gt():
    sc = score.score_text(_answer(component="x"),
                          [{"root cause component": None, "root cause reason": None,
                            "root cause occurrence datetime": None}],
                          "openrca-market")
    assert sc["status"] == "invalid_gt" and sc["Correct"] is False
