"""Request-local admission limits across retrieval, calculation, answer and review.

Admission uses a tokenizer estimate plus the requested maximum output. Successful
provider counts replace that reservation. A failed/unfinished call keeps its full
reservation because its billed usage is unknown. No hidden LLM retries are allowed
on this route; the installed binding enforces the single-attempt flag.
"""
import copy
import json
import time

from backend.pipeline.conversation_context import OUTPUT_RESERVE, RequestUsage


class RequestBudgetExceeded(ValueError):
    pass


def new_ledger(limit):
    return {"limit_tokens": limit, "charged_or_reserved_tokens": 0, "calls": [],
            "admission_basis": "local input estimate + maximum output; unknown failures retain reservation",
            "llm_retry_policy": "single_attempt", "embedding_retry_usage": "not_exposed_by_installed_binding"}


class Tracker(RequestUsage):
    def __init__(self, downstream):
        super().__init__()
        self.downstream = downstream

    def add_usage(self, usage):
        super().add_usage(usage)
        if self.downstream is not None:
            self.downstream.add_usage(usage)


def limited_rag(rag, ledger):
    local = copy.copy(rag)
    tokenizer = rag.tokenizer

    def admit(stage, input_tokens, output_max):
        reservation = input_tokens + output_max
        if ledger["charged_or_reserved_tokens"] + reservation > ledger["limit_tokens"]:
            ledger["stop_reason"] = "whole_request_token_limit"
            raise RequestBudgetExceeded("Het totale vraagbudget is bereikt. Verklein de vraag of het bronbudget.")
        row = {"stage": stage, "input_tokens_estimate": input_tokens, "output_tokens_maximum": output_max,
               "reserved_tokens": reservation, "status": "running", "api_usage": None}
        ledger["calls"].append(row)
        ledger["charged_or_reserved_tokens"] += reservation
        return row

    async def llm(prompt, system_prompt=None, history_messages=None, **kwargs):
        options = dict(kwargs.pop("scp_request_options", {}) or {})
        messages = options.get("messages") or [{"role": "system", "content": system_prompt or ""},
            *(history_messages or []), {"role": "user", "content": prompt}]
        stage = options.pop("request_stage", "llm")
        if stage == "llm":
            from backend.pipeline.evidence_retrieval import PLANNER, RERANKER
            from backend.pipeline.answer_review import REVIEW_INSTRUCTIONS
            from backend.pipeline.source_calculations import PLAN_INSTRUCTIONS
            for prefix, name in ((PLANNER, "planning"), (RERANKER, "selection"),
                                 (REVIEW_INSTRUCTIONS, "review"), (PLAN_INSTRUCTIONS, "calculation"),
                                 ("Vertaal de aangeleverde", "language_repair")):
                if (system_prompt or "").startswith(prefix):
                    stage = name
                    break
        input_estimate = 64 + sum(8 + len(tokenizer.encode(m["content"] if isinstance(m.get("content"), str)
                                                        else json.dumps(m.get("content"), ensure_ascii=False))) for m in messages)
        maximum = options.setdefault("max_completion_tokens", OUTPUT_RESERVE)
        row = admit(stage, input_estimate, maximum)
        tracker = Tracker(options.get("token_tracker"))
        options.update(token_tracker=tracker, scp_single_attempt=True)
        began = time.monotonic()

        def finish(status):
            row.update(status=status, seconds=time.monotonic()-began, api_usage=tracker.usage)
            if tracker.usage:
                actual = tracker.usage["total_tokens"]
                ledger["charged_or_reserved_tokens"] += actual - row["reserved_tokens"]
                row["accounted_tokens"] = actual
                if ledger["charged_or_reserved_tokens"] > ledger["limit_tokens"]:
                    ledger["estimate_overrun"] = True
            else:
                row["accounted_tokens"] = row["reserved_tokens"]
                row["usage_unknown"] = True

        try:
            result = await rag.llm_model_func(prompt, system_prompt=system_prompt,
                history_messages=history_messages, scp_request_options=options, **kwargs)
        except BaseException:
            finish("failed_or_cancelled")
            raise
        if isinstance(result, str):
            finish("complete")
            return result

        async def stream():
            completed = False
            try:
                async for part in result:
                    yield part
                completed = True
            finally:
                finish("complete" if completed else "failed_or_cancelled")
        return stream()

    local.llm_model_func = llm
    return local
