"""Stable, small citation units over the existing chunks and original PDF words.

Splitting is lossless: concatenating the units recreates each original chunk.
Location is a separate operation. A located quote proves text location, not that
an answer's claim follows from the quoted text.
"""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path


PAGE_MARKER = re.compile(r"\[Publicatie:[^\]\n]*\|\s*PDF-pagina\s+(\d+)\]")
WORD = re.compile(r"\S+")


def normalized_word(text: str) -> str:
    return re.sub(r"\W", "", unicodedata.normalize("NFKC", text).casefold())


def lossless_ranges(text: str, target_words: int = 120, maximum_words: int = 180):
    """Prefer page, paragraph and sentence boundaries, retaining all characters."""
    if not text:
        return []
    # Page markers are kept with the following text, never as the preceding
    # citation's page claim. Document-level metadata is retained as its own unit.
    page_cuts = sorted({0, len(text), *(match.start() for match in PAGE_MARKER.finditer(text))})
    ranges = []
    for start, stop in zip(page_cuts, page_cuts[1:]):
        if start == stop:
            continue
        cursor = start
        while cursor < stop:
            words = list(WORD.finditer(text, cursor, stop))
            if len(words) <= maximum_words:
                ranges.append((cursor, stop))
                break
            # Prefer a real paragraph break, then a sentence ending. Ordinary
            # PDF line wraps are not paragraph boundaries. At most 180 words
            # are kept together when an extracted table/list has no sentences.
            lower = words[min(59, len(words)-1)].end()
            upper = words[maximum_words-1].end()
            target = words[target_words-1].end()
            paragraphs = [m.end() for m in re.finditer(r"\n[ \t\r]*\n", text[cursor:upper])
                          if cursor + m.end() >= lower]
            paragraphs = [cursor + value for value in paragraphs]
            sentences = [cursor + m.end() for m in re.finditer(r"[.!?][\"'’”)]*\s+", text[cursor:upper])
                         if cursor + m.end() >= lower]
            boundaries = paragraphs or sentences
            cut = min(boundaries, key=lambda value: (abs(value-target), value)) if boundaries else upper
            # Assign whitespace to the previous unit, so concatenation remains
            # exact and the next unit starts at a meaningful word.
            while cut < stop and text[cut].isspace():
                cut += 1
            ranges.append((cursor, cut))
            cursor = cut
    assert "".join(text[a:b] for a, b in ranges) == text
    return ranges


def text_tokens(text: str):
    text = PAGE_MARKER.sub(" ", text)
    text = re.sub(r"(?<=\w)[-\u00ad]\s*\n\s*(?=\w)", "", text)
    return [value for word in text.split() if (value := normalized_word(word))]


def page_tokens(words):
    """Token groups retain original word indices, including line hyphenation."""
    tokens, groups = [], []
    index = 0
    while index < len(words):
        indices = [index]
        text = words[index]["text"]
        while text.endswith(("-", "\u00ad")) and indices[-1]+1 < len(words):
            following = indices[-1]+1
            # Join only a line-ending hyphen, not a normal same-line dash.
            if abs(words[following]["top"] - words[indices[-1]]["top"]) < 3:
                break
            text = text[:-1] + words[following]["text"]
            indices.append(following)
        value = normalized_word(text)
        if value:
            tokens.append(value)
            groups.append(indices)
        index = indices[-1]+1
    return tokens, groups


