"""Source-time semantics. Storage timestamps never establish publication dates."""
from __future__ import annotations

import calendar
import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

VERSION = "temporal-v2"
MONTHS = {name: i for i, name in enumerate(
    "januari februari maart april mei juni juli augustus september oktober november december".split(), 1)}
MONTHS.update({name: i for i, name in enumerate(
    "january february march april may june july august september october november december".split(), 1)})
DATE_PATTERN = r"\b(?:19|20)\d{2}(?:-\d{2}(?:-\d{2})?)?\b"


def date_interval(value):
    """ISO partial dates retain their uncertainty; no invented January 1 fact."""
    if not isinstance(value, str):
        return None
    value = value.strip()
    if not re.fullmatch(r"\d{4}(?:-\d{2}(?:-\d{2})?)?", value):
        return None
    parts = [int(x) for x in value.split("-")]
    try:
        year, month = parts[0], parts[1] if len(parts) > 1 else 1
        start = date(year, month, parts[2] if len(parts) == 3 else 1)
        end = start if len(parts) == 3 else date(year, month, calendar.monthrange(year, month)[1]) if len(parts) == 2 else date(year, 12, 31)
    except ValueError:
        return None
    return {"value": value, "start": start.isoformat(), "end": end.isoformat(),
            "precision": {1: "year", 2: "month", 3: "day"}[len(parts)]}


def expressions(text):
    found = [(m.start(), m.end(), m.group()) for m in re.finditer(DATE_PATTERN, text)]
    for m in re.finditer(r"\b(\d{1,2})\s+(" + "|".join(MONTHS) + r")\s+((?:19|20)\d{2})\b", text, re.I):
        value = f"{m[3]}-{MONTHS[m[2].lower()]:02d}-{int(m[1]):02d}"
        found = [r for r in found if not m.start() <= r[0] < m.end()]
        found.append((m.start(), m.end(), value))
    for m in re.finditer(r"\b(" + "|".join(MONTHS) + r")\s+((?:19|20)\d{2})\b", text, re.I):
        if any(a <= m.start() < b for a, b, _ in found):
            continue
        found = [r for r in found if not m.start() <= r[0] < m.end()]
        found.append((m.start(), m.end(), f"{m[2]}-{MONTHS[m[1].lower()]:02d}"))
    return [(a, b, d) for a, b, value in sorted(found) if (d := date_interval(value))]


def interpret_time(query, *, cutoff=None, request_date=None):
    now = request_date or datetime.now(ZoneInfo("Europe/Amsterdam")).date().isoformat()
    today = date.fromisoformat(now)
    text = query.casefold()
    dates = expressions(text)
    knowledge = bool(re.search(r"\b(?:bekend|beschikbaar|gepubliceerd|wisten|known|available|published|kennis)\b", text))
    candidates = []
    for start, end, record in dates:
        prefix = text[max(0, start-75):start]
        connector = re.search(r"\b(vóór|voor|before|uiterlijk|tot en met|tot|op|per|by|as of|peildatum|in|eind)\s*$", prefix)
        if connector and (knowledge or re.search(r"\b(?:as of|peildatum|stand van kennis|kennisstand|stand per)\b", prefix)):
            # Bind the cutoff to its connector, not to an observation year that
            # happens to occur later in the question.
            weight = 1 if connector[1] == "in" else 2
            candidates.append((weight, start, record, connector[1] in {"vóór", "voor", "before"}))
    known = bool(candidates or re.search(r"\b(?:as of|peildatum|stand van kennis|kennisstand)\b", text)
                 or knowledge and re.search(r"\b(?:vandaag|gisteren|today|yesterday|nu|now)\b", text))
    mode = "as_of" if cutoff or known else "trend" if re.search(r"\b(?:trend|door de tijd|ontwikkeling door|verander\w* sinds|over time|change\w* since)\b", text) else "latest" if re.search(r"\b(?:nieuwste|recentste|meest recente|laatste|latest|most recent)\b", text) else "during" if dates else "unspecified"
    axis = "publication" if mode == "as_of" or re.search(r"\b(?:gepubliceerd|publicatie\w*|published|publication)\b", text) else "observation"
    cutoff_record = date_interval(cutoff) if cutoff else None
    if cutoff and cutoff_record is None:
        raise ValueError("Ongeldige historische peildatum; gebruik ISO jaar, maand of datum.")
    if mode == "as_of" and not cutoff_record:
        best = [c for c in candidates if c[0] == max(x[0] for x in candidates)] if candidates else []
        unambiguous = len({(c[2]["value"], c[3]) for c in best}) == 1
        chosen = best[0] if unambiguous else None
        cutoff_record = chosen[2] if chosen else date_interval((today - timedelta(days=1)).isoformat()) if not dates and re.search(r"\b(?:gisteren|yesterday)\b", text) else date_interval(now) if not dates and re.search(r"\b(?:vandaag|today|nu|now)\b", text) else None
        # 'Before 2020' means strictly before the start, 'by/as of 2020' end of year.
        if cutoff_record and chosen and chosen[3]:
            cutoff_record = date_interval((date.fromisoformat(cutoff_record["start"]) - timedelta(days=1)).isoformat())
    return {"mode": mode, "axis": axis, "cutoff": cutoff_record["end"] if cutoff_record else None,
            "requested_dates": [d for _, _, d in dates], "request_date": now,
            "needs_clarification": mode == "as_of" and cutoff_record is None,
            "version": VERSION}


def available_by(publication, intent):
    if intent["mode"] != "as_of":
        return True
    return bool(intent["cutoff"] and publication and publication["end"] <= intent["cutoff"])


def temporal_instruction(intent):
    return ("TIJDSCONTEXT (zoekafbakening, geen bronbewijs): "
            f"modus={intent['mode']}; datumsoort={intent['axis']}; peildatum={intent['cutoff'] or 'niet opgegeven'}. "
            "Onderscheid publicatiedatum, meet-/gebeurtenisperiode en verwerkingstijd. "
            "Een recent rapport kan oudere metingen beschrijven. De nieuwste bron is alleen de nieuwste "
            "binnen de geselecteerde collectie, geen garantie van actuele volledige kennis. "
            "Vergelijk tijdpunten alleen met passende populaties, definities en eenheden; "
            "meld verschillen en onbekende data. Nieuwere publicatie betekent niet automatisch correctie. "
            "Bij onbekende peildatum: vraag gericht om verduidelijking.\n")
