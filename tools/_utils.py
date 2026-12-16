# Copyright (c) 2026 ByteDance Ltd. and/or its affiliates
# SPDX-License-Identifier: MIT

"""Shared config + loading utilities for OpsHarness.

Tool model
----------
The tools under ``tools/<stage>/<algorithm>/`` are **algorithm idea cards** (a
``README.md`` each) — the diagnosis agent reads a card and implements the algorithm
itself in efficient Python against the dataset schema. There is no ``template.py`` to
import. These helpers provide the surrounding plumbing: resolving the active dataset,
loading its config/schema, and dynamically loading any per-dataset implementation that
happens to be present.

Multi-dataset model
-------------------
Setup writes these per-dataset artifacts under ``configs/<dataset>/``::

    configs/<dataset>/
      dataset_profile.yaml
      _config.json                 # schema bindings + per-tool params
      knowledge/L1/*.md            # domain knowledge

The *active* dataset is selected by ``tools/_active.json`` (``{"dataset_name": ...}``)
or by the ``OPSHARNESS_DATASET`` environment variable (which takes precedence).

:func:`load_tool` loads a per-dataset implementation module by path (from
``configs/<dataset>/tools/<stage>/<algorithm>/adapted/<algorithm>.py``) when one exists, so
datasets never collide. When none exists, the agent implements the idea cards directly —
including its own data loading, guided by the dataset profile / L1 knowledge (there is no
data-access tool).
"""

import importlib.util
import json
import os
import re
import sys
from pathlib import Path

_TOOLS_ROOT = Path(__file__).resolve().parent
_PROJECT_ROOT = _TOOLS_ROOT.parent

if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

# Caches keyed by dataset name so multiple datasets can coexist in one session.
_cached_config: dict[str, dict] = {}
_loaded_tools: dict[str, object] = {}


# --------------------------------------------------------------------------- #
# Active dataset resolution
# --------------------------------------------------------------------------- #
def active_dataset() -> str:
    """Return the name of the currently active dataset.

    Resolution order:
      1. ``OPSHARNESS_DATASET`` environment variable (override).
      2. ``tools/_active.json`` -> ``{"dataset_name": ...}`` (written by setup).
    """
    env = os.environ.get("OPSHARNESS_DATASET")
    if env:
        return env

    active_path = _TOOLS_ROOT / "_active.json"
    if not active_path.exists():
        raise FileNotFoundError(
            "No active dataset selected. Expected tools/_active.json "
            "(or set OPSHARNESS_DATASET). Run the OpsHarness setup skill first."
        )
    with open(active_path) as f:
        name = json.load(f).get("dataset_name")
    if not name:
        raise ValueError("tools/_active.json is missing 'dataset_name'.")
    return name


def dataset_dir(dataset: str | None = None) -> Path:
    """Absolute path to a dataset's artifact directory (``configs/<dataset>``)."""
    return _PROJECT_ROOT / "configs" / (dataset or active_dataset())


def knowledge_dir(dataset: str | None = None) -> Path:
    """Absolute path to a dataset's L1 knowledge directory."""
    return dataset_dir(dataset) / "knowledge" / "L1"


# --------------------------------------------------------------------------- #
# Config loading
# --------------------------------------------------------------------------- #
def _load_tool_config(dataset: str) -> dict:
    config_path = dataset_dir(dataset) / "_config.json"
    if not config_path.exists():
        raise FileNotFoundError(
            f"No tool config at {config_path}. "
            f"Run the OpsHarness setup skill for dataset '{dataset}'."
        )
    with open(config_path) as f:
        return json.load(f)


def _load_profile(dataset: str) -> dict:
    # Lazy import (like pandas below): only profile loading needs yaml, and the
    # evolve/evaluate CLI paths must work on a stdlib-only interpreter.
    import yaml

    profile_path = dataset_dir(dataset) / "dataset_profile.yaml"
    if not profile_path.exists():
        raise FileNotFoundError(
            f"No dataset profile at {profile_path}. "
            f"Run the OpsHarness setup skill for dataset '{dataset}'."
        )
    with open(profile_path) as f:
        return yaml.safe_load(f)


