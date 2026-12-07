"""Source-linked citation parsing and rendering; routes live in backend/app.py."""
import re
from urllib.parse import quote


def citation_url(record):
    return "/bron?bewijs=" + quote(record["evidence_id"], safe="")


CITATIONS = re.compile(r"(?<![\\!\[])\[([0-9][0-9\s,;–—-]*)\]")
MAX_CITATION_RANGE = 100
MAX_CITATION_GROUP = 200
FENCE = re.compile(r"(?m)^[ \t]{0,3}(`{3,}|~{3,})[^\n]*(?:\n|$)")
INLINE_CODE = re.compile(r"(?<!`)(`+)(?!`)[\s\S]*?(?<!`)\1(?!`)")
MARKDOWN_LINK = re.compile(r"!?\[(?:\\.|[^\]\\]|\[[^\]]*\])*\][ \t]*(?:\((?:\\.|[^()\\]|\([^()]*\))*\)|\[[^\]\n]*\])")
REFERENCE_DEFINITION = re.compile(r"(?m)^[ \t]{0,3}\[([^\]\n]+)\]:[^\n]*(?:\n[ \t]+[^\n]*)*")
HTML_CODE = re.compile(r"<(code|pre)\b[^>]*>[\s\S]*?</\1\s*>", re.I)


def _protected_citation_spans(text):
    """Keep existing Markdown and literal code intact; do not rewrite link labels."""
    spans, offset = [], 0
    while opening := FENCE.search(text, offset):
        delimiter = opening[1]
        close = re.compile(r"(?m)^[ \t]{0,3}" + re.escape(delimiter[0]) +
                           r"{" + str(len(delimiter)) + r",}[ \t]*(?:\n|$)").search(text, opening.end())
        end = close.end() if close else len(text)
        spans.append((opening.start(), end))
        offset = end
    # Mask fenced blocks first so inline delimiters cannot pair across them.
    masked = list(text)
    for start, end in spans:
        masked[start:end] = " " * (end - start)
    remaining = "".join(masked)
    for pattern in (INLINE_CODE, HTML_CODE):
        for match in pattern.finditer(remaining):
            spans.append(match.span())
            masked[match.start():match.end()] = " " * (match.end() - match.start())
        remaining = "".join(masked)
    definitions = list(REFERENCE_DEFINITION.finditer(remaining))
    labels = {match[1].strip().casefold() for match in definitions}
    spans.extend(match.span() for match in definitions)
    for match in MARKDOWN_LINK.finditer(remaining):
        target = re.search(r"\][ \t]*\[([^\]\n]+)\]$", match[0])
        if target and re.fullmatch(r"[0-9][0-9\s,;–—-]*", target[1]) and target[1].strip().casefold() not in labels:
            # Adjacent numeric citations [1] [2] are not a reference-style link
            # unless a Markdown definition actually defines the second label.
            continue
        spans.append(match.span())
    return sorted(spans), labels


def _parse_citation_group(value):
    # A bracketed study period is not evidence numbering, even if some reference
    # happens to have the same number. Unbracketed years never match CITATIONS.
    if re.fullmatch(r"\s*(?:1[7-9]\d{2}|20\d{2}|21\d{2})\s*[-–—]\s*(?:1[7-9]\d{2}|20\d{2}|21\d{2})\s*", value):
        return [], None
    if len(value) > 4096:
        return [], "citation_group_too_long"
    result = []
    for item in re.split(r"[,;]", value):
        part = re.fullmatch(r"\s*([0-9]{1,9})(?:\s*[-–—]\s*([0-9]{1,9}))?\s*", item)
        if not part:
            return [], "invalid_citation_syntax"
        if part[2] is None:
            result.append(part[1])
        else:
            low, high = int(part[1]), int(part[2])
            if high < low or high - low + 1 > MAX_CITATION_RANGE:
                return [], "invalid_or_excessive_citation_range"
            if str(low) != part[1] or str(high) != part[2]:
                return [], "invalid_citation_syntax"
            result.extend(str(number) for number in range(low, high + 1))
        if len(result) > MAX_CITATION_GROUP:
            return [], "citation_group_too_large"
    return list(dict.fromkeys(result)), None


def _citation_groups(text):
    spans, labels = _protected_citation_spans(text)
    position = 0
    for match in CITATIONS.finditer(text):
        while position < len(spans) and spans[position][1] <= match.start():
            position += 1
        if position < len(spans) and spans[position][0] < match.end():
            continue
        if match[1].strip().casefold() in labels:
            continue
        # Conservatively leave a Markdown link untouched even if its destination
        # is malformed or contains deeper parenthesis nesting than our matcher.
        if re.match(r"[ \t]*\(", text[match.end():]):
            continue
        numbers, problem = _parse_citation_group(match[1])
        yield match, numbers, problem


def citation_ids(text):
    return {number for _, numbers, _ in _citation_groups(text) for number in numbers}


def citation_problems(text):
    return [{"citation": match[0], "reason": problem}
            for match, _, problem in _citation_groups(text) if problem]


def link_citations(text, references):
    by_id = {str(r["reference_id"]): r for r in references}
    output, position = [], 0
    for match, numbers, problem in _citation_groups(text):
        if not numbers:
            continue
        output.append(text[position:match.start()])
        result = []
        for number in numbers:
            ref = by_id.get(number)
            if ref:
                pages = ", ".join(map(str, ref.get("pages", []))) or "onbekend"
                title = f"Bron {number}: {ref['title']} · PDF-pagina {pages}".replace("\\", "\\\\").replace('"', '\\"')
                result.append(f'[{number}]({citation_url(ref)} "{title}")')
            else:
                result.append(f"(bronverwijzing ontbreekt: {number})")
        output.append(" ".join(result))
        position = match.end()
    output.append(text[position:])
    return "".join(output)






