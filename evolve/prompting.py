# Copyright (c) 2026 ByteDance Ltd. and/or its affiliates
# SPDX-License-Identifier: MIT

"""Build the headless ``/ops-harness:diagnose`` prompt for stage runs.

To score a diagnosis with the standardized evaluator, the diagnosis must emit the
standardized final answer (rank keys ``"1".."5"`` of
``{root cause occurrence datetime, root cause component, root cause reason}`` from the
dataset's allowed reason vocabulary).

This module guarantees that by **injecting the dataset's answer-format prompt into the
diagnose argument**: it appends ``configs/<dataset>/answer_format.md`` (a bundled reason
vocabulary + output schema, when present) plus a light dataset-binding note to the task,
so a headless ``stage run`` diagnosis produces a parseable, scorable answer. When no
``answer_format.md`` is bundled it falls back to the diagnose skill's own required output
format. ``evolve/stage.py`` goes through here for every staged diagnosis.
"""

from __future__ import annotations

import json
from pathlib import Path


def answer_format_path(harness_root: str | Path, dataset: str) -> Path:
    return Path(harness_root) / "configs" / dataset / "answer_format.md"


def load_answer_format(harness_root: str | Path, dataset: str) -> str:
    """The bundled answer-format hints for this dataset (reason vocab + JSON schema),
    or "" if none is bundled (then the diagnose skill's default report applies)."""
    p = answer_format_path(harness_root, dataset)
    try:
        return p.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def dataset_binding_note(dataset: str) -> str:
    return "\n".join([
        "OpsHarness dataset binding:",
        f"- Active dataset: {dataset} (OPSHARNESS_DATASET is authoritative).",
        f"- Use only configs/{dataset}/ (profile, _config.json, knowledge) for this run.",
        "- If tools/_active.json names a different dataset, ignore it for this run.",
    ])


def build_diagnose_argument(harness_root: str | Path, dataset: str, task: str) -> str:
    """The text argument passed to ``/ops-harness:diagnose`` — task + dataset binding +
    bundled answer-format hints. Truth never appears here (``task`` is truth-free)."""
    parts = [task.strip(), "", dataset_binding_note(dataset)]
    hints = load_answer_format(harness_root, dataset)
    if hints:
        parts += [
            "",
            "Required final answer (obey this schema exactly; it overrides the prose "
            "report). Return the JSON object with rank keys \"1\"..\"5\":",
            hints,
        ]
        # Read from the selected harness, including when replaying a frozen version.
        guide = Path(harness_root) / "skills" / "diagnose" / "headless.md"
        if guide.is_file():
            parts += ["", guide.read_text(encoding="utf-8").strip()]
    return "\n".join(parts)


def build_diagnose_prompt(harness_root: str | Path, dataset: str, task: str, *,
                          skill: str = "/ops-harness:diagnose") -> str:
    """Full headless prompt string: ``/ops-harness:diagnose "<json-encoded argument>"``.

    The argument is JSON-encoded (like the framework's runners) so multi-line hints
    survive shell/`-p` quoting intact.
    """
    argument = build_diagnose_argument(harness_root, dataset, task)
    return f"{skill} {json.dumps(argument, ensure_ascii=False)}"
