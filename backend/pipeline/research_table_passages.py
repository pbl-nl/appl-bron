"""Experimental lossless boundaries for compact, explicitly closed numeric tables.

This recognizes text structure only. It cannot establish column semantics, note
links, full header completeness, or source correctness. Unsupported structures
retain the ordinary splitter; no reconstructed labels are added to source text.
"""
from __future__ import annotations

import re

VERSION = 'compact-table-boundaries-v1'
CAPTION = re.compile(r'^\s*(?:Tabel|Table)\s+\d+(?:\.\d+)*\b', re.I)
NUMBER = re.compile(r'^[−–-]?\d+(?:[.,]\d+)*%?$')
STUB = re.compile(r'^\d+\+?$')
TOTAL = re.compile(r'^(?:tot\.?|totaal|total)$', re.I)
BARRIER = re.compile(r'^\s*(?:\[Publicatie:|Figuur\s|Figure\s|PBL\s*\|)', re.I)


def compact_table_spans(text, maximum_words=180):
    """Return exact candidate offsets, never a claim of semantic table binding.

    Deliberately narrow: caption, at least two header lines, >=2 complete numeric
    rows with a numeric stub, and a same-width total row. No blank lines, figures,
    new captions or page markers may intervene. Open/chunk-truncated tables,
    wrapped data rows and nonnumeric row labels are unsupported in v1.
    """
    lines = []
    offset = 0
    for line in text.splitlines(keepends=True):
        lines.append((offset, offset + len(line), line.strip()))
        offset += len(line)
    spans = []
    for i, (start, _, caption) in enumerate(lines):
        if not CAPTION.match(caption):
            continue
        header_lines, header_words, rows, width = 0, 0, 0, None
        for _, stop, line in lines[i + 1:]:
            if not line or CAPTION.match(line) or BARRIER.match(line):
                break
            words = line.split()
            numeric = len(words) >= 4 and all(NUMBER.fullmatch(w) for w in words[1:])
            data = numeric and bool(STUB.fullmatch(words[0]))
            total = numeric and bool(TOTAL.fullmatch(words[0]))
            if data or total:
                if header_lines < 2 or (width is not None and len(words) != width):
                    break
                width = len(words)
                if total:
                    # A total followed by more numeric rows is not a verified end.
                    next_line = next((s for a, _, s in lines if a == stop), '')
                    tail = next_line.split()
                    more_rows = bool(tail and (STUB.fullmatch(tail[0]) or TOTAL.fullmatch(tail[0]))
                                     and len(tail) >= 4 and all(NUMBER.fullmatch(w) for w in tail[1:]))
                    count = len(text[start:stop].split())
                    if rows >= 2 and count <= maximum_words and not more_rows:
                        spans.append({'start': start, 'end': stop, 'word_count': count,
                                      'caption_line': caption, 'numeric_rows': rows,
                                      'status': 'closed_numeric_block', 'semantic_binding': 'unavailable'})
                    break
                rows += 1
            elif rows:
                break
            else:
                header_lines += 1
                header_words += len(words)
                if header_lines > 8 or header_words > 80:
                    break
    return spans


def table_preserving_ranges(text, target_words=120, maximum_words=180):
    from backend.pipeline.passage_units import lossless_ranges

    spans = compact_table_spans(text, maximum_words)
    ranges, cursor = [], 0
    for span in spans:
        start, stop = span['start'], span['end']
        if start < cursor:
            continue
        ranges.extend((cursor + a, cursor + b) for a, b in
                      lossless_ranges(text[cursor:start], target_words, maximum_words))
        ranges.append((start, stop))
        cursor = stop
    ranges.extend((cursor + a, cursor + b) for a, b in
                  lossless_ranges(text[cursor:], target_words, maximum_words))
    assert ''.join(text[a:b] for a, b in ranges) == text
    return ranges
