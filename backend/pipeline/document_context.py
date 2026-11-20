"""Deterministic source context, separate from immutable chunks and citations.

Builds document-local heading ranges and explicit dependency links. Uncertain
layout is left unresolved; no language-model output is treated as source text.
"""
from __future__ import annotations

from collections import Counter, defaultdict
import hashlib
import json
import re
from pathlib import Path
import statistics

from backend.pipeline.temporal_context import date_interval, expressions

VERSION = "document-context-v3"
PAGE = re.compile(r"\[Publicatie:[^\]\n]*\|\s*PDF-pagina\s+(\d+)\]|\[Page\s+(\d+)\]", re.I)
NUMBERED = re.compile(r"^\s*(\d+(?:\.\d+){0,4})[.)]?\s+([^\n]{3,115})$")
NAMED = re.compile(r"^\s*(?:bijlage|appendix|hoofdstuk|chapter)\s+([A-Z0-9]+)\s*[:.\-]?\s*(.{0,100})$", re.I)
ROLE = re.compile(r"^(?:samenvatting|conclusies?|inleiding|methoden?|onderzoeksmethoden|onderzoeksopzet|beperkingen|resultaten|discussie|summary|conclusions?|introduction|methods?|limitations|results|discussion)\s*$", re.I)
REFERENCE = re.compile(r"\b(?:zie|see|vgl\.?|refer to|beschreven in|described in)\s+(?:ook\s+|also\s+)?(tabel|table|figuur|figure|hoofdstuk|chapter|paragraaf|section|bijlage|appendix|§)\s*(\d+(?:\.\d+)*|[A-Z])\b", re.I)
LABEL = re.compile(r"^\s*(tabel|table|figuur|figure)\s+(\d+(?:\.\d+)*)\b", re.I)
KINDS = {"tabel": "table", "table": "table", "figuur": "figure", "figure": "figure",
         "hoofdstuk": "section", "chapter": "section", "paragraaf": "section", "section": "section",
         "bijlage": "appendix", "appendix": "appendix"}
KINDS["§"] = "section"
OBSERVATION = re.compile(r"\b(?:dataverzameling|veldwerk|meetperiode|onderzoeksperiode|enqu[eê]te afgenomen|data (?:were )?collected|fieldwork|survey period|observation period)\b[^\n.!?]{0,160}", re.I)


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def _outline_anchor(row, cid, offset):
    parsed = heading(row['first_line'])
    label = parsed['label'] if parsed else 'outline:'+str(row['index'])
    numeric = re.match(r'^\s*(\d+(?:\.\d+)*)[.)]?(?:\s+|$)', row['source_heading'])
    bookmark_number = re.match(r'^\s*(\d+(?:\.\d+)*)[.)]?(?:\s+|$)', row['outline_title'])
    canonical = lambda value: '.'.join(str(int(part)) for part in value.split('.'))
    if label.startswith('section:'):
        label = 'section:'+canonical(label.split(':',1)[1])
    elif numeric and bookmark_number and canonical(numeric[1]) == canonical(bookmark_number[1]):
        label = 'section:'+canonical(numeric[1])
    return {'label':label,'depth':row['outline_depth'],'text':row['source_heading'].strip(),
            'chunk_id':cid,'start':offset,'end':offset+len(row['source_heading']),
            'page':row['page'],'detection':'verified_pdf_outline','outline_index':row['index']}


def heading(line):
    clean = line.strip()
    # Contents entries, numbered sentences, numeric tables and page furniture.
    if len(clean.split()) > 15 or re.search(r"\.{2,}|\t|\s{3,}\d+\s*$", clean):
        return None
    match = NUMBERED.match(clean)
    if match and re.match(r"[A-ZÀ-Ý]", match[2]) and not re.search(r"[.;!]$|\b\d+(?:[.,]\d+)?\s*%|\s\d{1,3}$", match[2]):
        return {"label": "section:" + match[1], "depth": match[1].count(".") + 1, "text": clean}
    match = NAMED.match(clean)
    if match and not re.search(r"\s\d{1,3}$", clean):
        kind = "appendix" if re.match(r"(?:bijlage|appendix)\b", clean, re.I) else "section"
        return {"label": kind + ":" + match[1].casefold(), "depth": 1, "text": clean}
    if ROLE.match(clean):
        return {"label": "named:" + clean.casefold(), "depth": 1, "text": clean}
    return None


