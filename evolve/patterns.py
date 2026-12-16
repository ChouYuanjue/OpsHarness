# Copyright (c) 2026 ByteDance Ltd. and/or its affiliates
# SPDX-License-Identifier: MIT

"""Find recurring, inspectable calculation sequences without executing source code."""

from __future__ import annotations

import ast
import json
import re
import shlex
from collections import Counter, defaultdict

# Only retain well-known measurement verbs. Paths, strings, timestamps, variable
# names, constants and arbitrary function names must not become operator content.
VERBS = frozenset(
    """
read_csv read_json read_parquet scan_csv scan_parquet to_datetime tz_convert
resample floor groupby agg pivot_table merge merge_asof join align diff shift
pct_change gradient rolling median nanmedian mean nanmean quantile percentile
nanpercentile nanquantile std mad corr crosstab rank value_counts nunique
nlargest nsmallest argsort sort_values idxmax idxmin histogram searchsorted
""".split()
)
MEASURE = VERBS - set(
    "read_csv read_json read_parquet scan_csv scan_parquet to_datetime tz_convert floor sort_values".split()
)


def _inline(cmd):
    if len(cmd) > 65536:
        return ""
    wrapped = re.search(r'\bexec_command\(\{\s*"?cmd"?\s*:\s*(")', cmd)
    if wrapped:
        cmd = json.JSONDecoder().raw_decode(cmd[wrapped.start(1) :])[0]
    if re.match(r"^(?:/\S+/)?(?:bash|zsh|sh)\s+-[lc]*c\s", cmd):
        parts = shlex.split(cmd)
        if len(parts) != 3:
            return ""
        cmd = parts[2]
    if not re.search(r"(?:^|[\s;/])python(?:3(?:\.\d+)?)?\s", cmd):
        return ""
    # zsh and bash may serialize a multiline -c program using ANSI-C quotes.
    # Accept only a literal, single program with unambiguous common escapes.
    ansi = re.search(
        r"""(?:^|\s)(?:/\S+/)?python(?:3(?:\.\d+)?)?\s+-c\s+\$('(?:[^'\\]|\\[\\nrt'"])*')\s*\Z""",
        cmd,
    )
    if ansi:
        return ast.literal_eval(ansi[1])
    doc = re.search(
        r"""python(?:3(?:\.\d+)?)?\s+(?:-\s+)?<<\s*['"]?(\w+)['"]?\s*\n(.*?)\n\1\s*$""", cmd, re.S
    )
    if doc:
        return doc[2]
    parts = shlex.split(cmd)
    for i, token in enumerate(parts[:-2]):
        if re.fullmatch(r"(?:/\S+/)?python(?:3(?:\.\d+)?)?", token) and parts[i + 1] == "-c":
            return parts[i + 2]
    return ""


class _Calls(ast.NodeVisitor):
    def __init__(self, *, embedded=False):
        self.embedded = embedded
        self.names = []
        self.bindings = {}
        self.paths = set()
        self.files = {}

    def visit_Assign(self, node):
        self.generic_visit(node)
        for target in node.targets:
            if isinstance(target, ast.Name):
                self.bindings[target.id] = self.path(node.value)

    def path(self, node):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return node.value
        if isinstance(node, ast.Name):
            return self.bindings.get(node.id)
        return None

    def visit_For(self, node):
        if isinstance(node.target, ast.Name) and isinstance(node.iter, (ast.List, ast.Tuple)):
            key = node.target.id
            options = {self.path(v) for v in node.iter.elts[:32]}
            self.files[key] = {v for v in options if v}
            self.generic_visit(node)
            self.files.pop(key, None)
        else:
            self.generic_visit(node)

    def read_targets(self, arg):
        prefix = ""
        if isinstance(arg, ast.BinOp) and isinstance(arg.op, ast.Add):
            prefix = self.path(arg.left)
            if not prefix:
                return set()
            arg = arg.right
        if isinstance(arg, ast.Name) and arg.id in self.files:
            return {prefix + v for v in self.files[arg.id]}
        value = self.path(arg)
        return {prefix + value} if value else set()

    def visit_Call(self, node):
        self.generic_visit(node)
        if (
            not self.embedded
            and isinstance(node.func, ast.Name)
            and node.func.id == "exec"
            and len(node.args) == 1
            and not node.keywords
            and isinstance(node.args[0], ast.Constant)
            and isinstance(node.args[0].value, str)
        ):
            # A single literal script can use the enclosing path bindings.
            # Never evaluate the text, follow dynamic arguments or recurse.
            child = _Calls(embedded=True)
            child.bindings = self.bindings.copy()
            child.files = self.files.copy()
            try:
                child.visit(ast.parse(node.args[0].value))
            except (SyntaxError, ValueError, RecursionError):
                return
            self.names.extend(child.names)
            self.paths.update(child.paths)
            return
        name = getattr(node.func, "attr", getattr(node.func, "id", ""))
        if (
            name in {"open", "read_csv", "read_json", "read_parquet", "scan_csv", "scan_parquet"}
            and node.args
        ):
            paths = self.read_targets(node.args[0])
            if name == "open":
                mode = (
                    node.args[1]
                    if len(node.args) > 1
                    else next((kw.value for kw in node.keywords if kw.arg == "mode"), None)
                )
                if mode and self.path(mode) not in ("r", "rt", "rb"):
                    return
            self.paths.update(paths)
        if name == "join" and isinstance(node.func, ast.Attribute):
            owner = node.func.value
            if self.path(owner) is not None or isinstance(owner, ast.JoinedStr):
                return
            if (
                isinstance(owner, ast.Attribute)
                and owner.attr == "path"
                and isinstance(owner.value, ast.Name)
                and owner.value.id == "os"
            ):
                return
        if name in VERBS:
            self.names.append(name)

    def visit_FunctionDef(self, node):
        # A definition can be unused. Inspect the call site manually.
        pass

    visit_Lambda = visit_AsyncFunctionDef = visit_ClassDef = visit_FunctionDef


