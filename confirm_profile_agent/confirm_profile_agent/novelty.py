"""Pure-python char 3-5 gram TF-IDF cosine novelty.

Same idea as the lab's sklearn version, no dependency. Used here for ONE purpose:
detecting whether the agent's "operation detail" text is a fixed template
(low novelty across different requests) or actually reflects the request (high).
"""
from __future__ import annotations

import math
from collections import Counter
from typing import Dict, List

from .text import normalized


def _grams(text: str) -> Counter:
    t = normalized(text)
    c: Counter = Counter()
    for n in (3, 4, 5):
        for i in range(max(0, len(t) - n + 1)):
            c[t[i:i + n]] += 1
    return c


def _tfidf(counts: Counter, idf: Dict[str, float]) -> Dict[str, float]:
    total = sum(counts.values()) or 1
    return {g: (n / total) * idf.get(g, 0.0) for g, n in counts.items()}


def _cosine(a: Dict[str, float], b: Dict[str, float]) -> float:
    if not a or not b:
        return 0.0
    common = set(a) & set(b)
    num = sum(a[g] * b[g] for g in common)
    na = math.sqrt(sum(v * v for v in a.values()))
    nb = math.sqrt(sum(v * v for v in b.values()))
    return num / (na * nb) if na and nb else 0.0


def novelty_scores(texts: List[str]) -> List[float]:
    """For each text, 1 - max cosine similarity against all PREVIOUS texts."""
    clean = [t for t in texts]
    if not clean:
        return []
    grams = [_grams(t) for t in clean]
    df: Counter = Counter()
    for g in grams:
        df.update(set(g))
    n = len(grams)
    idf = {g: math.log((1 + n) / (1 + d)) + 1.0 for g, d in df.items()}
    vecs = [_tfidf(g, idf) for g in grams]
    out = []
    for i, v in enumerate(vecs):
        if i == 0 or not any(clean[:i]):
            out.append(1.0)
            continue
        sim = max(_cosine(v, vecs[j]) for j in range(i) if clean[j])
        out.append(round(1.0 - sim, 6))
    return out
