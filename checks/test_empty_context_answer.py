import unittest
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

# The installed LightRAG API parses process arguments on import. Isolate that
# import from unittest's flags without changing the actual service under test.
with patch.object(sys, "argv", ["test-empty-context"]):
    from backend.pipeline.pilot_queries import PilotQueries


class EmptyContextAnswerTests(unittest.IsolatedAsyncioTestCase):
    async def test_empty_historical_scope_does_not_generate_or_review_a_factual_answer(self):
        service = object.__new__(PilotQueries)
        service.rag = SimpleNamespace(llm_model_name="gpt-6-luna", llm_model_func=AsyncMock())
        case = {"model": "gpt-6-luna", "request": {"context_strategy": "structured"},
                "retrieval": {"evidence": [], "context_audit": {"temporal": {"needs_clarification": True}}}}
        draft = await service.answer(case, "baseline")
        self.assertIn("peildatum", draft)
        answer = await service.review(case, "baseline", draft)
        self.assertEqual(answer, draft)
        self.assertEqual(case["answer_review"]["review_call_count"], 0)
        service.rag.llm_model_func.assert_not_called()
        streamed = await service.answer(case, "baseline", stream=True)
        self.assertIn("_usage", case)
        self.assertEqual("".join([part async for part in streamed]), draft)
