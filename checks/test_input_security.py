"""Synthetic-only checks: real HTTP routing, no database, provider or network calls."""
import json
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

from cryptography.fernet import Fernet
import httpx

from backend.app import create_app
from backend.config import Settings
from backend.input_security import INPUT_SECURITY_MESSAGE, guard_query_input, has_sensitive_text
from backend.identity import Principal


CASES = json.loads((Path(__file__).parent / 'fixtures/input-security-cases.json').read_text(encoding='utf-8'))
EXPECTED_MESSAGE = 'De automatische beveiligingsinstellingen hebben gedetecteerd dat je mogelijk gevoelige informatie hebt ingevoerd. Check je input en probeer het opnieuw.'


class InputPatternTest(unittest.TestCase):
    def test_email_and_key_shapes(self):
        for number, text in enumerate(CASES['blocked']):
            with self.subTest(case=number):
                self.assertTrue(has_sensitive_text(text))

    def test_ordinary_language_numbers_and_identifiers(self):
        for number, text in enumerate(CASES['allowed']):
            with self.subTest(case=number):
                self.assertFalse(has_sensitive_text(text))
        for value in (None, 42, {}, []):
            self.assertFalse(has_sensitive_text(value))

    def test_only_explicit_text_surfaces_are_scanned(self):
        guard_query_input({'query': 'Vat samen', 'api_key': CASES['blocked'][5],
                           'references': [{'text': CASES['blocked'][0]}],
                           'conversation_history': [{'role': 'user', 'content': 'Vat samen',
                                                     'metadata': CASES['blocked'][0]}]})
        self.assertEqual(INPUT_SECURITY_MESSAGE, EXPECTED_MESSAGE)


class InputRouteTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        settings = Settings(database_url='postgresql://unused/unused', encryption_key=Fernet.generate_key().decode(),
                            dev_user='tester@example.org', allowed_hosts=('testserver',))
        self.provider = SimpleNamespace(close=AsyncMock(), totals={})
        self.provider_factory = Mock(return_value=self.provider)
        self.app = create_app(settings, provider_factory=self.provider_factory, start_workers=False)
        self.store = self.app.state.store
        self.store.register = AsyncMock(return_value=Principal('test-user', settings.dev_user))
        self.store.check_selection = AsyncMock()
        self.store.credential = AsyncMock(return_value=('synthetic-provider-credential', 'personal'))
        self.connection = {
            'config': {'provider': 'openai', 'api_base': 'https://api.openai.com/v1',
                       'model': 'synthetic-model', 'embedding_api_base': 'https://api.openai.com/v1',
                       'embedding_model': 'synthetic-embedding'},
            'key': 'synthetic-provider-credential', 'embedding_key': 'synthetic-embedding-credential',
            'source': 'personal',
        }
        self.store.provider_credentials = AsyncMock(return_value=self.connection)
        self.store.collection = AsyncMock()
        self.store.set_key = AsyncMock(return_value={'configured': True})

        @asynccontextmanager
        async def slot():
            yield

        self.store.query_slot = Mock(side_effect=lambda _user: slot())
        self.service = SimpleNamespace(prepare=AsyncMock(return_value={}), answer=AsyncMock(return_value='Concept'),
                                       review=AsyncMock(return_value='Antwoord'),
                                       save_answer=Mock(return_value={'response': 'Antwoord'}))
        self.app.state.runtime.query_service = AsyncMock(return_value=self.service)
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app), base_url='http://testserver')
        self.path = f'/api/collections/{uuid4()}/pilot/query'

    async def asyncTearDown(self):
        await self.client.aclose()

    def assert_no_downstream_work(self):
        self.store.credential.assert_not_called()
        self.store.provider_credentials.assert_not_called()
        self.store.query_slot.assert_not_called()
        self.provider_factory.assert_not_called()
        self.app.state.runtime.query_service.assert_not_called()
        self.service.prepare.assert_not_called()
        self.service.answer.assert_not_called()
        self.service.review.assert_not_called()
        self.service.save_answer.assert_not_called()

    async def assert_blocked(self, body, stream):
        result = await self.client.post(self.path + ('/stream' if stream else ''), json=body)
        self.assertEqual(result.status_code, 422)
        self.assertEqual(result.json(), {'detail': EXPECTED_MESSAGE})
        self.assertTrue(result.headers['content-type'].startswith('application/json'))
        self.assert_no_downstream_work()

    async def test_both_routes_block_email_and_key_in_every_submitted_text_surface(self):
        for stream in (False, True):
            for value in (CASES['blocked'][0], CASES['blocked'][5]):
                for field in ('query', 'user_prompt', 'response_type'):
                    with self.subTest(stream=stream, field=field):
                        await self.assert_blocked({'query': 'Wat zeggen de bronnen?', field: value}, stream)
                for role in ('user', 'assistant', 'system'):
                    with self.subTest(stream=stream, role=role):
                        await self.assert_blocked({'query': 'Wat zeggen de bronnen?',
                                                  'conversation_history': [{'role': role, 'content': value}]}, stream)

    async def test_all_planning_strategies_block_before_planning_or_generation(self):
        for strategy in ('legacy', 'fused', 'decomposed', 'graph', 'reranked', 'iterative'):
            for stream in (False, True):
                with self.subTest(strategy=strategy, stream=stream):
                    await self.assert_blocked({'query': CASES['blocked'][0], 'retrieval_strategy': strategy}, stream)

    async def test_guard_precedes_settings_validation_and_never_echoes_input(self):
        for stream in (False, True):
            await self.assert_blocked({'query': CASES['blocked'][5], 'mode': 'invalid', 'top_k': -1}, stream)
        result = await self.client.post(self.path, json={'query': [CASES['blocked'][5]]})
        self.assertEqual(result.status_code, 422)
        self.assertNotIn(CASES['blocked'][5], result.text)
        self.assert_no_downstream_work()

    async def test_allowed_text_reaches_existing_pipeline_in_both_modes(self):
        for stream in (False, True):
            request = {'query': CASES['allowed'][1], 'user_prompt': CASES['allowed'][13],
                       'response_type': 'Bullet Points',
                       'conversation_history': [{'role': 'user', 'content': CASES['allowed'][0]},
                                                {'role': 'assistant', 'content': 'Eerder antwoord'}]}
            result = await self.client.post(self.path + ('/stream' if stream else ''), json=request)
            self.assertEqual(result.status_code, 200)
            if stream:
                events = [json.loads(line) for line in result.text.splitlines()]
                self.assertEqual(next(event['response'] for event in events if 'response' in event), 'Antwoord')
                self.assertTrue(events[-1]['done'])
            else:
                self.assertEqual(result.json()['response'], 'Antwoord')
            parsed = self.service.prepare.call_args.args[0]
            for field in request:
                self.assertEqual(getattr(parsed, field), request[field])
        self.assertEqual(self.service.prepare.await_count, 2)
        self.assertEqual(self.service.answer.await_count, 2)
        self.assertEqual(self.service.review.await_count, 2)
        self.assertEqual(self.provider.close.await_count, 2)
        self.assertEqual(self.store.provider_credentials.await_count, 2)
        for call in self.provider_factory.call_args_list:
            self.assertIs(call.kwargs['connection'], self.connection)
            self.assertEqual(call.args[3:5], ('synthetic-provider-credential', 'personal'))

    async def test_credentials_setting_and_retrieved_answer_are_not_scanned(self):
        key = 'sk-proj-synthetic_0123456789_abcdefghijk'
        result = await self.client.put('/api/settings/key', json={'api_key': key})
        self.assertEqual(result.status_code, 200)
        self.store.set_key.assert_awaited_once_with('test-user', key)
        corpus_text = 'Bron met contact@example.org en sk-proj-synthetic_0123456789_abcdefghijk'
        self.service.save_answer.return_value = {'response': corpus_text}
        result = await self.client.post(self.path, json={'query': 'Vat de publicatie samen.'})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()['response'], corpus_text)


if __name__ == '__main__':
    unittest.main()
