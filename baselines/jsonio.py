# Copyright (c) 2026 ByteDance Ltd. and/or its affiliates
# SPDX-License-Identifier: MIT

"""Strict JSON utilities for model responses and auditable, atomic state writes."""
from __future__ import annotations

import json
import hashlib
import os
from pathlib import Path
import tempfile


def _unique(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"duplicate JSON key: {key}")
        obj[key] = value
    return obj


def _constant(value):
    raise ValueError(f"non-finite JSON number: {value}")


def loads(text):
    return json.loads(text, object_pairs_hook=_unique, parse_constant=_constant)


def digest(value):
    """Canonical JSON hash for configuration, state, or an identity tuple."""
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                    separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def response_object(text):
    text = text.strip()
    if text.startswith("```") and text.endswith("```"):
        text = text.split("\n", 1)[1].rsplit("```", 1)[0].strip()
    value = loads(text)
    if not isinstance(value, dict):
        raise ValueError("model response must be a JSON object")
    return value


def write_json(path, value):
    write_text(path, json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2,
                               allow_nan=False) + "\n")


def write_text(path, text):
    """Atomically replace an artifact, including JSONL prediction exports."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
