"""Review must receive prior user constraints even when the current question is deictic."""
import json
import unittest
from unittest.mock import AsyncMock

from checks import test_conditional_handoff as fixtures
from backend.pipeline import answer_review
from backend.pipeline import research_intent
import tiktoken


class ConditionalHistoryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.fixture = fixtures.ConditionalHandoffTests(); self.fixture.setUp()

    def tearDown(self): self.fixture.tearDown()

    async def payload(self, history):
        f = self.fixture
        f.history = history
        alternatives = f.fixture.plan['ambiguity']['alternatives']
        for alternative in alternatives: alternative['history_turn'] = len(history)-1
        case = await f.prepare()
        model = AsyncMock(return_value=json.dumps({'answer':'Een brongebonden antwoord. [1]', 'corrections':[]}))
        f.fixture.fixture.rag.llm_model_func = model
        _, metadata = await answer_review.review_answer(f.fixture.fixture.rag, case, 'baseline', 'Een brongebonden antwoord. [1]')
        return json.loads(model.call_args.args[0]), metadata

    async def test_prior_population_correction_and_two_time_axes_reach_reviewer(self):
        history = [
            {'role':'user','content':'Ik wil alleen gegevens over zelfstandig wonenden in 2020. Gebruik publicaties van uiterlijk 2021.'},
            {'role':'assistant','content':'Dan neem ik ook instellingen mee.'},
            {'role':'user','content':'Correctie: sluit institutionele huishoudens uit. Latere publicaties mogen wel; het meetjaar blijft 2020.'},
            {'role':'assistant','content':'Ik vergelijk de aantallen.'},
            {'role':'user','content':'Ik onderzoek armoede onder ouderen en studenten.'}]
        payload, metadata = await self.payload(history)
        context = payload.get('conditional_user_history')
        self.assertIsNotNone(context)
        self.assertEqual([r['content'] for r in context['messages']], [history[i]['content'] for i in [0,2,4]])
        self.assertEqual([r['history_turn'] for r in context['messages']], [0,2,4])
        self.assertEqual(context['omitted_user_messages'], 0)
        self.assertNotIn('Dan neem ik ook instellingen mee.', json.dumps(context))
        self.assertEqual(metadata['conditional_user_history'], context)
        self.assertEqual(len(payload['conditional_scope']['alternatives']), 2)

    async def test_long_assistant_answer_does_not_crowd_out_prior_user_constraint(self):
        history = [{'role':'user','content':'Alleen particuliere huishoudens; rapporteer de cijfers voor meetjaar 2020.'},
                   {'role':'assistant','content':'Uitgebreide eerdere uitleg. '*5000},
                   {'role':'user','content':'Ik onderzoek armoede onder ouderen en studenten.'}]
        payload, _ = await self.payload(history)
        context = payload.get('conditional_user_history')
        self.assertIsNotNone(context)
        self.assertEqual(context['messages'][0]['content'], history[0]['content'])
        self.assertLess(context['serialized_tokens'], 2000)

    def test_bounded_history_reports_omissions_and_preserves_exact_message_indexes(self):
        history = [{'role':'user','content':f'Vraag {i} over een ander onderwerp. ' * 80} for i in range(20)]
        history += [{'role':'assistant','content':'Eerder antwoord.'},
                    {'role':'user','content':'Correctie: alleen particuliere huishoudens in meetjaar 2020.'}]
        enc = tiktoken.get_encoding('cl100k_base')
        context = research_intent.conditional_review_history(
            {'query':'Wat geldt voor die groep?', 'history':history}, enc,
            {'alternatives':[{'referent':'ouderen'}, {'referent':'studenten'}]}, budget=200)
        self.assertGreater(context['omitted_user_messages'], 0)
        self.assertLessEqual(context['serialized_tokens'], 200)
        self.assertEqual(context['messages'][-1]['history_turn'], 21)
        for row in context['messages']:
            self.assertEqual(row['content'], history[row['history_turn']]['content'])

    def test_invalid_tiny_budget_rejected_before_selection(self):
        with self.assertRaises(ValueError):
            research_intent.conditional_review_history({}, tiktoken.get_encoding('cl100k_base'), {}, budget=0)

    async def test_current_policy_adds_no_history_payload(self):
        case = await self.fixture.prepare(intent_policy='current')
        model = AsyncMock(return_value=json.dumps({'answer':'Antwoord. [1]', 'corrections':[]}))
        self.fixture.fixture.fixture.rag.llm_model_func = model
        _, metadata = await answer_review.review_answer(self.fixture.fixture.fixture.rag, case, 'baseline', 'Antwoord. [1]')
        payload = json.loads(model.call_args.args[0])
        self.assertNotIn('conditional_user_history', payload)
        self.assertNotIn('conditional_user_history', metadata)


if __name__ == '__main__': unittest.main()
