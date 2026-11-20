"""Scoped conversation context and honest per-request token accounting."""
import os
import re

MODEL_CAPACITY = 1_050_000
MODEL_SOURCE = "https://developers.openai.com/api/docs/models/gpt-6-luna"
OUTPUT_RESERVE = 16_384
SAFETY_RESERVE = 8_192


def context_info(model="gpt-6-luna"):
    configured = os.environ.get("SCP_CONTEXT_WINDOW_TOKENS")
    limit = int(configured) if configured else MODEL_CAPACITY if model == "gpt-6-luna" else None
    if limit is not None and limit < OUTPUT_RESERVE + SAFETY_RESERVE:
        raise ValueError("Het ingestelde contextvenster is te klein voor de antwoordreserve.")
    return {"model": model, "context_window_tokens": limit,
        "context_window_source": "Lokale configuratie SCP_CONTEXT_WINDOW_TOKENS" if configured else MODEL_SOURCE,
        "context_window_verified_at": "2026-10-26", "output_reserve_tokens": OUTPUT_RESERVE,
        "history_budget_tokens": max(0, limit - OUTPUT_RESERVE - SAFETY_RESERVE - 24000 - 2000) if limit else 48000,
        "usage_scope": "Huidige modelaanroep: meegenomen gesprek, instructies, bronnen en antwoord; geen cumulatieve API-kosten."}


def message_tokens(tokenizer, messages):
    # Provider formatting is model-dependent: local numbers are estimates until
    # the real API usage arrives. Margin protects the final context allocation.
    return 3 + sum(6 + len(tokenizer.encode(m["content"])) for m in messages)


def clean_assistant(text):
    text = re.split(r"\n\s*\*\*(?:Bronpassages|Bronnen)\*\*", text, maxsplit=1)[0]
    # Canonical citation links include an optional accessible title. A closing
    # parenthesis inside that quoted title is not the end of the Markdown link.
    text = re.sub(r'''\[\d+\]\([^\s)]*(?:\s+(?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'))?\s*\)''', "", text)
    return re.sub(r"\[\d+(?:\s*[,;]\s*\d+)*\]", "", text).strip()


def prepare_history(history, document_ids, all_ids, tokenizer, budget, corpus_version=None, known_ids=None):
    allowed = set(all_ids if document_ids is None else document_ids)
    valid_ids = set(all_ids if known_ids is None else known_ids)
    messages, excluded = [], 0
    for item in history or []:
        if not isinstance(item, dict):
            raise ValueError("Een gespreksbericht moet rol en tekst bevatten.")
        role, content = item.get("role"), item.get("content")
        if role not in {"user", "assistant"} or not isinstance(content, str):
            raise ValueError("Gespreksgeschiedenis mag alleen gebruikers- en assistenttekst bevatten.")
        if not content.strip(): continue
        if role == "assistant":
            prior = item.get("document_ids")
            if prior is not None and (not isinstance(prior, list) or any(type(n) is not int or n not in valid_ids for n in prior)):
                raise ValueError("De eerdere bronselectie is ongeldig.")
            prior_scope = set(all_ids if prior is None else prior)
            changed_corpus = bool(corpus_version and item.get("corpus_version") and item["corpus_version"] != corpus_version)
            if not prior_scope <= allowed or changed_corpus:
                content = "[Eerder antwoord buiten de huidige bronselectie of indexversie weggelaten. Gebruik de eerdere gebruikersvraag alleen om verwijzingen te begrijpen.]"
                excluded += 1
            else:
                content = clean_assistant(content)
        messages.append({"role": role, "content": content})
    original_count, dropped = len(messages), 0
    while messages and message_tokens(tokenizer, messages) > budget:
        messages.pop(0)
        dropped += 1
        # Drop an entire oldest conversational turn, never leave an answer
        # without its preceding user question after budget trimming.
        while messages and messages[0]["role"] != "user":
            messages.pop(0)
            dropped += 1
    return messages, {"history_truncated": dropped > 0, "dropped_history_messages": dropped,
        "excluded_history_messages": excluded, "history_messages_received": original_count,
        "history_messages_used": len(messages), "history_budget_tokens": budget}


