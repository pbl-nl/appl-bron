"""Schema-aware selector previews; full source objects remain answer evidence."""
import json

from backend.pipeline.text_matching import terms


def media_preview(record, queries, limit=2800):
    """Show headers and matching rows before values disappear in JSON truncation.

    This is a deliberately incomplete selector preview, never generation context.
    Each row retains its group and its original column order. All source values,
    footnotes and multipage fragments still pass through atomic admission.
    """
    words = terms(" ".join(queries))
    fragments = record.get("fragments", [])
    lines = ["SELECTIEPREVIEW — onvolledig; de volledige bron gaat mee na selectie."]
    details, rows, notes = [], [], []
    for fragment in fragments:
        item = fragment["item"]
        page = fragment["pdf_page"]
        schema = {key: item[key] for key in
                  ("kind", "label", "title", "population", "year", "unit", "columns", "axes")
                  if item.get(key)}
        details.append(f"PDF-pagina {page}: " + json.dumps(schema, ensure_ascii=False))
        for row in item.get("rows", []) + item.get("points", []):
            text = json.dumps(row, ensure_ascii=False)
            # Match labels/groups, not coincidental numbers in cells.
            label = " ".join(str(row.get(key, "")) for key in ("label", "group", "series", "category")) if isinstance(row, dict) else text
            rows.append((len(words & terms(label)), page, text))
        for key in ("description", "footnotes", "caveats"):
            value = item.get(key)
            if value:
                notes.append(f"{key}: " + (value if isinstance(value, str) else " | ".join(map(str, value))))

    def add(text, budget):
        if sum(map(len, lines)) + len(lines) + len(text) <= budget:
            lines.append(text)
            return True
        return False

    # Prioritise the page whose row labels best match, preserving original order
    # on ties. Large unrelated table continuations cannot crowd out that page.
    best_pages = {p: max((score for score, page, _ in rows if page == p), default=0)
                  for p in [f["pdf_page"] for f in fragments]}
    for _, detail in sorted(enumerate(details), key=lambda pair: -best_pages[fragments[pair[0]]["pdf_page"]]):
        add(detail, int(limit * .55))
    for _, page, text in sorted(rows, key=lambda row: -row[0]):
        add(f"Rij/punt (p. {page}): {text}", int(limit * .82))
    for note in notes:
        add(note, limit)
    return "\n".join(lines)
