# Copyright (c) 2026 ByteDance Ltd. and/or its affiliates
# SPDX-License-Identifier: MIT

"""Deterministic full-pool retrieval with explicit whole-record budgets.

BM25 is the dependency-free option; semantic retrieval uses the upstream ExpeL
task encoder (all-mpnet-base-v2) and fails explicitly if its optional dependency
is unavailable. Neither ranker imposes a three-example cap. ``max_tokens`` is a
conservative estimate using UTF-8 bytes, an upper bound for byte-level BPE token
counts, NOT a measurement from the actual provider tokenizer. Callers must still
reserve prompt/output overhead and enforce the model's real context limit.
"""

from __future__ import annotations

from collections import Counter
import copy
from functools import lru_cache
import math
import re


DEFAULT_EMBEDDING_MODEL = "sentence-transformers/all-mpnet-base-v2"


def token_count(text):
    """Conservative UTF-8-byte token estimate; no tokenizer is assumed."""
    if not isinstance(text, str):
        raise ValueError("token_count expects a string")
    return len(text.encode("utf-8"))


def _terms(text):
    # Case-insensitive Unicode words; split underscores common in RCA labels.
    return re.findall(r"[^\W_]+", text.casefold(), re.UNICODE)


def _texts(items, text_key):
    result = []
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get(text_key), str):
            raise ValueError(f"every retrieval item needs string {text_key!r}")
        result.append(item[text_key])
    return result


def _bm25(query, texts):
    docs = [Counter(_terms(text)) for text in texts]
    lengths = [sum(doc.values()) for doc in docs]
    average = sum(lengths) / len(docs) if docs else 0.0
    if not average:
        return [0.0] * len(docs)
    frequencies = Counter(term for doc in docs for term in doc)
    query_terms = set(_terms(query))
    scores = []
    for doc, length in zip(docs, lengths):
        score = 0.0
        for term in sorted(query_terms):
            frequency = doc.get(term, 0)
            if not frequency:
                continue
            inverse = math.log(1.0 + (len(docs) - frequencies[term] + 0.5)
                               / (frequencies[term] + 0.5))
            score += inverse * frequency * 2.5 / (frequency + 1.5 * (0.25 + 0.75 * length / average))
        scores.append(score)
    return scores


@lru_cache(maxsize=2)
def _encoder(model_name):
    try:
        from sentence_transformers import SentenceTransformer
    except ImportError as exc:
        raise RuntimeError("Semantic retrieval requires sentence-transformers. Install the optional "
                           "baseline dependencies, or explicitly configure strategy='bm25'; "
                           "no automatic fallback is performed.") from exc
    return SentenceTransformer(model_name)


def _semantic(query, texts, model_name):
    embeddings = _encoder(model_name).encode([query] + texts, normalize_embeddings=True,
                                            convert_to_numpy=True, show_progress_bar=False)
    query_vector = embeddings[0]
    # Python iteration keeps this module importable without NumPy/torch installed.
    return [float(sum(float(a) * float(b) for a, b in zip(query_vector, vector)))
            for vector in embeddings[1:]]


def rank(query, items, text_key="text", strategy="bm25", embedding_model=DEFAULT_EMBEDDING_MODEL):
    """Rank every candidate, returning copies with ``retrieval_score``.

    Equal scores retain input order, making ties reproducible for a fixed history
    snapshot. ``semantic`` compares normalized task embeddings with cosine/dot
    similarity; scores are not interchangeable with BM25 scores.
    """
    if not isinstance(query, str):
        raise ValueError("retrieval query must be a string")
    if strategy not in {"bm25", "semantic"}:
        raise ValueError("retrieval strategy must be 'bm25' or 'semantic'")
    items = list(items)
    texts = _texts(items, text_key)
    if not items:
        return []
    scores = _bm25(query, texts) if strategy == "bm25" else _semantic(query, texts, embedding_model)
    if len(scores) != len(items) or not all(math.isfinite(score) for score in scores):
        raise ValueError("retriever returned invalid scores")
    result = []
    for index in sorted(range(len(items)), key=lambda i: (-scores[i], i)):
        item = copy.deepcopy(items[index])
        item["retrieval_score"] = scores[index]
        result.append(item)
    return result


def budgeted(items, max_tokens, text_key="text"):
    """Greedily keep complete ranked records fitting the UTF-8-byte budget.

    An oversized record is skipped, so a later smaller example may still fit.
    No trajectory is cut in half. Only ``text_key`` is budgeted; callers must
    format all injected labels/headers into that field before invoking this.
    """
    if type(max_tokens) is not int or max_tokens < 0:
        raise ValueError("max_tokens must be a nonnegative integer")
    items = list(items)
    texts = _texts(items, text_key)
    result, used = [], 0
    for item, text in zip(items, texts):
        cost = token_count(text)
        if used + cost <= max_tokens:
            result.append(copy.deepcopy(item))
            used += cost
    return result
