# Copyright (c) 2026 ByteDance Ltd. and/or its affiliates
# SPDX-License-Identifier: MIT

"""Evidence-oriented review for the evolver's source cohort only."""

from __future__ import annotations

from collections import Counter

from evolve.mining import classify, failed_call, reuse_groups, trace_steps
from evolve.patterns import first_difference, stream_difference

ROUTES = {
    "top1": ("首位命中", "核查原先有效的判别证据是否保留。"),
    "ranking": ("排序", "比较首位与后续命中项，找出改变排序的第一条证据。"),
    "binding": ("组合", "对齐实体、时间与方向，检查跨候选拼接。"),
    "recall": ("召回", "先查窗口、单位、分组和截断，再决定是否新增测量。"),
    "multi": ("多故障", "检查各故障的独立证据和一对一匹配。"),
    "invalid_output": ("输出无效", "区分运行失败与诊断失误，排查最后一次有效查询。"),
}
OUTCOMES = {"loss": "回退", "miss": "仍未命中", "held": "保留", "gain": "改善"}


def visibility(traj, changes):
    """Trace exact text in public outputs only. Does not imply that the advice was used."""
    outputs = []
    for i, event in enumerate(traj.get("events", []), 1):
        if event.get("kind") != "tool_call" or event.get("is_sidechain"):
            continue
        out = str(event.get("output") or "")
        if failed_call(event, out):
            continue
        outputs.append((event.get("index", i), " ".join(out.split())))
    matches = []
    for edit in changes:
        target = edit["target"]
        body = " ".join(edit["after"].split())
        path_event = next((i for i, s in outputs if target in s), None)
        event = None
        if len(body) < 20:
            status = "unmeasurable"
        else:
            event = next((i for i, s in outputs if body in s), None)
            status = (
                "content" if event is not None else "path" if path_event is not None else "unseen"
            )
        matches.append(
            dict(proposal=edit["proposal"], status=status, event=event, path_event=path_event)
        )
    return matches


STREAM_NAMES = {"metrics": "指标", "traces": "调用链", "logs": "日志"}


def stream_events(old, new):
    """One visible command per stream, independent of how many files the command references."""
    grouped = {}
    for side, steps in (("before", old), ("after", new)):
        for step in steps:
            if step["error"]:
                continue
            for name in step["streams"]:
                grouped.setdefault(name, dict(before=[], after=[]))[side].append(step["event"])
    return grouped


def outcome(before, after):
    return {
        (True, False): "loss",
        (False, True): "gain",
        (True, True): "held",
        (False, False): "miss",
    }[bool(before), bool(after)]


def cost_by_outcome(cases):
    groups = {name: dict(n=0, delta=0) for name in OUTCOMES}
    for row in cases:
        bucket = groups[row["outcome"]]
        bucket["n"] += 1
        bucket["delta"] += row["token_delta"]
    return groups


def valid_pairs(outcomes):
    """Describe only pairs with two usable outputs. Never substitute for either gate."""
    counts = Counter(outcomes)
    return dict(
        n=sum(counts.values()),
        before=counts["held"] + counts["loss"],
        after=counts["held"] + counts["gain"],
        gains=counts["gain"],
        losses=counts["loss"],
    )


def parsed_outcomes(cases):
    return valid_pairs(
        c["outcome"] for c in cases if "invalid_output" not in (c["before"], c["after"])
    )


def invalid_flow(cases):
    """Distinguish answer availability from a changed choice on the same question."""
    bad = "invalid_output"
    affected = [r for r in cases if bad in (r["before"], r["after"])]
    if not affected:
        return None

    def side(key):
        rows = [r for r in affected if r[key] == bad]
        missing = sum(not any(v[key] for v in r.get("stream_events", {}).values()) for r in rows)
        return dict(invalid=len(rows), no_stream=missing)

    parsed = parsed_outcomes(cases)
    return dict(
        n=len(affected),
        both=sum(r["before"] == r["after"] == bad for r in affected),
        gains=sum(r["outcome"] == "gain" for r in affected),
        losses=sum(r["outcome"] == "loss" for r in affected),
        parsed_changes=parsed["gains"] + parsed["losses"],
        before=side("before"),
        after=side("after"),
    )


