"""An observed narrowed rewrite must not erase a supported alternative at review."""
import copy
import json
import time
import unittest
from unittest.mock import AsyncMock

from checks import test_intent_action as fixture_module
from backend.pipeline import answer_review
from backend.pipeline import research_intent
from backend.pipeline.generation_messages import answer_messages


def observed_plan():
    return {'resolved_query': 'Wat zijn de beperkingen van de armoedemeting onder ouderen?',
        'queries': ['armoedemeting ouderen beperkingen', 'armoedemeting studenten beperkingen'],
        'aspects': ['meetproblemen voor ouderen of studenten'],
        'ambiguity': {'status': 'conditional_answer', 'reason': 'ambiguous_referent',
            'alternatives': [{'referent': 'ouderen', 'history_turn': 0, 'quote': 'armoede onder ouderen'},
                             {'referent': 'studenten', 'history_turn': 0, 'quote': 'en studenten'}],
            'clarification_question': ''}}


class ConditionalHandoffTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.fixture = fixture_module.IntentActionTests(); self.fixture.setUp()
        self.fixture.plan = observed_plan()
        self.history = [{'role': 'user', 'content': 'Ik onderzoek armoede onder ouderen en studenten.'}]

    def tearDown(self): self.fixture.tearDown()

    async def prepare(self, **changes):
        request = self.fixture.request(query='Wat zijn voor die groep de beperkingen van de meting?',
                                       conversation_history=self.history, **changes)
        return await self.fixture.service.prepare_evidence(request, time.monotonic(), 'hash', {})

    async def test_preparation_carries_both_alternatives_into_actual_generation(self):
        case = await self.prepare()
        scope = case.get('intent_answer_context')
        self.assertIsNotNone(scope)
        self.assertEqual([a['referent'] for a in scope['alternatives']], ['ouderen','studenten'])
        messages = answer_messages(case, 'baseline', self.fixture.service.root)
        self.assertIn('VOORWAARDELIJKE VRAAGSCOPE', messages[0]['content'])
        self.assertIn('studenten', messages[0]['content'])
        self.assertEqual(messages[-1]['content'], case['query'])
        self.assertEqual(case['history'], self.history)
        self.assertEqual(json.loads((self.fixture.service.audit_dir/(case['case_id']+'.json')).read_text(encoding='utf-8'))['intent_answer_context'], scope)

    async def test_review_receives_both_without_treating_narrowed_rewrite_as_user_choice(self):
        case = await self.prepare()
        draft = 'Voor ouderen is A relevant; voor studenten is B relevant. [1]'
        async def provider(*args, **kwargs):
            return json.dumps({'answer': draft, 'corrections': []})
        model = AsyncMock(side_effect=provider)
        self.fixture.fixture.rag.llm_model_func = model
        _, metadata = await answer_review.review_answer(self.fixture.fixture.rag, case, 'baseline', draft)
        payload = json.loads(model.call_args.args[0])
        self.assertEqual(payload['resolved_question'], case['query'])
        self.assertEqual([a['referent'] for a in payload['conditional_scope']['alternatives']], ['ouderen','studenten'])
        self.assertEqual(payload['selected_original_context'], case['retrieval']['context'])
        self.assertEqual(payload['draft_answer'], draft)
        self.assertIn('VOORWAARDELIJKE VRAAGSCOPE', model.call_args.kwargs['scp_request_options']['messages'][0]['content'])
        self.assertTrue(metadata['reviewed'])
        self.assertEqual(metadata['intent_answer_context']['alternatives'], payload['conditional_scope']['alternatives'])

    async def test_current_policy_does_not_activate_model_supplied_ambiguity(self):
        case = await self.prepare(intent_policy='current')
        self.assertFalse(case.get('intent_answer_context'))
        self.assertNotIn('VOORWAARDELIJKE VRAAGSCOPE', case['prompts']['baseline'])
        self.assertIsNone(research_intent.conditional_answer_context(case))

    async def test_revalidation_rejects_changed_history_before_review_call(self):
        case = await self.prepare()
        case['history'] = [{'role':'user','content':'Een ander onderwerp.'}]
        model = AsyncMock(); self.fixture.fixture.rag.llm_model_func = model
        with self.assertRaises(research_intent.IntentPlanError):
            await answer_review.review_answer(self.fixture.fixture.rag, case, 'baseline', 'Concept [1]')
        model.assert_not_called()

    async def test_stored_summary_cannot_override_attributed_alternatives(self):
        case = await self.prepare()
        case['intent_answer_context'] = {'alternatives':[{'referent':'verzonnen groep'}]}
        scope = research_intent.conditional_answer_context(case)
        self.assertEqual([a['referent'] for a in scope['alternatives']], ['ouderen','studenten'])
        self.assertTrue(all(a['context_only'] for a in scope['alternatives']))

    async def test_clear_plan_does_not_add_conditional_overhead(self):
        self.fixture.plan['ambiguity'] = {'status':'clear','reason':'none','alternatives':[],'clarification_question':''}
        case = await self.prepare()
        self.assertFalse(case.get('intent_answer_context'))
        self.assertNotIn('VOORWAARDELIJKE VRAAGSCOPE', case['prompts']['baseline'])


if __name__ == '__main__': unittest.main()
