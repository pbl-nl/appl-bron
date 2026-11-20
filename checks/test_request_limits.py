import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

import tiktoken

from backend.pipeline.request_limits import limited_rag, new_ledger, RequestBudgetExceeded


class RequestLimitTests(unittest.IsolatedAsyncioTestCase):
    def rag(self, call):
        return SimpleNamespace(tokenizer=tiktoken.get_encoding("cl100k_base"), llm_model_func=call)

    async def test_request_budget_spans_stages_and_preserves_provider_receipts(self):
        async def complete(prompt, **kwargs):
            options = kwargs["scp_request_options"]
            self.assertTrue(options["scp_single_attempt"])
            options["token_tracker"].add_usage({"prompt_tokens": 50, "completion_tokens": 10, "total_tokens": 60})
            return "antwoord"
        provider = AsyncMock(side_effect=complete)
        ledger = new_ledger(230)
        local = limited_rag(self.rag(provider), ledger)
        await local.llm_model_func("vraag", scp_request_options={"max_completion_tokens": 80, "request_stage": "planning"})
        await local.llm_model_func("vraag", scp_request_options={"max_completion_tokens": 80, "request_stage": "generation"})
        with self.assertRaises(RequestBudgetExceeded):
            await local.llm_model_func("vraag", scp_request_options={"max_completion_tokens": 80})
        self.assertEqual(provider.await_count, 2)
        self.assertEqual(ledger["charged_or_reserved_tokens"], 120)
        self.assertEqual([r["stage"] for r in ledger["calls"]], ["planning", "generation"])

    async def test_unknown_failed_call_keeps_its_full_reservation(self):
        ledger = new_ledger(200)
        provider = AsyncMock(side_effect=TimeoutError)
        local = limited_rag(self.rag(provider), ledger)
        with self.assertRaises(TimeoutError):
            await local.llm_model_func("vraag", scp_request_options={"max_completion_tokens": 80})
        self.assertTrue(ledger["calls"][0]["usage_unknown"])
        with self.assertRaises(RequestBudgetExceeded):
            await local.llm_model_func("vraag", scp_request_options={"max_completion_tokens": 80})
        self.assertEqual(provider.await_count, 1)

    async def test_concurrent_calls_reserve_before_awaiting(self):
        entered, release = asyncio.Event(), asyncio.Event()
        async def complete(*args, **kwargs):
            entered.set()
            await release.wait()
            return "antwoord"
        ledger = new_ledger(200)
        local = limited_rag(self.rag(complete), ledger)
        first = asyncio.create_task(local.llm_model_func("vraag", scp_request_options={"max_completion_tokens": 80}))
        await entered.wait()
        with self.assertRaises(RequestBudgetExceeded):
            await local.llm_model_func("vraag", scp_request_options={"max_completion_tokens": 80})
        release.set()
        await first