class PassageIndex:
    def __init__(self, root, chunks, catalog):
        self.root, self.chunks = Path(root), chunks
        self.catalog = catalog
        self.manifest = list(catalog.by_id.values())
        self.documents = dict(catalog.by_file_path)
        self._docs_by_id = catalog.by_id
        provenance_path = self.root / "evidence_store/provenance.json"
        self.provenance = json.loads(provenance_path.read_text(encoding="utf-8")) if provenance_path.exists() else {}
        self._units, self._by_id, self._pages, self._located = {}, {}, {}, {}
        self._table_units = {}
        from backend.pipeline.research_table_passages import table_preserving_ranges
        for cid, chunk in chunks.items():
            mapped = catalog.document_for_chunk(chunk)
            if mapped is None:
                continue
            number, doc = mapped
            text = chunk["content"]
            parent_pages = [p["page"] for p in self.provenance.get(cid, {}).get("pages", [])]
            native = chunk["file_path"] != doc["pdf_url"] or doc.get("origin") == "upload"
            markers = [] if native else [(m.start(), int(m[1])) for m in PAGE_MARKER.finditer(text)]
            original_ranges = lossless_ranges(text)
            table_ranges = table_preserving_ranges(text)
            units = {}
            # Register both policies so saved legacy and experimental citations
            # resolve after a new index is constructed. Default selection stays
            # byte-for-byte equivalent to the original segmentation.
            for start, stop in dict.fromkeys(original_ranges + table_ranges):
                current = [page for position, page in markers if position <= start]
                if current:
                    candidates = [current[-1]]
                elif markers and start == 0 and chunk.get("chunk_order_index", 0) == 0:
                    # Synthetic catalogue metadata is useful context, but must
                    # not be represented as words printed in the PDF.
                    candidates = []
                elif markers:
                    candidates = [p for p in parent_pages if p < markers[0][1]]
                    # Small page tails may have been omitted by the older
                    # whole-chunk locator's minimum-word threshold. The next
                    # explicit page marker still identifies the preceding
                    # page as a candidate; only matching original words are
                    # ever highlighted there.
                    if not candidates and markers[0][1] > 1:
                        candidates = [markers[0][1] - 1]
                else:
                    candidates = parent_pages
                body = text[start:stop]
                pdf_hash = doc.get("sha256") or f"document-{number}"
                identity = "\0".join(["passage-v1", cid, str(start), str(stop), pdf_hash, body])
                pid = "passage-" + hashlib.sha256(identity.encode("utf-8")).hexdigest()[:28]
                unit = {"evidence_id": pid, "text": body, "parent_chunk_id": cid,
                        "document": number, "title": doc["title"], "file_path": doc["pdf_url"],
                        "pages": sorted(set(candidates)), "start": start, "end": stop,
                        "word_count": len(body.split()), "pdf_sha256": doc.get("sha256"),
                        "page_search": native and not candidates}
                units[(start, stop)] = unit
                self._by_id[pid] = unit
            self._units[cid] = [units[r] for r in original_ranges]
            self._table_units[cid] = [units[r] for r in table_ranges]

    def split_chunk(self, cid, *, preserve_tables=False):
        units = self._table_units if preserve_tables else self._units
        return [dict(unit) for unit in units.get(cid, [])]

    def _document_pages(self, number):
        if number not in self._pages:
            pages = self.catalog.word_pages(number)
            expected = self._docs_by_id[number].get("sha256")
            if pages and any(page.get("pdf_sha256") != expected for page in pages):
                raise ValueError("De woordcoördinaten horen bij een andere PDF-versie.")
            self._pages[number] = [(page, *page_tokens(page["words"])) for page in pages]
        return self._pages[number]

    def get(self, evidence_id):
        unit = self._by_id.get(evidence_id)
        if unit is None:
            return None
        if evidence_id in self._located:
            return self._located[evidence_id]
        tokens = text_tokens(unit["text"])
        pages = self._document_pages(unit["document"])
        locations = []
        candidate_pages = range(1, len(pages)+1) if unit.get("page_search") else unit["pages"]
        for number in candidate_pages:
            if not 1 <= number <= len(pages):
                continue
            page, original_tokens, groups = pages[number-1]
            matches = SequenceMatcher(None, tokens, original_tokens, autojunk=False).get_matching_blocks()
            matched = {index for block in matches if block.size >= 4
                       for offset in range(block.b, block.b+block.size) for index in groups[offset]}
            # Do not highlight isolated overlapping words or a generic heading.
            minimum = min(12, max(4, len(tokens)//2))
            if unit.get("page_search"):
                minimum = max(minimum, min(30, len(tokens)*.2))
            if len(matched) < minimum:
                continue
            words = page["words"]
            # Word boxes intentionally do not span line gaps, separate columns
            # or intervening words that were never part of a matched run.
            rectangles = [[words[i]["x0"], words[i]["top"], words[i]["x1"], words[i]["bottom"]]
                          for i in sorted(matched)]
            fragments = [" ".join(words[index]["text"]
                                  for offset in range(block.b, block.b+block.size)
                                  for index in groups[offset])
                         for block in matches if block.size >= 4]
            locations.append({"page": number, "width": page["width"], "height": page["height"],
                "rectangles": rectangles, "matched_words": len(matched),
                "quote": " … ".join(fragments), "quote_fragments": fragments})
        if unit.get("page_search") and locations:
            best = max(item["matched_words"] for item in locations)
            locations = [item for item in locations if item["matched_words"] >= best*.35]
        located_pages = {item["page"] for item in locations}
        # A valid page is still useful when text alignment failed. It is never
        # shown with the broad parent-chunk highlight as a misleading fallback.
        for number in unit["pages"]:
            if number not in located_pages:
                locations.append({"page": number, "rectangles": [], "matched_words": 0, "quote": ""})
        result = {**unit, "kind": "text", "granularity": "passage", "pages": sorted(locations, key=lambda p: p["page"]),
            "status": "normalized_word_runs" if located_pages else "page_only" if unit["pages"] else "unresolved",
            "matched_words": sum(item["matched_words"] for item in locations),
            "exact_quote": "\n\n".join(item["quote"] for item in locations if item["quote"]),
            "source_text": unit["text"], "location_note": "Markering van teruggevonden bronwoorden; geen automatische inhoudelijke goedkeuring van de uitspraak."}
        self._located[evidence_id] = result
        return result