def estimate_usage(tokenizer, model, query, history, instructions="", evidence="", history_info=None, evidence_budget=24000):
    info = context_info(model)
    question_tokens = len(tokenizer.encode(query))
    history_tokens = message_tokens(tokenizer, history) if history else 0
    instruction_tokens = len(tokenizer.encode(instructions))
    evidence_tokens = len(tokenizer.encode(evidence))
    total = question_tokens + history_tokens + instruction_tokens + evidence_tokens + 15
    return {**info, **(history_info or {}), "input_tokens": total, "history_tokens": history_tokens,
        "question_tokens": question_tokens, "instruction_tokens": instruction_tokens,
        "evidence_tokens": evidence_tokens, "evidence_budget_tokens": evidence_budget,
        "output_tokens": 0, "request_total_tokens": total, "estimated": True,
        "source_context_pending": not bool(evidence), "estimate_method": "lokale tokenizer; berichtopmaak geschat"}


class RequestUsage:
    def __init__(self): self.usage = None

    def add_usage(self, usage):
        # Some provider responses omit usage. The upstream adapter translates
        # that absence into three zeroes; it is not a measured zero-token call.
        # Keep the honest local estimate unless a complete usable count arrives.
        keys = ("prompt_tokens", "completion_tokens", "total_tokens")
        if not isinstance(usage, dict) or any(type(usage.get(key)) is not int for key in keys):
            return
        if usage["prompt_tokens"] <= 0 or usage["completion_tokens"] < 0:
            return
        if usage["total_tokens"] != usage["prompt_tokens"] + usage["completion_tokens"]:
            return
        # Retain cached-input and reasoning details when supplied. Reasoning is
        # a subset of completion tokens, not an extra billable token category.
        self.usage = dict(usage)

    def apply(self, estimate, tokenizer, answer):
        if self.usage is not None:
            return {**estimate, "input_tokens": self.usage["prompt_tokens"],
                "output_tokens": self.usage["completion_tokens"], "request_total_tokens": self.usage["total_tokens"],
                "estimated": False, "source_context_pending": False,
                "api_usage": self.usage,
                "estimate_method": "API-gebruik; uitsplitsing per onderdeel blijft lokaal geschat"}
        output = len(tokenizer.encode(answer))
        return {**estimate, "output_tokens": output, "request_total_tokens": estimate["input_tokens"] + output,
                "estimated": True}


def select_relevant_history(history, query, tokenizer, budget=3000):
    """Keep recent complete turns and retrieve older user constraints on demand.

    Input must already have passed source-scope sanitization. Earlier assistant
    claims remain hints, never source evidence. This is an auditable lexical
    policy, not a promise to resolve every ambiguous antecedent.
    """
    from backend.pipeline.text_matching import terms
    turns = []
    for index, message in enumerate(history or []):
        if message["role"] == "user":
            turns.append([])
        if turns:
            turns[-1].append((index, message))
    query_terms = set(terms(query))
    references = bool(re.search(r"\b(?:die|dat|dit|deze|daar|zelfde|eerder|those|that|them|earlier|same)\b", query, re.I))
    constraints = re.compile(r"\b(?:alleen|uitsluitend|beperk|zonder|niet|geen|peildatum|vóór|voorheen|only|exclude|without|as of)\b", re.I)
    ranking = []
    for i, turn in enumerate(turns):
        user = turn[0][1]["content"]
        overlap = len(query_terms & set(terms(user)))
        score = 10000 + i if i >= len(turns)-2 else overlap * 10 + int(references and bool(constraints.search(user))) * 100 + i / max(1, len(turns))
        if i >= len(turns)-2 or overlap or references and constraints.search(user):
            ranking.append((score, i, turn))
    kept, indexes, dropped_large = [], [], []
    for _, i, turn in sorted(ranking, reverse=True):
        trial = sorted(kept + turn)
        if message_tokens(tokenizer, [m for _, m in trial]) <= budget:
            kept = trial
            indexes.append(i)
        else:
            # An oversized old answer must not suppress the user's constraint.
            user_only = [turn[0]]
            trial = sorted(kept + user_only)
            if message_tokens(tokenizer, [m for _, m in trial]) <= budget:
                kept = trial
                indexes.append(i)
            else:
                dropped_large.append(i)
    selected = [m for _, m in kept]
    return selected, {"policy": "recent_plus_relevant_user_constraints_v1", "budget_tokens": budget,
        "tokens": message_tokens(tokenizer, selected), "received_messages": len(history or []),
        "kept_message_indexes": [i for i, _ in kept], "older_turns_retrieved": sorted(i for i in indexes if i < len(turns)-2),
        "budget_excluded_turns": sorted(dropped_large), "reference_detected": references,
        "limitation": "Lexical retrieval can miss implicit old constraints; unresolved referents require clarification."}