def layout_heading_lines(root, documents):
    """Use existing hash-bound PDF word heights; never regenerate source files.

    The modal word height approximates body type. Larger numbered heading lines
    can distinguish real sections from same-text table-of-contents entries.
    Where word geometry is unavailable the conservative textual fallback remains
    explicitly a heuristic. No font semantics are claimed from height alone.
    """
    output = {}
    for number, doc in documents.items():
        path = Path(root)/"evidence_store"/f"doc{number:02d}-words.json"
        if not path.exists():
            continue
        pages = json.loads(path.read_text(encoding="utf-8"))
        if not pages or any(p.get("pdf_sha256") != doc.get("sha256") for p in pages):
            continue
        heights = Counter(round((w["bottom"]-w["top"])*2)/2 for p in pages for w in p["words"] if re.search(r"[A-Za-zÀ-ÿ]", w["text"]))
        if not heights:
            continue
        body = heights.most_common(1)[0][0]
        candidates = defaultdict(list)
        for page_num, page in enumerate(pages, 1):
            lines = []
            for word in sorted(page["words"], key=lambda w: (w["top"], w["x0"])):
                existing = next((line for line in reversed(lines[-8:]) if abs(line[0]["top"]-word["top"]) < 2), None)
                if existing is None:
                    lines.append([word])
                else:
                    existing.append(word)
            for words in lines:
                words.sort(key=lambda w: w["x0"])
                text = " ".join(w["text"] for w in words).strip()
                height = statistics.median(w["bottom"]-w["top"] for w in words)
                if heading(text) and height >= body*1.08:
                    candidates[re.sub(r"\s+", " ", text)].append(page_num)
        # Empty geometry evidence does not justify rejecting all headings in a
        # document with uniform type. Expose the fallback in the audit instead.
        if candidates:
            output[number] = dict(candidates)
    return output