def invalid_note(data):
    a, b = data["before"], data["after"]
    note = (
        f"无效作答 {a['invalid']} → {b['invalid']}，其中未识别到成功遥测查询的有 "
        f"{a['no_stream']} → {b['no_stream']}。涉及 {data['n']} 道题，"
        f"两次都无效 {data['both']} 道，恢复作答且首位命中 {data['gains']} 道，"
        f"原先命中后无法解析 {data['losses']} 道。"
    )
    if not data["parsed_changes"] and (data["gains"] or data["losses"]):
        note += "所有首位变化都涉及无效作答，双方均可解析的题没有改对或回退。"
    return note + "命令识别可能漏报，请核对实际取证。"


def valid_note(summary):
    if not summary["n"]:
        return "没有双方均可用的答案，无法比较有效回答内的首位变化。"
    return (
        f"双方回答均可用的 {summary['n']} 题，首位命中 {summary['before']} → {summary['after']}，"
        f"改善 {summary['gains']} 题，回退 {summary['losses']} 题。"
    )


def unanswered_cost(cases):
    """A parseable answer can omit a graded field at every rank. Count each query once."""
    affected = [r for r in cases if r.get("unanswered")]
    if not affected:
        return None
    return dict(
        n=len(affected),
        before=sum(bool(r["unanswered"]["before"]) for r in affected),
        after=sum(bool(r["unanswered"]["after"]) for r in affected),
        delta=sum(r["token_delta"] for r in affected),
        others=sum(r["token_delta"] for r in cases if not r.get("unanswered")),
    )


def unanswered_note(data):
    return (
        f"单故障中，回答可解析但所有候选都漏答某一计分字段的题数为 "
        f"{data['before']} → {data['after']}。两侧涉及 {data['n']} 道题，"
        f"合计 token 变化 {data['delta']:+,}，其余题 {data['others']:+,}。"
        "回查未完成的取证，所有题保留计分。"
    )


def baseline_scope(cases):
    """Partition by observed use before the edit. Never filter on candidate behavior."""
    result = {}
    for stream in STREAM_NAMES:
        groups = {
            name: dict(
                n=0,
                baseline_tokens=0,
                delta=0,
                before=0,
                after=0,
                added=0,
                removed=0,
                gains=0,
                losses=0,
                invalid=0,
            )
            for name in ("used", "other")
        }
        for case in cases:
            pair = case["stream_events"].get(stream, {})
            before, after = (len(pair.get(side, [])) for side in ("before", "after"))
            group = groups["used" if before else "other"]
            group["n"] += 1
            group["before"] += before
            group["after"] += after
            group["removed"] += bool(before and not after)
            group["added"] += bool(after and not before)
            group["baseline_tokens"] += case["baseline_tokens"]
            group["delta"] += case["token_delta"]
            group["gains"] += case["outcome"] == "gain"
            group["losses"] += case["outcome"] == "loss"
            group["invalid"] += "invalid_output" in (case["before"], case["after"])
        if groups["used"]["n"] or groups["other"]["added"]:
            result[stream] = groups
    return result


def scope_notes(scope):
    notes = []
    for stream, groups in scope.items():
        parts = []
        for key, label in (("used", "基线查过"), ("other", "基线未识别到")):
            group = groups[key]
            if not group["n"]:
                continue
            delta = group["delta"]
            rate = (
                f"（{delta / group['baseline_tokens']:+.2%}）" if group["baseline_tokens"] else ""
            )
            part = f"{label} {group['n']} 题，命令 {group['before']} → {group['after']}，总 token {delta:+,}{rate}"
            for field, text in (
                ("added", "开始查询"),
                ("removed", "不再可见"),
                ("gains", "改善"),
                ("losses", "回退"),
                ("invalid", "含无效回答"),
            ):
                if group[field]:
                    part += f"，{text} {group[field]} 题"
            parts.append(part)
        notes.append("对照" + STREAM_NAMES[stream] + "的使用情况，" + "。".join(parts) + "。")
    return notes


