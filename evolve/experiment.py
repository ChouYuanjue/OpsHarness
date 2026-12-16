# Copyright (c) 2026 ByteDance Ltd. and/or its affiliates
# SPDX-License-Identifier: MIT

"""Run an evolver's local measurement over prepared source tables, one query at a time.

Use only inside a read-only author workspace. The host supplies tables/manifest.json
and qNNNN.json.gz tables. This is a convenience for comparing experiments, not a
sandbox. Review the actual command and inputs before using its results as evidence.
"""

from __future__ import annotations

import gzip
import json
import math
import re
from collections import Counter, defaultdict
from pathlib import Path

MARKER = "OPSHARNESS_MEASUREMENTS "


def _check(rows, keys):
    if (
        not isinstance(rows, dict)
        or list(rows) != keys
        or not keys
        or keys != [f"q{i:04}" for i in range(len(keys))]
    ):
        raise ValueError("measure every query in source order")
    fields = None
    for row in rows.values():
        if not isinstance(row, dict) or not row or len(row) > 20:
            raise ValueError("expected a compact measurement dictionary")
        if fields is not None and fields != set(row):
            raise ValueError("use the same fields in every row and null for missing values")
        fields = set(row)
        for key, value in row.items():
            if not isinstance(key, str) or not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]{0,39}", key):
                raise ValueError("expected short measurement names")
            if value is not None and (
                type(value) not in (int, float, bool) or not math.isfinite(value)
            ):
                raise ValueError("expected numbers, booleans or null")
    return rows


def run(measure, folder="tables"):
    """Pass one source table to measure(data). Print a single table, including all controls."""
    folder = Path(folder)
    keys = json.loads((folder / "manifest.json").read_text())["queries"]
    if not keys or keys != [f"q{i:04}" for i in range(len(keys))]:
        raise ValueError("bad source inventory")
    rows = {}
    for key in keys:
        path = folder / (key + ".json.gz")
        if path.is_symlink():
            raise ValueError("expected standalone source data")
        with gzip.open(path, "rt") as f:
            rows[key] = measure(json.load(f))
    print(MARKER + json.dumps(_check(rows, keys), allow_nan=False, separators=(",", ":")))
    return rows


def contrast(rows, field, stream, index="evidence/index.json"):
    """Inspect a boolean or count *after* measuring, using the paired source brief.

    This is a private review aid. An observed command does not establish that
    the calculation ran or caused the answer. Missing support needs a null.
    """
    queries = json.loads(Path(index).read_text())["queries"]
    keys = [q["query"] for q in queries]
    _check(rows, keys)
    if stream not in ("traces", "metrics", "logs") or field not in rows[keys[0]]:
        raise ValueError("expected a known stream and a measured flag or count")
    sides = ["baseline", "candidate"] if "candidate" in queries[0] else ["original", "baseline"]

    def events(side):
        return [
            step["event"]
            for step in side["steps"]
            if not step["error"] and stream in step["streams"]
        ]

    groups = defaultdict(set)
    cases = []
    for query in queries:
        key, group = query["query"], query["group"]
        if (
            type(group) is not int
            or group < 1
            or set(query) & {"baseline", "candidate", "original"} != set(sides)
        ):
            raise ValueError("need aligned source pairs and known incident groups")
        count = rows[key][field]
        if count is not None and (type(count) not in (bool, int) or count < 0):
            raise ValueError("use a boolean, a nonnegative count, or null")
        signal = "unknown" if count is None else "present" if count else "absent"
        left, right = (query[name] for name in sides)
        routes = left["route"], right["route"]
        if "invalid_output" in routes:
            outcome = "invalid_output"
        elif "multi" in routes:
            outcome = "multi"
        elif routes[0] == "top1":
            outcome = "held" if routes[1] == "top1" else "loss"
        else:
            outcome = "gain" if routes[1] == "top1" else "miss"
        a, b = left["first_fields"], right["first_fields"]
        fields = sorted(k for k in a.keys() & b.keys() if a[k] != b[k])
        before, after = events(left), events(right)
        seen = ("both" if after else "before") if before else ("after" if after else "neither")
        groups[group].add((outcome, seen, signal))
        cases.append(
            dict(
                query=key,
                group=group,
                outcome=outcome,
                before=before,
                after=after,
                fields=fields,
                signal=signal,
            )
        )
    counts = Counter(
        next(iter(patterns)) if len(patterns) == 1 else ("mixed", "mixed", "mixed")
        for patterns in groups.values()
    )
    return dict(
        sides=sides,
        counts=[
            dict(outcome=outcome, seen=seen, signal=signal, incidents=n)
            for (outcome, seen, signal), n in sorted(counts.items())
        ],
        cases=cases,
    )


def parse(text, keys):
    """Recover one complete observation table from a command mixed with ordinary CLI output."""
    results = [line[len(MARKER) :] for line in text.splitlines() if line.startswith(MARKER)]
    if len(results) != 1:
        raise ValueError("expected exactly one measurement table")
    return _check(json.loads(results[0]), keys)
