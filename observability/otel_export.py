# Copyright (c) 2026 ByteDance Ltd. and/or its affiliates
# SPDX-License-Identifier: MIT

"""Convert trajectories to OTLP/JSON traces and push them to Jaeger.

Zero third-party dependencies: the OTLP/JSON payload is hand-built per the
OpenTelemetry protocol and POSTed to Jaeger's OTLP HTTP receiver
(``/v1/traces`` on port 4318). Jaeger all-in-one accepts this natively::

    docker run --rm -d --name jaeger \\
      -p 127.0.0.1:16686:16686 -p 127.0.0.1:4318:4318 \\
      jaegertracing/all-in-one:latest

Span model (one trace per trajectory block):

    root span = the whole block (skill command)
      ├─ thinking / text / user_command / system spans (model + user turns)
      └─ tool_call span
           └─ output span (the tool result; status ERROR if is_error)
"""

from __future__ import annotations

import hashlib
import json
import urllib.error
import urllib.request
from datetime import datetime

_SERVICE_NAME = "opsharness"
_SCOPE_NAME = "opsharness.observability"
_SCOPE_VERSION = "0.2.0"

# OTLP status codes / span kinds.
_STATUS_UNSET, _STATUS_OK, _STATUS_ERROR = 0, 1, 2
_KIND_INTERNAL = 1

_ATTR_VALUE_LIMIT = 2000  # truncate long strings inside span attributes


# --------------------------------------------------------------------------- #
# ID + time helpers
# --------------------------------------------------------------------------- #
def _trace_id(trajectory_id: str) -> str:
    """Deterministic 16-byte (32 hex) trace id from the trajectory id."""
    return hashlib.sha1(trajectory_id.encode()).hexdigest()[:32]


def _span_id(trace_id: str, *parts: object) -> str:
    """Deterministic 8-byte (16 hex) span id from trace id + components."""
    seed = trace_id + "|" + "|".join(str(p) for p in parts)
    return hashlib.sha1(seed.encode()).hexdigest()[:16]


def _to_nanos(iso: str | None) -> int | None:
    if not iso:
        return None
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return None
    return int(dt.timestamp() * 1_000_000_000)


def _attr(key: str, value) -> dict:
    if isinstance(value, bool):
        return {"key": key, "value": {"boolValue": value}}
    if isinstance(value, int):
        # OTLP/JSON encodes int64 as a string (proto3 JSON mapping).
        return {"key": key, "value": {"intValue": str(value)}}
    if isinstance(value, float):
        return {"key": key, "value": {"doubleValue": value}}
    s = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    if len(s) > _ATTR_VALUE_LIMIT:
        s = s[:_ATTR_VALUE_LIMIT] + f" …(+{len(s) - _ATTR_VALUE_LIMIT})"
    return {"key": key, "value": {"stringValue": s}}


# --------------------------------------------------------------------------- #
# Span building
# --------------------------------------------------------------------------- #
def _span_name(ev: dict) -> str:
    kind = ev["kind"]
    if kind == "tool_call":
        return f"tool:{ev.get('tool', '?')}"
    if kind == "user_command":
        return f"command:{ev.get('command', '')}"
    return kind


def _event_spans(ev: dict, trace_id: str, root_id: str) -> list[dict]:
    """Build the span(s) for one trajectory event (tool_call also yields output)."""
    start = _to_nanos(ev.get("start_time"))
    end = _to_nanos(ev.get("end_time")) or start
    span_id = _span_id(trace_id, ev["index"], ev["kind"])

    attrs = [
        _attr("ops.event.index", ev["index"]),
        _attr("ops.event.kind", ev["kind"]),
        _attr("ops.duration_ms", int(ev.get("duration_ms") or 0)),
    ]
    if ev.get("is_sidechain"):
        attrs.append(_attr("ops.sidechain", True))
    if ev.get("model"):
        attrs.append(_attr("ops.model", ev["model"]))

    status = {"code": _STATUS_OK}
    spans: list[dict] = []

    if ev["kind"] == "tool_call":
        attrs.append(_attr("tool.name", ev.get("tool", "?")))
        attrs.append(_attr("tool.input", ev.get("input")))
        if ev.get("is_error"):
            status = {"code": _STATUS_ERROR, "message": "tool reported an error"}
    elif ev.get("text"):
        attrs.append(_attr("ops.text", ev["text"]))

    spans.append({
        "traceId": trace_id,
        "spanId": span_id,
        "parentSpanId": root_id,
        "name": _span_name(ev),
        "kind": _KIND_INTERNAL,
        "startTimeUnixNano": str(start) if start is not None else "0",
        "endTimeUnixNano": str(end) if end is not None else str(start or 0),
        "attributes": attrs,
        "status": status,
    })

    # Tool output as a nested child span so call→output is visible in Jaeger.
    if ev["kind"] == "tool_call" and ev.get("output") is not None:
        out_id = _span_id(trace_id, ev["index"], "output")
        out_attrs = [
            _attr("tool.name", ev.get("tool", "?")),
            _attr("tool.output", ev.get("output")),
            _attr("tool.is_error", bool(ev.get("is_error"))),
        ]
        spans.append({
            "traceId": trace_id,
            "spanId": out_id,
            "parentSpanId": span_id,
            "name": "output",
            "kind": _KIND_INTERNAL,
            "startTimeUnixNano": str(end) if end is not None else "0",
            "endTimeUnixNano": str(end) if end is not None else "0",
            "attributes": out_attrs,
            "status": ({"code": _STATUS_ERROR} if ev.get("is_error")
                       else {"code": _STATUS_OK}),
        })
    return spans