def cost_note(groups):
    if not groups or not any(g["n"] for g in groups.values()):
        return ""
    parts = [f"{OUTCOMES[k]} {g['n']} 题 {g['delta']:+,}" for k, g in groups.items() if g["n"]]
    text = "按首位命中变化拆分总 token 差值，" + "，".join(parts) + "。"
    lost = groups["loss"]
    if lost["delta"] < 0:
        n = sum(g["n"] for g in groups.values()) - lost["n"]
        delta = sum(g["delta"] for g in groups.values()) - lost["delta"]
        text += f"回退题用量减少，其余 {n} 题 {delta:+,}。检查是否漏掉关键取证。"
    return text


def verifier_note(verdict):
    """Expose the rejected dimension, never a guess about the hidden cases."""
    checks = []
    if not verdict["accuracy_not_regressed"]:
        checks.append("首位准确率回退。回看源题中被省略的关键取证和误触发的正例。")
    if not verdict["cost_not_increased"]:
        checks.append("成本超限。核查源题中新增的扫描、重复读取和提前停止条件。")
    if not checks:
        checks.append("通过。交给 verifier 审核，无需再次起草。")
    accuracy, tokens = verdict["top1_accuracy"], verdict["tokens"]
    return (
        f"\n## 独立历史回归第 {verdict['round']} 轮\n\n"
        f"首位 {accuracy['before']:.2%} → {accuracy['after']:.2%}，"
        f"平均 token {tokens['before']:.1f} → {tokens['after']:.1f}。"
        + "".join(checks)
        + "仅使用源题来检验解释，汇总结果无法定位具体事件。\n"
    )


def _multi_text(pair):
    def describe(x):
        return {
            "complete": f"前 {x['n']} 项完整",
            "ranking": f"排序，前 {x['depth']} 项才完整",
            "recall": "召回，存在未覆盖字段",
            "binding": "字段分散在不同预测中",
            "collision": "多个故障共用同一候选，不能一对一匹配",
            "invalid_output": "回答无效",
        }[x["state"]]

    return "多故障核查，" + " → ".join(describe(x) for x in pair) + "。仅用于复盘，首位口径不变。"


HISTORY = {
    "repeat_fix": "两次在同一字段出错后改对",
    "different_fix": "两次失误字段不同后改对",
    "mixed_gain": "原始命中、基线失误后改对",
    "control_loss": "两次命中后回退",
    "mixed_loss": "原始失误、基线命中后回退",
    "invalid": "涉及无效作答的变化",
}


def change_history(initial, baseline, candidate):
    """Describe changed source decisions only. Keep invalid responses in the gate."""
    if initial is None or (baseline["route"] == "top1") == (candidate["route"] == "top1"):
        return None
    shared = []
    if any(item["route"] == "invalid_output" for item in (initial, baseline, candidate)):
        pattern = "invalid"
    elif baseline["route"] == "top1":
        pattern = "control_loss" if initial["route"] == "top1" else "mixed_loss"
    elif initial["route"] == "top1":
        pattern = "mixed_gain"
    else:
        shared = sorted(
            k
            for k, ok in baseline["first_fields"].items()
            if not ok and initial["first_fields"].get(k) is False
        )
        pattern = "repeat_fix" if shared else "different_fix"
    return dict(pattern=pattern, shared_misses=shared)


