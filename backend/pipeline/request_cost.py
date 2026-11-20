"""Whole-request usage ledger, distinct from an individual context window."""
from __future__ import annotations

import json
from pathlib import Path


def normalize_call(stage, value, model=None):
    api = value.get("api_usage")
    known = isinstance(api, dict) and type(api.get("prompt_tokens")) is int and api["prompt_tokens"] > 0
    if known:
        input_tokens, output_tokens = api["prompt_tokens"], api.get("completion_tokens", 0)
    else:
        input_tokens = value.get("input_tokens", value.get("input_tokens_estimate"))
        output_tokens = value.get("output_tokens", value.get("output_tokens_estimate"))
    cached = (api.get("prompt_tokens_details") or {}).get("cached_tokens") if known else None
    reasoning = (api.get("completion_tokens_details") or {}).get("reasoning_tokens") if known else None
    return {"stage": stage, "model": model, "input_tokens": input_tokens, "output_tokens": output_tokens,
            "cached_input_tokens": cached, "reasoning_tokens_included_in_output": reasoning,
            "estimated": not known, "usage_available": input_tokens is not None and output_tokens is not None,
            "seconds": value.get("seconds"), "api_usage": api}


def price_call(call, rates):
    if not call["usage_available"] or not isinstance(rates, dict):
        return None
    if any(type(rates.get(k)) not in (float, int) for k in ("input_per_million", "output_per_million")):
        return None
    cached = call["cached_input_tokens"]
    # Without cache breakdown use the full input rate and label the estimate.
    cached_rate = rates.get("cached_input_per_million")
    if cached is None or type(cached_rate) not in (float, int):
        cached, cached_rate = 0, rates["input_per_million"]
    cached = max(0, min(cached, call["input_tokens"]))
    return ((call["input_tokens"]-cached)*rates["input_per_million"] + cached*cached_rate +
            call["output_tokens"]*rates["output_per_million"])/1_000_000


def request_cost(case, generation, root=None, prices=None):
    retrieval = case.get("retrieval", {})
    model = case.get("model")
    calls = [normalize_call(c.get("stage", "retrieval"), c, model) for c in retrieval.get("call_usage", [])]
    calls.append(normalize_call("generation", generation, model))
    review = case.get("answer_review", {})
    if review.get("review_call_count") or review.get("usage", {}).get("api_usage"):
        calls.append(normalize_call("review", review.get("usage", {}), model))
    ledger = case.get("request_ledger")
    if ledger is not None:
        calls = [{**normalize_call(c["stage"], c, model), "status": c["status"],
                  "reserved_tokens": c["reserved_tokens"], "usage_unknown": c.get("usage_unknown", False)}
                 for c in ledger["calls"]]
    embeddings = retrieval.get("context_audit", {}).get("embedding_calls", [])
    if prices is None and root:
        path = Path(root)/"provider-prices.json"
        if path.exists():
            prices = json.loads(path.read_text(encoding="utf-8"))
    rates = (prices or {}).get("models", {}).get(model)
    amounts = [price_call(c, rates) for c in calls]
    embedding_tokens = sum(e.get("input_tokens_estimate", 0) for e in embeddings)
    embedding_rate = (prices or {}).get("embedding_input_per_million")
    embedding_amount = embedding_tokens*embedding_rate/1_000_000 if type(embedding_rate) in (int, float) and embeddings else None
    complete = all(c["usage_available"] for c in calls)
    return {"scope": "All recorded planning, selection, calculation, generation, review and query embedding calls",
            "calls": calls, "llm_call_count": len(calls),
            "input_tokens": sum(c["input_tokens"] or 0 for c in calls),
            "output_tokens": sum(c["output_tokens"] or 0 for c in calls),
            "embedding_input_tokens_estimate": embedding_tokens if embeddings else None,
            "recorded_llm_usage_complete": complete,
            "all_tokens_measured": False,
            "provider_retry_usage": "LLM automatic retries disabled; failed usage retained as unknown; embedding retries not exposed" if ledger is not None else "not_exposed_by_binding; failed/hidden retries may be missing",
            "request_ledger": ledger,
            "cost": sum(amounts)+embedding_amount if complete and all(a is not None for a in amounts) and embedding_amount is not None else None,
            "recorded_llm_cost": sum(amounts) if all(a is not None for a in amounts) else None,
            "currency": (prices or {}).get("currency"), "price_date": (prices or {}).get("as_of"),
            "cost_is_estimate": True,
            "note": "Missing usage or rates are unknown, not free; cached tokens may still be billed. Indexing cost is separate."}