def inspect(cmd, inputs, scripts):
    """Resolve literal paths only within a trace. Expose no raw paths or script text."""
    try:
        code = _inline(cmd)
        if code:
            tree = ast.parse(code)
            visitor = _Calls()
            visitor.visit(tree)
            names = [inputs.setdefault(p, len(inputs) + 1) for p in sorted(visitor.paths)]
            script = scripts.setdefault(ast.dump(tree), len(scripts) + 1) if names else None
            return visitor.names[:80], names, script, streams(visitor.paths), True
    except (SyntaxError, ValueError, RecursionError):
        pass
    return [], [], None, [], False


def operations(cmd):
    """Approximate call order for an inline Python request. No shell or Python execution."""
    return inspect(cmd, {}, {})[0]


def candidates(rows, incidents):
    """Retain maximal shared patterns for the same support, including counterevidence."""
    controls = set()
    hits = defaultdict(dict)
    fields = defaultdict(lambda: defaultdict(set))
    misses = defaultdict(dict)
    for row in rows:
        name = row["id"]
        group = incidents[name]
        if group is None or row["route"] == "invalid_output":
            continue
        clean = row["route"] == "top1" and row["split"] == "D+" and not row["full_only_misses"]
        if clean:
            controls.add(group)
        seen = hits if clean else misses
        for step in row["steps"]:
            ops = step["operations"]
            for size in range(3, min(6, len(ops)) + 1):
                for i in range(len(ops) - size + 1):
                    key = tuple(ops[i : i + size])
                    if len(set(key) & MEASURE) >= 2:
                        streams_key = tuple(sorted(step.get("streams", [])))
                        seen[streams_key, key].setdefault(group, [name, step["event"]])
                        if clean:
                            for field, hit in row.get("first_fields", {}).items():
                                if hit:
                                    fields[streams_key, key][field].add(group)
    found = []
    kept = defaultdict(set)
    for (channels, key), refs in sorted(
        hits.items(), key=lambda entry: (-len(entry[1]), -len(entry[0][1]), entry[0])
    ):
        if len(refs) < 2:
            continue
        counter = misses[channels, key]
        identity = (channels, frozenset(refs), frozenset(counter))
        if key in kept[identity]:
            continue
        for size in range(3, len(key)):
            kept[identity].update(key[i : i + size] for i in range(len(key) - size + 1))
        found.append(
            dict(
                operations=list(key),
                streams=list(channels),
                support=len(refs),
                controls=len(controls),
                field_support={
                    f: len(groups) for f, groups in sorted(fields[channels, key].items())
                },
                positive_refs=list(refs.values()),
                counter_refs=list(counter.values()),
            )
        )
    return found


def first_difference(control, source):
    """Point to the first *observed* call mismatch. Do not infer causality."""

    def ordered(steps):
        return [(op, s["event"]) for s in steps for op in s["operations"]]

    a, b = ordered(control), ordered(source)
    if not a or not b:
        return None
    left = [x for x, _ in a]
    right = [x for x, _ in b]
    if left == right:
        return None
    k = next(
        (i for i, (x, y) in enumerate(zip(left, right, strict=False)) if x != y),
        min(len(left), len(right)),
    )
    if Counter(left) == Counter(right):
        kind = "order"
    elif k == len(right) or (
        k < len(left) and right[k] in left[k + 1 :] and left[k] not in right[k + 1 :]
    ):
        kind = "skipped"
    elif k == len(left) or (
        k < len(right) and left[k] in right[k + 1 :] and right[k] not in left[k + 1 :]
    ):
        kind = "extra"
    else:
        kind = "changed"
    ref, ci = a[k] if k < len(a) else (None, None)
    actual, si = b[k] if k < len(b) else (None, None)
    return dict(
        kind=kind,
        anchor=[a[k - 1][1], b[k - 1][1]] if k else None,
        control_move=ref,
        control_event=ci,
        source_move=actual,
        source_event=si,
    )


def streams(paths):
    """Hints only for data path tokens used in visible read calls."""
    sources = set()
    for path in paths:
        pieces = set(re.findall(r"[a-z]+", path.lower()))
        if pieces & {"metric", "metrics", "kpi", "kpis", "prometheus"}:
            sources.add("metrics")
        if pieces & {"trace", "traces", "span", "spans"}:
            sources.add("traces")
        if pieces & {"log", "logs", "syslog"}:
            sources.add("logs")
    return sorted(sources)


def stream_difference(control, source):
    def first(steps):
        result = {}
        for step in steps:
            for stream in step.get("streams", []):
                result.setdefault(stream, step["event"])
        return result

    a, b = first(control), first(source)
    return dict(
        control_only={k: v for k, v in a.items() if k not in b},
        source_only={k: v for k, v in b.items() if k not in a},
    )