def inspect_pair(case_id, before, after, left, right, changes=(), *, initial=None):
    a, b = classify(left), classify(right)
    old, new = trace_steps(before), trace_steps(after)

    def counts(steps, key):
        return Counter(x for s in steps for x in s[key])

    original = counts(old, "moves")
    current = counts(new, "moves")
    change = outcome(left["score"]["Top1Correct"], right["score"]["Top1Correct"])
    delta = right["cost"]["total_tokens"] - left["cost"]["total_tokens"]
    repeats = sorted(m for m, n in current.items() if n > max(original[m], 1))
    errors = [s["event"] for s in new if s["error"]]
    check = ROUTES[b["route"]][1]
    if change == "loss":
        check = "优先隔离本轮编辑，回查旧版关键步骤。" + check
    if errors:
        check += " 先查失败事件是否中断了取证。"
    if delta > 0:
        check += (
            " 核查重复操作能否合并或复用。" if repeats else " 检查输出最大的命令和提前停止条件。"
        )
    if change == "gain":
        check += " 对照原轨迹，确认哪项测量真正改变了判断。"
    unanswered = {}
    if "unanswered" in a or "unanswered" in b:
        unanswered = dict(before=a.get("unanswered", []), after=b.get("unanswered", []))
        fields = {"time": "时间", "component": "组件", "reason": "原因"}
        for side, names in unanswered.items():
            if names:
                label = "基线" if side == "before" else "候选"
                check += f" {label}所有名次均未给出{'、'.join(fields[k] for k in names)}，回查最后的有效证据。"
    largest = max(new, key=lambda s: s["chars"], default=None)
    history = change_history(initial, a, b)
    return dict(
        case_id=case_id,
        outcome=change,
        **({"unanswered": unanswered} if unanswered else {}),
        **({"history": history} if history else {}),
        **({"multi": [a["multi"], b["multi"]]} if "multi" in a and "multi" in b else {}),
        before=a["route"],
        after=b["route"],
        depth_before=a["depth"],
        depth_after=b["depth"],
        baseline_tokens=left["cost"]["total_tokens"],
        token_delta=delta,
        visibility=visibility(after, changes),
        stream_events=stream_events(old, new),
        first_difference=first_difference(old, new),
        stream_difference=stream_difference(old, new),
        added_moves=sorted(current.keys() - original.keys()),
        removed_moves=sorted(original.keys() - current.keys()),
        repeated_moves=repeats,
        repeated_inputs_before=reuse_groups(old),
        repeated_inputs_after=reuse_groups(new),
        errors_after=errors,
        new_card_headings=sorted(counts(new, "cards").keys() - counts(old, "cards").keys()),
        largest_output_event=largest["event"] if largest else None,
        check=check,
    )


def render(n, cases, gate):
    """No label values, raw commands or B rows."""

    def clean(value):
        return (
            str(value)
            .replace("\n", " ")
            .replace("\r", " ")
            .replace("|", "/")
            .replace(chr(96), "")
            .replace("<", "&lt;")
        )

    def items(values):
        return "、".join(map(clean, values)) or "无"

    acc, tok = gate["top1_accuracy"], gate["tokens"]
    lines = [
        f"# 第 {n} 轮源题复盘",
        "",
        f"源题内门{'通过' if gate['strictly_better'] else '未通过'}。首位 {acc['before']:.2%} → {acc['after']:.2%}，"
        f"平均 token {tok['before']:.2f} → {tok['after']:.2f}。",
        "",
        "内门通过后仍需独立历史回归。优先检查回退，再看未命中题和成本变化。"
        "命令中的关键词和工具卡标题仅用于定位，必须回看对应输入、返回值与决策。",
        "",
    ]
    if note := cost_note(cost_by_outcome(cases)):
        lines.extend([note, ""])
    if data := unanswered_cost(cases):
        lines.extend([unanswered_note(data), ""])
    if data := invalid_flow(cases):
        lines.extend([invalid_note(data), ""])
    parsed = [c for c in cases if "invalid_output" not in (c["before"], c["after"])]
    if len(parsed) < len(cases):
        valid_delta = sum(c["token_delta"] for c in parsed)
        other_delta = sum(c["token_delta"] for c in cases) - valid_delta
        lines.extend(
            [
                valid_note(parsed_outcomes(cases)),
                f"双方均可解析的 {len(parsed)}/{len(cases)} 题合计 token 变化 {valid_delta:+d}，"
                f"其余 {len(cases) - len(parsed)} 题合计 {other_delta:+d}。"
                "仅供排查空答或无效格式是否影响成本。验收保留所有题。",
                "",
            ]
        )
    if any(c.get("stream_events") for c in cases):
        lines.extend(
            [
                "读取次数按有输出且未报错的可识别命令统计，括号内为事件号。同一命令可能读取多类数据。零次表示未识别到。实际扫描次数和必要性仍需检查原始命令。",
                "",
            ]
        )
        for name, label in STREAM_NAMES.items():
            pairs = [c["stream_events"][name] for c in cases if name in c.get("stream_events", {})]
            if pairs:
                counts = [sum(len(p[side]) for p in pairs) for side in ("before", "after")]
                lines.append(f"- {label} {counts[0]} → {counts[1]}，涉及 {len(pairs)} 题。")
        lines.append("")
        lines.extend(
            [
                "按原始基线的取证范围拆分。各类数据可能涉及同一题，不能相加。保留后续漏查与无效回答。请核查目标操作和其余题的成本分别如何变化。",
                "",
                *("- " + note for note in scope_notes(baseline_scope(cases))),
                "",
            ]
        )
    visible = {}
    for r in cases:
        for entry in r.get("visibility", []):
            visible.setdefault(entry["proposal"], Counter())[entry["status"]] += 1
    if visible:
        lines.extend(
            [
                "## 提案在源题中的可见程度",
                "",
                "仅统计成功工具返回的完整改动正文。看到正文不代表执行了建议。分段读取、截断和隐式加载都可能漏计。",
                "",
            ]
        )
        for name, counts in visible.items():
            if counts["unmeasurable"]:
                lines.append(f"- {clean(name)} 为删除或短改动，请直接检查行为差异。")
            else:
                lines.append(
                    f"- {clean(name)} 正文可见 {counts['content']}/{len(cases)}，仅见路径 {counts['path']}，均未观察到 {counts['unseen']}。"
                )
        lines.append("")
    for r in sorted(
        cases, key=lambda x: (list(OUTCOMES).index(x["outcome"]), -x["token_delta"], x["case_id"])
    ):
        lines.extend(
            [
                f"## {OUTCOMES[r['outcome']]} · {clean(r['case_id'])}",
                "",
                *([HISTORY[r["history"]["pattern"]] + "。"] if "history" in r else []),
                f"{ROUTES[r['before']][0]} → {ROUTES[r['after']][0]}，token {r['token_delta']:+d}。",
                f"新增操作线索 {items(r['added_moves'])}，消失 {items(r['removed_moves'])}，重复增加 {items(r['repeated_moves'])}。",
                f"新见卡片标题 {items(r['new_card_headings'])}，失败事件 {items(r['errors_after'])}，"
                f"最大输出事件 {r['largest_output_event'] if r['largest_output_event'] is not None else '无'}。",
                "",
                *([_multi_text(r["multi"])] if "multi" in r else []),
                _visibility_text(r.get("visibility", []), clean),
                _difference_text(r["first_difference"]),
                _read_text(r["repeated_inputs_after"]),
                _stream_event_text(r.get("stream_events", {})),
                _stream_text(r["stream_difference"]),
                r["check"],
                "",
            ]
        )
    return "\n".join(lines)


