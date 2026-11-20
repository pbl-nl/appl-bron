"""Research audit wording must not turn explicit source limits into hindsight."""
import unittest
from unittest.mock import AsyncMock, patch
from checks import test_retrieval_scope as scope_fixture
from backend.pipeline.research_temporal import interpret_time
from backend.pipeline.temporal_context import available_by, date_interval

AUDIT = 'Vergelijk de oorspronkelijke publicatie en de herziene versie. '
ENGLISH = 'Compare the original publication and the revised version. '


class ResearchTimeRestrictionTests(unittest.TestCase):
    def test_explicit_source_upper_bounds_override_version_comparison(self):
        cases = [
            (AUDIT+'Gebruik geen bronnen van na 2022.', '2022-12-31'),
            (AUDIT+'Beperk de bronnen tot wat beschikbaar was op 31 december 2022.', '2022-12-31'),
            (ENGLISH+'Use evidence available by December 2022.', '2022-12-31'),
            (ENGLISH+'Exclude sources published after 2022.', '2022-12-31'),
            (AUDIT+'Gebruik bronmateriaal gepubliceerd vóór 2023.', '2022-12-31'),
        ]
        for question, cutoff in cases:
            with self.subTest(question=question):
                intent = interpret_time(question)
                self.assertEqual(intent['mode'], 'as_of')
                self.assertEqual(intent['cutoff'], cutoff)
                self.assertFalse(available_by(date_interval('2025'), intent))
                self.assertFalse(available_by(None, intent))

    def test_a_refusal_to_backdate_is_not_a_ban_on_reading_the_erratum(self):
        intent = interpret_time(AUDIT+'Gebruik het erratum uit 2025, maar citeer geen 2025-tekst alsof die in 2022 beschikbaar was.')
        self.assertEqual(intent['mode'], 'version_comparison')

    def test_measurement_year_does_not_override_an_explicit_source_limit(self):
        intent = interpret_time(AUDIT+'Gebruik geen bronnen van na 2022; bespreek de waarnemingen voor 2020.')
        self.assertEqual(intent['cutoff'], '2022-12-31')

    def test_conflicting_explicit_source_limits_require_clarification(self):
        intent = interpret_time(AUDIT+'Voor vergelijking A: gebruik geen bronnen van na 2022. Voor vergelijking B: gebruik geen publicaties van na 2024.')
        self.assertEqual(intent['mode'], 'as_of')
        self.assertTrue(intent['needs_clarification'])
        self.assertIsNone(intent['cutoff'])

    def test_explicit_parameter_still_wins_over_text(self):
        intent = interpret_time(AUDIT+'Gebruik geen bronnen van na 2022.', cutoff='2021')
        self.assertEqual(intent['cutoff'], '2021-12-31')

    def test_observation_dates_in_requested_sources_do_not_become_cutoffs(self):
        intent = interpret_time(AUDIT+'Gebruik bronnen met cijfers voor 2023.')
        self.assertEqual(intent['mode'], 'version_comparison')


class SourceLimitRetrievalTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.fixture = scope_fixture.ScopeTest(); self.fixture.setUp()

    def tearDown(self): self.fixture.tearDown()

    async def test_source_limit_filters_every_retrieval_channel_before_ranking(self):
        f = self.fixture
        f.retriever.documents_by_id[1]['date'] = '2020-03-01'
        f.retriever.documents_by_id[2]['date'] = '2025-10-07'
        request = f.request(context_strategy='structured', document_ids=None,
            query=AUDIT+'Gebruik geen bronnen van na 2022.')
        with patch('backend.pipeline.contextual_retrieval.interpret_time', side_effect=interpret_time):
            result = await f.retriever.retrieve(request)
        self.assertTrue(result['evidence'])
        self.assertTrue(all(ref['document']==1 for ref in result['evidence']))
        self.assertNotIn('c2', result['candidate_text_ids'])
        self.assertNotIn('GEHEIME', result['context'])
        self.assertIn('c2', f.retriever.scope(None)[0])

    async def test_only_later_selected_pdf_stops_before_model_or_embedding(self):
        f = self.fixture
        f.retriever.documents_by_id[2]['date'] = '2025-10-07'
        request = f.request(context_strategy='structured', document_ids=[2], retrieval_strategy='reranked',
            query=ENGLISH+'Exclude sources published after 2022.')
        with patch('backend.pipeline.contextual_retrieval.interpret_time', side_effect=interpret_time), \
             patch('backend.pipeline.evidence_retrieval.json_call', new_callable=AsyncMock) as model:
            result = await f.retriever.retrieve(request)
        self.assertEqual(result['evidence'], [])
        model.assert_not_called()
        f.rag.embedding_func.assert_not_called()


if __name__ == '__main__': unittest.main()