def load_config(dataset: str | None = None) -> dict:
    """Load merged config (dataset profile + tool-specific config) for a dataset.

    Tool config (configs/<dataset>/_config.json) provides:
      - dataset_name: self-describing pointer
      - schema: post-normalization column names tools see
      - tool_parameters: per-tool tuning

    Dataset profile (configs/<dataset>/dataset_profile.yaml) provides:
      - dataset path, time, entities, sources, quality, etc.

    Returns a dict with keys: dataset, schema, time, knowledge,
    tool_parameters — backward-compatible with adapted tool access patterns.
    """
    name = dataset or active_dataset()
    if name in _cached_config:
        return _cached_config[name]

    tool_config = _load_tool_config(name)
    profile = _load_profile(name)

    categories = profile.get("sources", {}).get("metrics", {}).get("categories", {})
    quality = profile.get("quality", {})

    merged = {
        "dataset": profile.get("dataset", {}),
        "schema": tool_config.get("schema", {}),
        "time": profile.get("time", {}),
        "knowledge": {
            "noise_metrics": quality.get("noise_metrics", []),
            "constant_metrics": quality.get("constant_metrics", []),
            "category_mapping": categories,
        },
        "tool_parameters": tool_config.get("tool_parameters", {}),
    }
    _cached_config[name] = merged
    return merged


# --------------------------------------------------------------------------- #
# Dynamic adapted-tool loading
# --------------------------------------------------------------------------- #
def load_tool(stage: str, algorithm: str, dataset: str | None = None):
    """Import a per-dataset implementation module by path and return it.

    Optional path: when an implementation exists at
    ``configs/<dataset>/tools/<stage>/<algorithm>/adapted/<algorithm>.py``, this loads
    it by path (not by a fixed ``tools.*`` module path), so each dataset's code is
    isolated and never clobbers another's. When no such file exists, the agent
    implements the algorithm's idea card directly.

    Example::

        from tools._utils import load_tool
        bocpd = load_tool("anomaly_time_detection", "bocpd")   # if a module exists
        at = bocpd.find_anomaly_time("2020-04-11 00:00 to 00:30",
                                     symptom_metrics=["success_rate"])
    """
    name = dataset or active_dataset()
    key = f"{name}::{stage}::{algorithm}"
    if key in _loaded_tools:
        return _loaded_tools[key]

    script = (
        dataset_dir(name) / "tools" / stage / algorithm / "adapted" / f"{algorithm}.py"
    )
    if not script.exists():
        raise FileNotFoundError(
            f"No adapted tool at {script}. "
            f"Run the OpsHarness setup skill for dataset '{name}'."
        )

    if str(_PROJECT_ROOT) not in sys.path:
        sys.path.insert(0, str(_PROJECT_ROOT))

    mod_name = f"opsharness_adapted.{key}".replace("-", "_").replace("::", ".")
    spec = importlib.util.spec_from_file_location(mod_name, script)
    module = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = module
    spec.loader.exec_module(module)
    _loaded_tools[key] = module
    return module


# --------------------------------------------------------------------------- #
# Shared helpers
# --------------------------------------------------------------------------- #
# Bare clock time with no date, e.g. "00:30" or "00:30:00".
_BARE_TIME_RE = re.compile(r"^\d{1,2}:\d{2}(:\d{2})?$")


def _complete_end_time(start: str, end: str) -> str:
    """Give a date-less end time the start's date (rolling a day forward if needed).

    The documented ``time_range`` convention writes the date once —
    ``"2020-04-11 00:00 to 00:30"`` means 00:00 → 00:30 *that same day*. But a
    bare ``"00:30"`` is parsed by pandas as *today*, which silently stretches the
    window to span the entire dataset (every downstream tool then scans all of
    it). So when the end is a bare clock time, graft the start's date onto it; if
    that lands at or before the start (e.g. ``"23:50 to 00:10"``), roll forward a
    day so the window crosses midnight instead of inverting/collapsing.
    """
    import pandas as pd

    end = end.strip()
    if not _BARE_TIME_RE.match(end):
        return end
    start_dt = pd.to_datetime(start)
    end_dt = pd.to_datetime(f"{start_dt.date()} {end}")
    if end_dt <= start_dt:
        end_dt += pd.Timedelta(days=1)
    return end_dt.strftime("%Y-%m-%d %H:%M:%S")


def parse_time_range(time_range: str) -> tuple[str, str]:
    """Split ``"start to end"`` into ``(start, end)``.

    A date-less end (the documented shorthand, e.g. ``"2020-04-11 00:00 to 00:30"``)
    inherits the start's date via :func:`_complete_end_time`; otherwise pandas
    reads it as *today* and the window balloons to the whole dataset.
    """
    parts = time_range.split(" to ", 1)
    if len(parts) != 2:
        raise ValueError(f"time_range must be 'start to end', got: {time_range}")
    start, end = parts[0].strip(), parts[1].strip()
    return start, _complete_end_time(start, end)


def categorize(metric_name: str, categories: dict) -> str:
    for cat, metrics in categories.items():
        if metric_name in metrics:
            return cat
    lower = metric_name.lower()
    for kw in ["cpu", "mem", "disk", "net", "jvm", "gc"]:
        if kw in lower:
            return kw.upper()
    return "OTHER"
