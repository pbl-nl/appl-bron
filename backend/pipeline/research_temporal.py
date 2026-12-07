"""Experimental researcher time semantics, not enabled in the live service.

Only interpretation changes. No timestamp is invented and no source publication
or version metadata is changed. Explicit cutoff controls always retain precedence.
"""
from __future__ import annotations

import re
from datetime import date, timedelta

from backend.pipeline.temporal_context import interpret_time as base_interpret, expressions
from backend.pipeline.temporal_context import temporal_instruction as base_instruction

VERSION = "research-temporal-v2"
OBSERVATION_FOR = re.compile(
    r"\b(?:cijfer\w*|gegevens|waarneming\w*|resulta\w*|raming\w*|verslagjaar|"
    r"meting\w*|inkomen\w*|data|figures?|observations?|results?|estimates?|forecast\w*)\s+(voor|for)\s*$", re.I)
ORIGINAL_VERSION = re.compile(r"\b(?:eerste publicatie|oorspronkelijke publicatie|originele versie|first edition|original (?:edition|publication|version))\b", re.I)
LATER_VERSION = re.compile(r"\b(?:pdf-versie|errat\w*|correctie\w*|herzien\w*|revised|revision|corrected)\b", re.I)
STRICT_SOURCE_SCOPE = re.compile(
    r"\b(?:alleen|uitsluitend|only|exclusively)\b[^.!?]{0,100}\b(?:vóór|voor|before|tot|uiterlijk|by|as of)\s+(?:\d|[a-z]+\s+\d)|"
    r"\b(?:wat (?:was|wisten)|what (?:was|did))\b[^.!?]{0,60}\b(?:bekend|beschikbaar|known|available|know)\b", re.I)
ANAPHORIC_TIME = re.compile(r"\b(?:die|dezelfde|deze)\s+(?:kennisstand|peildatum|datum)|\b(?:same cutoff|as of then|at that date)\b", re.I)
SOURCE_WORD = r'(?:bronnen|bronmateriaal|publicaties|sources?|publications?|evidence)'
DIRECTIVE = re.compile(r'\b(?:gebruik|raadpleeg|beperk|use|using|restrict|only|alleen|uitsluitend)\b', re.I)
NEGATIVE_AFTER = re.compile(r'\b(?:geen|no|exclude|excluding)\s+'+SOURCE_WORD+
    r'\s+(?:(?:van|gepubliceerd|published|dated)\s+)*(?:na|after)\s*$', re.I)
SOURCE_UPPER = re.compile(r'\b'+SOURCE_WORD+r'\s+'
    r'(?:(?:die|dat|which|that|van|tot|wat|beschikbaar|gepubliceerd|verschenen|available|published|dated|was|waren|were|is|are)\s+)*'
    r'(vóór|voor|before|uiterlijk|tot en met|by|as of|op)\s*$', re.I)


def explicit_source_limits(query):
    """Literal source-availability directives, not dates describing measurements."""
    limits = []
    for start, end, record in expressions(query):
        prefix = re.split(r'[.!?;\n]', query[:start])[-1][-180:]
        negative = NEGATIVE_AFTER.search(prefix)
        upper = SOURCE_UPPER.search(prefix)
        if not negative and not (upper and DIRECTIVE.search(prefix[:upper.start()])):
            continue
        exclusive = bool(not negative and upper[1].casefold() in {'vóór', 'voor', 'before'})
        cutoff = (date.fromisoformat(record['start'])-timedelta(days=1)).isoformat() if exclusive else record['end']
        limits.append({'date': record['value'], 'cutoff': cutoff, 'date_span': [start, end],
                       'kind': 'exclude_after' if negative else 'source_upper_bound'})
    return limits


def interpret_time(query, *, cutoff=None, request_date=None, history=None):
    masked, ignored = query, []
    # Resolve the grammatical role of this specific ambiguous connector. This
    # internal parsing text is never a replacement query, source or answer fact.
    for start, _, record in reversed(expressions(query)):
        match = OBSERVATION_FOR.search(query[:start])
        if match:
            a, b = match.span(1)
            ignored.append({"date": record["value"], "connector_start": a, "role": "observation_period"})
            masked = masked[:a] + "betreffende" + masked[b:]
    intent = base_interpret(masked, cutoff=cutoff, request_date=request_date)
    intent.update(version=VERSION, requested_dates=[d for _, _, d in expressions(query)],
                  observation_connectors_ignored=list(reversed(ignored)))
    if cutoff:
        return intent
    limits = explicit_source_limits(query)
    if limits:
        cutoffs = {limit['cutoff'] for limit in limits}
        resolved = next(iter(cutoffs)) if len(cutoffs) == 1 else None
        intent.update(mode='as_of', axis='publication', cutoff=resolved,
                      needs_clarification=resolved is None, explicit_source_limits=limits)
        return intent
    # A comparison can cite a later erratum as retrospective evidence without
    # pretending that its wording existed in the original edition. Explicit
    # source restrictions and direct historical-knowledge questions still win.
    if ORIGINAL_VERSION.search(query) and LATER_VERSION.search(query) and not STRICT_SOURCE_SCOPE.search(query):
        intent.update(mode="version_comparison", axis="version", cutoff=None, needs_clarification=False,
            source_policy="Later sources may describe an earlier edition retrospectively; unavailable originals remain unavailable")
        return intent
    if intent["needs_clarification"] and ANAPHORIC_TIME.search(query):
        for index in range(len(history or []) - 1, -1, -1):
            row = history[index]
            if row.get("role") != "user":
                continue
            prior = interpret_time(row.get("content", ""), request_date=request_date)
            if prior["mode"] == "as_of":
                if prior["cutoff"] and not prior["needs_clarification"]:
                    intent.update(cutoff=prior["cutoff"], needs_clarification=False,
                                  inherited_from_user_turn=index)
                # Never jump over a newer ambiguous cutoff to pick an older one.
                break
    return intent


def temporal_instruction(intent):
    if intent["mode"] == "version_comparison":
        return ("TIJDSCONTEXT (versievergelijking, geen bronbewijs): onderscheid oorspronkelijke publicatie, "
            "beschikbare revisie en erratum. Een later erratum mag de eerdere versie achteraf beschrijven; "
            "presenteer dat expliciet als latere beschrijving. Zonder oorspronkelijke versie kun je haar exacte "
            "tekst niet reconstrueren. Stel nieuwe tekst of latere kennis niet voor als destijds beschikbaar. "
            "Onderscheid publicatie, revisie, meetperiode en verwerkingstijd.\n")
    return base_instruction(intent)