class DocumentContext:
    def __init__(self, chunks, documents, chunk_documents, media=None, layout=None, layout_detection='word_layout', verified_headings=None):
        self.chunks, self.documents = chunks, documents
        self.chunk_documents = chunk_documents
        self.records, self.labels, self.aliases = {}, defaultdict(list), defaultdict(list)
        verified_by_page, outline_barriers = {}, {}
        for number, packet in (verified_headings or {}).items():
            packet_hash = packet.get('pdf_sha256')
            if (not isinstance(packet_hash, str) or not packet_hash.strip()
                or number not in documents or packet_hash != documents[number].get('sha256')):
                raise ValueError('Geverifieerde koppen horen bij een andere PDF-versie.')
            by_page = defaultdict(list)
            for row in packet.get('verified', []):
                if (type(row.get('page')) is not int or type(row.get('outline_depth')) is not int
                    or not 1 <= row['outline_depth'] <= 12 or not isinstance(row.get('source_heading'), str)
                    or not row['source_heading'].strip() or not isinstance(row.get('ancestor_indices'),list)):
                    raise ValueError('Ongeldige geverifieerde bronkop.')
                by_page[row['page']].append(row)
            # An absent/unusable outline never disables the existing fallback.
            if by_page:
                verified_by_page[number] = by_page
                outline_barriers[number] = {row['page']:row for row in packet.get('scope_barriers',[])}
        label_locations = {}
        self.publications = {n: date_interval(doc.get("publication_date") or doc.get("date")) for n, doc in documents.items()}
        groups = defaultdict(list)
        for cid, number in chunk_documents.items():
            if cid in chunks:
                groups[number].append(cid)
        for number, ids in groups.items():
            ids.sort(key=lambda cid: (chunks[cid].get("chunk_order_index", 10**9), cid))
            # Bookmark ancestry is independent of PDF extraction stream order.
            # Resolve exact source anchors first, including parents printed above
            # their children but extracted later. Unmatched ancestors stay unknown.
            outline_locations, canonical_outline = {}, {}
            if number in verified_by_page:
                probe_page = None
                for cid in ids:
                    text = chunks[cid]['content']; offset = 0
                    for raw in text.splitlines(keepends=True):
                        page = PAGE.search(raw)
                        if page: probe_page = int(page[1] or page[2])
                        matches = [row for row in verified_by_page[number].get(probe_page,[])
                                   if text.startswith(row['source_heading'],offset)]
                        if len(matches) == 1:
                            row = matches[0]
                            anchor = _outline_anchor(row,cid,offset)
                            outline_locations[(cid,offset)] = (row,anchor)
                            canonical_outline.setdefault(row['index'],anchor)
                        offset += len(raw)
            repetitions = Counter(line.strip() for cid in ids for line in set(chunks[cid]["content"].splitlines()) if line.strip())
            stack, active_page, uncertainty = [], None, None
            for index, cid in enumerate(ids):
                text = chunks[cid]["content"]
                boundaries, refs, observations = [], [], []
                offset = 0
                for raw in text.splitlines(keepends=True):
                    scope_reset = False
                    page = PAGE.search(raw)
                    if page:
                        active_page = int(page[1] or page[2])
                        if active_page in outline_barriers.get(number,{}):
                            stack = []
                            uncertainty = outline_barriers[number][active_page]
                            scope_reset = True
                    candidate = heading(raw)
                    verified = None
                    if number in verified_by_page:
                        location = outline_locations.get((cid,offset))
                        verified = location[0] if location else None
                        candidate = None
                        if verified:
                            candidate = dict(location[1])
                    elif candidate and number in (layout or {}):
                        matching_pages = layout[number].get(re.sub(r"\s+", " ", raw.strip()), [])
                        if not matching_pages or active_page is not None and active_page not in matching_pages:
                            candidate = None
                    if candidate and (verified or repetitions[raw.strip()] < max(3, len(ids) // 3)):
                        label = (number, candidate["label"])
                        anchor = dict(candidate) if verified else {**candidate, "chunk_id": cid, "start": offset,
                                  "end": offset + len(raw.rstrip()), "page": active_page,
                                  "detection": layout_detection if number in (layout or {}) else "numbered_text_heuristic"}
                        if verified:
                            stack = [dict(canonical_outline[i]) for i in verified['ancestor_indices'] if i in canonical_outline]
                            missing = [i for i in verified['ancestor_indices'] if i not in canonical_outline]
                            uncertainty = {'unverified_ancestor_indices':missing} if missing else None
                        else:
                            while stack and stack[-1]["depth"] >= candidate["depth"]:
                                stack.pop()
                        stack.append(anchor)
                        location = (number, candidate["label"], active_page, candidate["text"])
                        if active_page is not None and location in label_locations:
                            # Same original heading duplicated by chunk overlap.
                            anchor["canonical_source_id"] = label_locations[location]
                        elif not self.labels[label] or self.labels[label][-1] != cid:
                            self.labels[label].append(cid)
                            if active_page is not None:
                                label_locations[location] = cid
                    if not boundaries or candidate or scope_reset:
                        boundaries.append({"start": offset, "heading_path": [dict(h) for h in stack],
                                           **({'structure_uncertainty':dict(uncertainty)} if uncertainty else {})})
                    caption = LABEL.match(raw)
                    if caption:
                        key = (number, KINDS[caption[1].lower()] + ":" + caption[2])
                        location = (*key, active_page, raw.strip())
                        if active_page is None or location not in label_locations:
                            self.labels[key].append(cid)
                            if active_page is not None:
                                label_locations[location] = cid
                    for m in REFERENCE.finditer(raw):
                        label = KINDS[m[1].lower()] + ":" + m[2].casefold()
                        if number in verified_by_page and label.startswith('section:') and m[2][0].isdigit():
                            label = 'section:'+'.'.join(str(int(part)) for part in m[2].split('.'))
                        refs.append({"label": label,
                                     "text": m[0], "start": offset + m.start(), "end": offset + m.end()})
                    for m in OBSERVATION.finditer(raw):
                        dates = expressions(m[0])
                        observations.append({"expression": m[0], "dates": [d for _, _, d in dates],
                                             "chunk_id": cid, "start": offset + m.start(), "end": offset + m.end()})
                    for m in re.finditer(r"\b([A-Za-zÀ-ÿ][A-Za-zÀ-ÿ \-]{5,85})\s+\(([A-Z][A-Z0-9]{1,8})\)", raw):
                        self.aliases[number].append({"alias": m[2], "expansion": m[1].strip(), "chunk_id": cid})
                    offset += len(raw)
                self.records[cid] = {"document_id": number, "parent_chunk_id": cid,
                    "source_hash": fingerprint(text), "document_version_id": documents[number].get("sha256"),
                    "publication": self.publications[number], "publication_source": "catalog" if self.publications[number] else "unknown",
                    "boundaries": boundaries, "observations": observations, "references": refs,
                    "previous": ids[index-1] if index else None, "next": ids[index+1] if index+1 < len(ids) else None,
                    "ingested_at": chunks[cid].get("create_time"), "indexed_at": chunks[cid].get("update_time"),
                    "extraction": VERSION}
        for mid, record in (media or {}).items():
            number = next((n for n, d in documents.items() if d.get("pdf_url") == record.get("pdf_url")), None)
            for label in record.get("display_labels", record.get("labels", [])):
                m = re.search(r"(tabel|table|figuur|figure)\s+(\d+(?:[. ]\d+)*)", label, re.I)
                if number and m:
                    self.labels[(number, KINDS[m[1].lower()] + ":" + m[2].replace(" ", "."))].append(mid)
        for record in self.records.values():
            for ref in record["references"]:
                targets = list(dict.fromkeys(self.labels.get((record["document_id"], ref["label"]), [])))
                media_targets = [t for t in targets if t in (media or {})]
                # A single intact table is a better exact target than several
                # flattened occurrences of its caption across overlapping text.
                if len(media_targets) == 1:
                    targets = media_targets
                ref.update(targets=targets, status="resolved" if len(targets) == 1 else "ambiguous" if targets else "unavailable")
        self.version = fingerprint({"schema": VERSION, "records": self.records,
                                    "documents": {n: {k: d.get(k) for k in ("title", "date", "publication_date", "sha256")} for n, d in documents.items()}})

    def at(self, cid, offset=0):
        record = self.records[cid]
        applicable = [b for b in record["boundaries"] if b["start"] <= offset]
        path = applicable[-1]["heading_path"] if applicable else []
        return {**record, "heading_path": path,
                **({'structure_uncertainty':applicable[-1]['structure_uncertainty']}
                   if applicable and applicable[-1].get('structure_uncertainty') else {})}

    def compact(self, cid, offset=0, *, provenance=True):
        record = self.at(cid, offset)
        publication = record["publication"]
        path = record["heading_path"]
        compact = {"document": record["document_id"], "published": publication["value"] if publication else "unknown",
                   "section": " > ".join(h["text"] for h in path)[-260:]}
        if record["observations"]:
            compact["observations"] = [o["expression"] for o in record["observations"]][:2]
        if record.get('structure_uncertainty'):
            compact['structure_uncertainty'] = record['structure_uncertainty']
        if provenance:
            compact["section_sources"] = list(dict.fromkeys(h["chunk_id"] for h in path))
        return compact

    def search_text(self, cid):
        record = self.records[cid]
        headings = list(dict.fromkeys(h["text"] for b in record["boundaries"] for h in b["heading_path"]))
        return "\n".join(headings)

    def dependencies(self, cid, allowed_text, allowed_media, *, antecedent=False):
        """Only exact, unambiguous references; every target remains scope checked."""
        record = self.records[cid]
        text, media, unresolved = [], [], []
        for ref in record["references"]:
            targets = ref["targets"]
            if ref["status"] == "resolved" and targets[0] in allowed_text | allowed_media:
                (media if targets[0] in allowed_media else text).append(targets[0])
            else:
                unresolved.append({**ref, "status": "outside_scope" if targets and all(t not in allowed_text | allowed_media for t in targets) else ref["status"]})
        if antecedent and record["previous"] in allowed_text:
            previous = self.chunks[record["previous"]]
            current = self.chunks[cid]
            a, b = previous.get("chunk_order_index"), current.get("chunk_order_index")
            if type(a) is int and type(b) is int and b-a == 1:
                text.append(record["previous"])
        return {"text_ids": list(dict.fromkeys(t for t in text if t != cid)),
                "media_ids": list(dict.fromkeys(media)), "unresolved": unresolved}

    def export(self):
        return {"schema": VERSION, "version": self.version, "records": self.records,
                "aliases": dict(self.aliases), "documents": {n: {"title": d["title"], "publication": self.publications[n], "sha256": d.get("sha256")} for n, d in self.documents.items()}}
