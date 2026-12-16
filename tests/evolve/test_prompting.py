# Copyright (c) 2026 ByteDance Ltd. and/or its affiliates
# SPDX-License-Identifier: MIT

"""Headless diagnose prompt injection.

To be scorable, a staged/testbench diagnosis must emit the standardized answer, so the
prompt builder injects the dataset's bundled ``answer_format.md`` (reason vocab + rank
"1".."5" JSON schema) plus a dataset-binding note — mirroring the framework's runners.
The task text itself stays truth-free.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from evolve import prompting  # noqa: E402


def _harness_with_answer_format(tmp_path, dataset, body):
    cfg = tmp_path / "configs" / dataset
    cfg.mkdir(parents=True)
    (cfg / "answer_format.md").write_text(body, encoding="utf-8")
    return tmp_path


def test_prompt_injects_answer_format_and_binding(tmp_path):
    body = "## POSSIBLE ROOT CAUSE REASONS\n- container CPU load\n\n## OUTPUT FORMAT\n{\"1\": {}}"
    root = _harness_with_answer_format(tmp_path, "openrca-market", body)
    task = "2022-03-20 10:00 to 10:30, latency spike, 1 failure"
    prompt = prompting.build_diagnose_prompt(root, "openrca-market", task)

    assert prompt.startswith('/ops-harness:diagnose "')
    # the argument is JSON-encoded so multi-line hints survive -p quoting
    argument = json.loads(prompt[len("/ops-harness:diagnose "):])
    assert task in argument
    assert "container CPU load" in argument          # reason vocab injected
    assert "OPSHARNESS_DATASET is authoritative" in argument
    assert "configs/openrca-market/" in argument


def test_prompt_without_bundled_format_still_builds(tmp_path):
    (tmp_path / "configs" / "rcaeval-ob").mkdir(parents=True)
    prompt = prompting.build_diagnose_prompt(tmp_path, "rcaeval-ob", "task only")
    argument = json.loads(prompt[len("/ops-harness:diagnose "):])
    assert "task only" in argument                   # graceful: no hints, still valid
