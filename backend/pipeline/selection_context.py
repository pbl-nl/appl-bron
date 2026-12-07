"""Experimental source-only previews with contiguous context and explicit labels.

Not enabled in product retrieval by default. No model-generated descriptions or
evaluation anchors are used. Every window is an exact original source interval.
"""
from __future__ import annotations

from collections import Counter
import math
import re

from backend.pipeline.text_matching import terms

VERSION = "selection-context-v1"
SEPARATOR = "\n[…]\n"
LABELS = {
    "note": r"(?:noot|noten|voetnoot|voetnoten|note|notes|footnote|footnotes)",
    "table": r"(?:tabel|tabellen|table|tables)",
    "figure": r"(?:figuur|figuren|fig\.?|figure|figures)",
    "section": r"(?:hoofdstuk|paragraaf|sectie|chapter|section)",
    "appendix": r"(?:bijlage|appendix|appendices|annex)",
}


def requested_labels(queries):
    found = set()
    for query in queries:
        for kind, word in LABELS.items():
            for match in re.finditer(r"\b" + word + r"\s+(\d+(?:\.\d+)*|[A-Z])\b", query, re.I):
                found.add((kind, match[1].casefold()))
    return sorted(found)


def _merge(intervals):
    merged = []
    for start, end in sorted(intervals):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    return merged


def preview_spans(text, queries, limit=1800):
    if limit <= 0 or not text:
        return []
    if len(text) <= limit:
        return [(0, len(text))]
    lines = list(re.finditer(r"[^\n]*\n|[^\n]+$", text))
    query_terms = terms(" ".join(queries))
    rows = [terms(line.group()) for line in lines]
    frequency = Counter(term for row in rows for term in row)
    candidates = []
    # Structural names have a tiny explicit multilingual vocabulary. This is
    # an exact locator (e.g. noot 1 -> Note 1), not a semantic synonym expansion.
    for kind, number in requested_labels(queries):
        pattern = r"\b" + LABELS[kind] + r"\s*[:.]?\s*" + re.escape(number) + r"\b(?!\.\d)"
        for match in re.finditer(pattern, text, re.I):
            index = next((i for i, line in enumerate(lines) if line.start() <= match.start() < line.end()), 0)
            # Start with the label, retain its following definition/list/body.
            start = lines[index].start()
            end = min(len(text), start + min(1300, limit))
            candidates.append((1000, start, end))
    for i, row in enumerate(rows):
        overlap = row & query_terms
        if not overlap:
            continue
        score = sum(1 / math.sqrt(frequency[t]) for t in overlap)
        lo, hi = max(0, i - 3), min(len(lines), i + 7)
        start, end = lines[lo].start(), lines[hi - 1].end()
        if end - start > min(1100, limit):
            start = max(start, lines[i].start() - 250)
            end = min(end, start + min(1100, limit))
        candidates.append((score, start, end))
    selected = []
    for score, start, end in sorted(candidates, key=lambda row: (-row[0], row[1])):
        proposal = _merge([*selected, (start, end)])
        if sum(b - a for a, b in proposal) + (len(proposal) - 1) * len(SEPARATOR) <= limit:
            selected = proposal
    if not selected:
        return [(0, min(limit, len(text)))]
    opening = _merge([(0, min(180, len(text))), *selected])
    if sum(b - a for a, b in opening) + (len(opening) - 1) * len(SEPARATOR) <= limit:
        selected = opening
    return selected


def contextual_preview(text, queries, limit=1800):
    return SEPARATOR.join(text[start:end] for start, end in preview_spans(text, queries, limit))