def _visibility_text(entries, clean):
    labels = {
        "content": "正文事件",
        "path": "仅见路径事件",
        "unseen": "未观察到，请核对触发和读取",
        "unmeasurable": "请核对行为",
    }
    items = []
    for e in entries:
        status = e["status"]
        idx = e["event"] if status == "content" else e["path_event"] if status == "path" else None
        items.append(
            f"{clean(e['proposal'])} {labels[status]}" + (f" {idx}" if idx is not None else "")
        )
    return "，".join(items)


def _difference_text(diff):
    if not diff:
        return "可见调用序列未定位到分歧。检查覆盖范围、返回值与判断依据。"
    kinds = {
        "order": "顺序不同",
        "skipped": "候选可能漏做",
        "extra": "候选可能多做",
        "changed": "计算不同",
    }

    def where(side):
        event = diff[side + "_event"]
        return "可见调用结束" if event is None else f"事件 {event} 的 {diff[side + '_move']}"

    return (
        f"首个可见调用差异为{kinds[diff['kind']]}。原版{where('control')}，候选{where('source')}。"
    )


def _read_text(groups):
    if not groups:
        return "未识别到可对齐的重复文件读取。"
    events = "、".join("/".join(map(str, g["events"])) for g in groups)
    if any(g["same_code"] for g in groups):
        return f"同一输入的事件组为 {events}。存在脚本结构相同的重复读取，检查是否有必要重试。"
    return f"同一输入的事件组为 {events}。计算不同，合并读取时须保留逐步缩小范围所需的证据。"


def _stream_event_text(events):
    def ids(items):
        return "/".join(map(str, items)) or "—"

    parts = []
    for key, pair in events.items():
        a, b = pair["before"], pair["after"]
        parts.append(f"{STREAM_NAMES[key]} {len(a)} → {len(b)}（{ids(a)} → {ids(b)}）")
    return "，".join(parts)