def trajectory_to_resource_spans(traj: dict) -> dict:
    """Build one OTLP ResourceSpans object (one trace) for a trajectory."""
    trace_id = _trace_id(traj["trajectory_id"])
    root_id = _span_id(trace_id, "root")
    start = _to_nanos(traj.get("start_time"))
    end = _to_nanos(traj.get("end_time")) or start
    stats = traj.get("stats", {})

    root = {
        "traceId": trace_id,
        "spanId": root_id,
        "name": traj.get("command") or f"ops-harness:{traj['skill']}",
        "kind": _KIND_INTERNAL,
        "startTimeUnixNano": str(start) if start is not None else "0",
        "endTimeUnixNano": str(end) if end is not None else str(start or 0),
        "attributes": [
            _attr("ops.skill", traj["skill"]),
            _attr("ops.session_id", traj["session_id"]),
            _attr("ops.trajectory_id", traj["trajectory_id"]),
            _attr("ops.command_args", traj.get("command_args", "")),
            _attr("ops.duration_ms", int(traj.get("duration_ms") or 0)),
            _attr("ops.n_tool_calls", int(stats.get("n_tool_calls", 0))),
            _attr("ops.n_thinking", int(stats.get("n_thinking", 0))),
            _attr("ops.n_tool_errors", int(stats.get("n_tool_errors", 0))),
            _attr("ops.output_tokens", int(stats.get("output_tokens", 0))),
        ],
        "status": {"code": _STATUS_OK},
    }

    spans = [root]
    for ev in traj["events"]:
        spans.extend(_event_spans(ev, trace_id, root_id))

    return {
        "resource": {
            "attributes": [
                _attr("service.name", _SERVICE_NAME),
                _attr("ops.skill", traj["skill"]),
                _attr("ops.session_id", traj["session_id"]),
            ]
        },
        "scopeSpans": [{
            "scope": {"name": _SCOPE_NAME, "version": _SCOPE_VERSION},
            "spans": spans,
        }],
    }


def trajectory_to_otlp(traj: dict) -> dict:
    """Full OTLP/JSON payload (``{"resourceSpans": [...]}``) for one trajectory."""
    return {"resourceSpans": [trajectory_to_resource_spans(traj)]}


def trajectories_to_otlp(trajs: list[dict]) -> dict:
    """Combined OTLP/JSON payload — one ResourceSpans (trace) per trajectory."""
    return {"resourceSpans": [trajectory_to_resource_spans(t) for t in trajs]}


# --------------------------------------------------------------------------- #
# Pushing
# --------------------------------------------------------------------------- #
def push_to_jaeger(
    otlp: dict,
    endpoint: str = "http://localhost:4318/v1/traces",
    timeout: float = 5.0,
) -> tuple[bool, str]:
    """POST an OTLP/JSON payload to a Jaeger/OTLP-HTTP receiver.

    Returns ``(ok, message)`` and never raises — a down collector is an expected,
    recoverable condition (we fall back to writing the payload to disk).
    """
    data = json.dumps(otlp).encode("utf-8")
    req = urllib.request.Request(
        endpoint, data=data,
        headers={"Content-Type": "application/json"}, method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            code = getattr(resp, "status", resp.getcode())
            ok = 200 <= code < 300
            return ok, f"HTTP {code}"
    except urllib.error.URLError as e:
        return False, f"{type(e).__name__}: {e.reason}"
    except Exception as e:  # noqa: BLE001 - surface any transport error as a message
        return False, f"{type(e).__name__}: {e}"
