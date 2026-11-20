import unittest
import tiktoken
from backend.pipeline.conversation_context import select_relevant_history, prepare_history


class BoundedHistoryTests(unittest.TestCase):
    def test_old_explicit_constraint_is_retrieved_without_old_answer_claims(self):
        enc = tiktoken.get_encoding("cl100k_base")
        history = [{"role": "user", "content": "Beperk alle vergelijkingen tot mantelzorgers van 18 jaar en ouder, vóór 2020."},
                   {"role": "assistant", "content": "onjuiste eerdere feiten " * 1500}]
        history += [{"role": "user", "content": "Bespreek vervoer."}, {"role": "assistant", "content": "Een andere invalshoek."}] * 5
        selected, audit = select_relevant_history(history, "En wat veranderde voor die groep?", enc, 450)
        self.assertIn(history[0], selected)
        self.assertNotIn(history[1], selected)
        self.assertLessEqual(audit["tokens"], 450)
        self.assertIn(0, audit["older_turns_retrieved"])

    def test_scope_cleaning_still_removes_out_of_scope_answer(self):
        enc = tiktoken.get_encoding("cl100k_base")
        clean, _ = prepare_history([{"role": "user", "content": "Wat geldt voor werknemers?"},
            {"role": "assistant", "content": "GEHEIM FEIT", "document_ids": [2]}], [1], {1, 2}, enc, 1000)
        selected, _ = select_relevant_history(clean, "En die groep?", enc, 1000)
        self.assertNotIn("GEHEIM", str(selected))

    def test_huge_user_constraint_is_reported_as_excluded_not_summarized(self):
        enc = tiktoken.get_encoding("cl100k_base")
        selected, audit = select_relevant_history([{"role": "user", "content": "Alleen deze groep " * 500}], "En die groep?", enc, 100)
        self.assertEqual(selected, [])
        self.assertEqual(audit["budget_excluded_turns"], [0])