def _stream_text(diff):
    parts = []
    for key, label in (("control_only", "原版"), ("source_only", "候选")):
        for stream, event in diff[key].items():
            parts.append(
                f"仅{label}在事件 {event} 发现{STREAM_NAMES[stream]}读取线索，请核查实际覆盖。"
            )
    return "".join(parts)


SOURCE_STATES = {
    "miss_both": "两次未命中",
    "baseline_only": "仅回放未命中",
    "original_only": "仅原诊断未命中",
    "hit_both": "两次命中",
}


def source_pair(index, original, replay, left, right):
    """Locate recurring and unstable misses. Interactive and replay costs are not paired."""
    before, after = classify(left), classify(right)
    a, b = bool(left["score"]["Top1Correct"]), bool(right["score"]["Top1Correct"])
    state = {
        (False, False): "miss_both",
        (True, False): "baseline_only",
        (False, True): "original_only",
        (True, True): "hit_both",
    }[a, b]
    old, new = trace_steps(original), trace_steps(replay)

    def missed(row):
        return {field for field, ok in row["first_fields"].items() if not ok}

    def maximum(steps):
        return max((len(g["events"]) for g in reuse_groups(steps)), default=None)

    # For a mixed pair, always make the successful path the reference.
    use_baseline = b and not a
    multi = {}
    if "multi" in before and "multi" in after:
        multi = {"multi": [before["multi"], after["multi"]]}

        def key(x):
            return (x["state"] != "complete", x["depth"] or float("inf"))

        use_baseline = key(after["multi"]) < key(before["multi"])
    control, miss = (new, old) if use_baseline else (old, new)
    seen = {c for step in miss for c in step["cards"]}
    extra = {}
    for step in control:
        for card in step["cards"]:
            if card not in seen:
                extra.setdefault(card, step["event"])
    return dict(
        query=f"q{index:04}",
        state=state,
        original=before["route"],
        baseline=after["route"],
        shared_misses=sorted(missed(before) & missed(after)),
        full_only_misses=sorted(set(before["full_only_misses"] + after["full_only_misses"])),
        baseline_tokens=right["cost"]["total_tokens"],
        repeated_reads=[maximum(old), maximum(new)],
        **multi,
        control="baseline" if use_baseline else "original",
        control_only_cards=extra,
        first_difference=first_difference(control, miss),
        stream_difference=stream_difference(control, miss),
    )


def source_markdown(rows):
    lines = [
        "# 原始诊断与未修改基线的同题对照",
        "",
        "两次都未命中时，先核对是否同一字段出错。结果不同的题优先检查两次轨迹的分歧。两次命中时，先排除未评分字段的错误，再把它当作正例。成本只列本次基线，后续用同一管线比较候选。",
        "",
        "| 源题 | 观察 | 原始诊断 | 基线 | 首位两次都错的字段 | 同一输入的最大重复读取次数（原始 / 基线） | 基线 token |",
        "|---|---|---|---|---|---:|---:|",
    ]

    def priority(row):
        return (list(SOURCE_STATES).index(row["state"]), -row["baseline_tokens"])

    for r in sorted(rows, key=priority):
        reads = " / ".join(str(v) if v is not None else "未见" for v in r["repeated_reads"])
        fields = "、".join(r["shared_misses"]) or "无可确认项"
        lines.append(
            f"| {r['query']} | {SOURCE_STATES[r['state']]} | {ROUTES[r['original']][0]} | {ROUTES[r['baseline']][0]} | {fields} | {reads} | {r['baseline_tokens']:,} |"
        )
    for r in rows:
        if "multi" in r:
            lines.extend(["", f"{r['query']} " + _multi_text(r["multi"])])
    lines.extend(
        [
            "",
            "同名 JSON 提供两次轨迹的首次调用差异、仅参照轨迹可见的卡片、数据源差异和未评分字段遗漏。若只有一次成功，差异以该次为参照。其余默认以原始轨迹为参照。相同事件的重复执行只能作为一份支持。",
            "",
        ]
    )
    return "\n".join(lines)
