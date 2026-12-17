"""Fresh-install provider setup against PostgreSQL and mocked provider HTTP APIs."""
import asyncio
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, patch
from types import SimpleNamespace
from uuid import UUID, uuid4

import asyncpg
from cryptography.fernet import Fernet
from dotenv import load_dotenv
from fastapi import HTTPException
import httpx
from openai import AsyncOpenAI

from backend.app import create_app
from backend.config import ROOT, Settings
from backend import provider_settings
from backend.ingestion_control import delete_all_documents
from backend.store import Store
from backend.provider import Provider
from checks.provider_fixture import immediate_gateway

load_dotenv(ROOT / '.env.local')
DSN = os.environ['BRON_DATABASE_URL']


class ProviderSetupTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.database = 'bron_provider_test_' + uuid4().hex[:10]
        connection = await asyncpg.connect(DSN.rsplit('/', 1)[0] + '/postgres')
        await connection.execute('CREATE DATABASE ' + self.database)
        await connection.close()
        self.temp = tempfile.TemporaryDirectory(dir=ROOT / 'var')
        self.encryption_key = Fernet.generate_key().decode()
        self.settings = Settings(database_url=DSN.rsplit('/', 1)[0] + '/' + self.database,
            encryption_key=self.encryption_key, data_dir=Path(self.temp.name),
            shared_api_key='', shared_embedding_api_key='', dev_user='local@scp.nl',
            allowed_hosts=('testserver',), api_base=provider_settings.OPENAI_BASE,
            model='gpt-6-luna', embedding_api_base=provider_settings.OPENAI_BASE,
            embedding_model='text-embedding-3-small')
        self.app = create_app(self.settings, start_workers=False)
        self.lifespan = self.app.router.lifespan_context(self.app)
        await self.lifespan.__aenter__()
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app), base_url='http://testserver')
        self.store = self.app.state.store
        self.calls = []

    async def asyncTearDown(self):
        await self.client.aclose()
        await self.lifespan.__aexit__(None, None, None)
        self.temp.cleanup()
        connection = await asyncpg.connect(DSN.rsplit('/', 1)[0] + '/postgres')
        await connection.execute('DROP DATABASE ' + self.database)
        await connection.close()

    def provider(self, *, dimensions=1536, fail=False):
        def response(request):
            body = json.loads(request.content)
            self.calls.append((str(request.url), request.headers.get('authorization'), body))
            if fail:
                return httpx.Response(401, json={'error': {'message': 'SECRET-MUST-NEVER-LEAK', 'type': 'invalid_api_key'}})
            if request.url.path.endswith('/embeddings'):
                return httpx.Response(200, json={'data': [{'index': 0, 'embedding': [0.1] * dimensions}], 'model': body['model'], 'usage': {'prompt_tokens': 3, 'total_tokens': 3}})
            return httpx.Response(200, json={'id': 'test', 'object': 'chat.completion', 'created': 0,
                'model': body['model'], 'choices': [{'index': 0, 'message': {'role': 'assistant', 'content': 'OK'}, 'finish_reason': 'stop'}],
                'usage': {'prompt_tokens': 3, 'completion_tokens': 1, 'total_tokens': 4}})
        def factory(**kwargs):
            return AsyncOpenAI(**kwargs, http_client=httpx.AsyncClient(transport=httpx.MockTransport(response)))
        return patch('backend.provider_settings.AsyncOpenAI', side_effect=factory)

    def body(self, **changes):
        return {'provider': 'openai', 'api_base': provider_settings.OPENAI_BASE,
            'model': 'gpt-6-luna', 'api_key': 'sk-test-' + 'a' * 25,
            'embedding_api_base': provider_settings.OPENAI_BASE,
            'embedding_model': 'text-embedding-3-small', 'use_chat_key': True, **changes}

    async def test_fresh_setup_tests_both_models_encrypts_keys_and_survives_restart(self):
        status = (await self.client.get('/api/settings')).json()
        self.assertTrue(status['setup_required'])
        self.assertTrue(status['database_ready'])
        body = self.body(model='gpt-6-test')
        with self.provider():
            result = await self.client.put('/api/settings/provider', json=body)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertFalse(result.json()['setup_required'])
        self.assertNotIn(body['api_key'], result.text)
        self.assertEqual(len(self.calls), 2)
        ciphertext = await self.store.pool.fetchval('SELECT ciphertext FROM credentials')
        self.assertNotIn(body['api_key'], ciphertext)
        self.assertEqual((await self.store.credential('local-development'))[0], body['api_key'])
        self.settings.model = 'different-default'
        second = await Store(self.settings).open()
        try:
            self.assertEqual(second.settings.model, 'gpt-6-test')
            self.assertFalse((await second.credential_status('local-development'))['setup_required'])
        finally:
            await second.close()

    async def test_separate_embedding_api_never_receives_chat_key(self):
        body = self.body(provider='openai-compatible', api_base='https://chat.example/v1', model='custom-model',
            embedding_api_key='embedding-secret', use_chat_key=False)
        with self.provider():
            response = await self.client.put('/api/settings/provider', json=body)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(self.calls[0][1], 'Bearer ' + body['api_key'])
        self.assertEqual(self.calls[1][1], 'Bearer embedding-secret')
        self.assertNotIn('reasoning_effort', self.calls[0][2])
        self.assertIn('max_tokens', self.calls[0][2])
        self.assertEqual(await self.store.embedding_credential('local-development', body['api_key']), 'embedding-secret')

    async def test_failed_test_keeps_setup_required_and_never_leaks_provider_error(self):
        with self.provider(fail=True):
            response = await self.client.put('/api/settings/provider', json=self.body())
        self.assertEqual(response.status_code, 422)
        self.assertNotIn('SECRET-MUST-NEVER-LEAK', response.text)
        self.assertTrue((await self.client.get('/api/settings')).json()['setup_required'])
        self.assertEqual(await self.store.pool.fetchval('SELECT count(*) FROM credentials'), 0)

    async def test_switching_chat_provider_retains_previous_embedding_key(self):
        original = self.body()
        with self.provider():
            response = await self.client.put('/api/settings/provider', json=original)
        self.assertEqual(response.status_code, 200, response.text)
        replacement = self.body(provider='openai-compatible', api_base='https://chat.example/v1',
            model='custom', api_key='new-provider-secret', use_chat_key=False)
        self.calls.clear()
        with self.provider():
            response = await self.client.put('/api/settings/provider', json=replacement)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(self.calls[0][1], 'Bearer new-provider-secret')
        self.assertEqual(self.calls[1][1], 'Bearer ' + original['api_key'])

    async def test_wrong_embedding_dimensions_are_rejected_before_save(self):
        with self.provider(dimensions=1535):
            response = await self.client.put('/api/settings/provider', json=self.body())
        self.assertEqual(response.status_code, 422)
        self.assertIn('1536', response.text)

    async def test_azure_openai_resource_uses_v1_api_with_one_key(self):
        body = self.body(provider='azure-openai', api_base='https://bron-test.openai.azure.com/',
            model='chat-deployment', api_key='azure-secret', embedding_provider='azure-openai',
            embedding_api_base='https://bron-test.openai.azure.com/openai/v1',
            embedding_model='embedding-deployment')
        with self.provider():
            response = await self.client.put('/api/settings/provider', json=body)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()['provider'], 'azure-openai')
        self.assertEqual(response.json()['embedding_provider'], 'azure-openai')
        self.assertEqual(response.json()['api_base'], 'https://bron-test.openai.azure.com/openai/v1')
        self.assertEqual(self.calls[0][0], 'https://bron-test.openai.azure.com/openai/v1/chat/completions')
        self.assertEqual(self.calls[1][0], 'https://bron-test.openai.azure.com/openai/v1/embeddings')
        self.assertEqual([call[1] for call in self.calls], ['Bearer azure-secret'] * 2)
        self.assertEqual(self.calls[0][2]['model'], 'chat-deployment')
        self.assertIn('max_completion_tokens', self.calls[0][2])
        self.assertNotIn('max_tokens', self.calls[0][2])
        self.assertEqual(await self.store.pool.fetchval('SELECT count(*) FROM provider_configuration'), 0)

    async def test_existing_documents_lock_embedding_configuration(self):
        with self.provider():
            response = await self.client.put('/api/settings/provider', json=self.body())
        self.assertEqual(response.status_code, 200, response.text)
        collection = (await self.client.post('/api/collections', json={'name': 'Test'})).json()['id']
        upload = await self.client.post('/api/collections/' + collection + '/uploads', files={'files': ('one.txt', b'Test document')})
        self.assertEqual(upload.status_code, 202, upload.text)
        response = await self.client.put('/api/settings/provider', json=self.body(embedding_model='different-embedding'))
        self.assertEqual(response.status_code, 409, response.text)
        self.assertTrue((await self.client.get('/api/settings')).json()['embedding_locked'])

    async def test_deleting_all_documents_unlocks_embedding_configuration(self):
        with self.provider():
            response = await self.client.put('/api/settings/provider', json=self.body())
        self.assertEqual(response.status_code, 200, response.text)
        collection = (await self.client.post('/api/collections', json={'name': 'Test'})).json()['id']
        upload = await self.client.post('/api/collections/' + collection + '/uploads', files={'files': ('one.txt', b'Test document')})
        self.assertEqual(upload.status_code, 202, upload.text)
        # An index row without a live document (e.g. a copied legacy index) also locks embeddings.
        await self.store.pool.execute("INSERT INTO vectors(collection_id,namespace,id,payload,embedding) VALUES($1,'chunks','legacy','{}',$2)",
            UUID(collection), [0.0] * 1536)
        status = (await self.client.get('/api/settings')).json()
        self.assertEqual((status['embedding_locked'], status['document_count']), (True, 1))
        url = '/api/settings/delete-documents'
        self.assertEqual((await self.client.post(url, json={'document_count': 1})).status_code, 422)
        self.assertEqual((await self.client.post(url, json={'confirm': True, 'document_count': 2})).status_code, 409)
        self.assertEqual(await self.store.pool.fetchval("SELECT count(*) FROM documents WHERE status<>'deleted'"), 1)
        response = await self.client.post(url, json={'confirm': True, 'document_count': 1})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual((response.json()['embedding_locked'], response.json()['document_count']), (False, 0))
        self.assertEqual(await self.store.pool.fetchval('SELECT count(*) FROM vectors'), 0)
        self.assertEqual(await self.store.pool.fetchval('SELECT count(*) FROM jobs'), 0)
        self.assertEqual(await self.store.pool.fetchval('SELECT count(*) FROM document_cleanup'), 1)
        with self.provider():
            response = await self.client.put('/api/settings/provider', json=self.body(embedding_model='different-embedding'))
        self.assertEqual(response.status_code, 200, response.text)
        self.settings.dev_user = ''
        with self.assertRaises(HTTPException) as error:
            await delete_all_documents(self.store, 'local-development', {'confirm': True, 'document_count': 0})
        self.assertEqual(error.exception.status_code, 403)

    async def test_new_endpoint_requires_new_key_and_hosted_config_is_read_only(self):
        with self.provider():
            await self.client.put('/api/settings/provider', json=self.body())
        response = await self.client.put('/api/settings/provider', json=self.body(provider='openai-compatible', api_base='https://other.example/v1', api_key=''))
        self.assertEqual(response.status_code, 422)
        self.settings.dev_user = ''
        with self.assertRaises(HTTPException) as error:
            await provider_settings.save(self.store, 'local-development', self.body())
        self.assertEqual(error.exception.status_code, 403)

    async def test_removing_personal_keys_uses_shared_keys_or_reports_missing_embedding_key(self):
        body = self.body(provider='openai-compatible', api_base='https://chat.example/v1', model='custom',
            embedding_api_key='personal-embedding-key', use_chat_key=False)
        with self.provider():
            response = await self.client.put('/api/settings/provider', json=body)
        self.assertEqual(response.status_code, 200, response.text)
        self.settings.shared_api_key = 'shared-chat-key'
        self.settings.shared_embedding_api_key = 'shared-embedding-key'
        response = await self.client.put('/api/settings/key', json={'api_key': None})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertFalse(response.json()['personal_key'])
        self.assertFalse(response.json()['embedding_key'])
        self.assertFalse(response.json()['setup_required'])
        self.assertEqual(await self.store.credential('local-development'), ('shared-chat-key', 'organisation'))
        self.assertEqual(await self.store.embedding_credential('local-development', 'shared-chat-key'), 'shared-embedding-key')
        self.settings.shared_embedding_api_key = ''
        self.assertTrue((await self.client.get('/api/settings')).json()['setup_required'])
        with self.assertRaises(HTTPException):
            await self.store.embedding_credential('local-development', 'shared-chat-key')

    async def test_concurrent_stale_form_never_sends_new_key_to_previous_endpoint(self):
        with self.provider():
            initial = await self.client.put('/api/settings/provider', json=self.body())
        self.assertEqual(initial.status_code, 200, initial.text)
        probing = asyncio.Event()
        release = asyncio.Event()
        stale_started = asyncio.Event()
        calls = []
        original_configuration = provider_settings.configuration
        def configuration(body):
            if body.get('api_key') == '':
                stale_started.set()
            return original_configuration(body)
        async def probe(config, key, embedding_key, **kwargs):
            calls.append((config['api_base'], key))
            if config['api_base'] == 'https://new.example/v1':
                probing.set()
                await release.wait()
        with patch('backend.provider_settings.probe', side_effect=probe), patch('backend.provider_settings.configuration', side_effect=configuration):
            changing = asyncio.create_task(self.client.put('/api/settings/provider', json=self.body(
                provider='openai-compatible', api_base='https://new.example/v1', model='new-model',
                api_key='new-provider-secret', use_chat_key=False)))
            await asyncio.wait_for(probing.wait(), 5)
            stale = asyncio.create_task(self.client.put('/api/settings/provider', json=self.body(api_key='')))
            await asyncio.wait_for(stale_started.wait(), 5)
            release.set()
            changed, refused = await asyncio.gather(changing, stale)
        self.assertEqual(changed.status_code, 200, changed.text)
        self.assertEqual(refused.status_code, 422, refused.text)
        self.assertEqual(calls, [('https://new.example/v1', 'new-provider-secret')])

    async def test_running_provider_keeps_original_embedding_credential_after_configuration_change(self):
        with self.provider():
            initial = await self.client.put('/api/settings/provider', json=self.body(
                provider='openai-compatible', api_base='https://new.example/v1', model='custom',
                api_key='foreign-chat-secret', embedding_api_key='original-embedding-secret', use_chat_key=False))
        self.assertEqual(initial.status_code, 200, initial.text)
        connection = await self.store.provider_credentials('local-development')
        provider = Provider(self.store, 'local-development', uuid4(), connection['key'], connection['source'], connection=connection)
        provider.record = AsyncMock()
        captured = []
        def response(request):
            captured.append((str(request.url), request.headers['authorization']))
            return httpx.Response(200, json={'data': [{'index': 0, 'embedding': [0.1] * 1536}],
                'model': 'text-embedding-3-small', 'usage': {'prompt_tokens': 2, 'total_tokens': 2}})
        def factory(**kwargs):
            return AsyncOpenAI(**kwargs, http_client=httpx.AsyncClient(transport=httpx.MockTransport(response)))
        try:
            with self.provider():
                changed = await self.client.put('/api/settings/provider', json=self.body(api_key='current-openai-secret'))
            self.assertEqual(changed.status_code, 200, changed.text)
            with patch('backend.provider.AsyncOpenAI', side_effect=factory):
                await provider.embedding_func(['A document'])
        finally:
            await provider.close()
        self.assertEqual(captured, [(provider_settings.OPENAI_BASE + '/embeddings', 'Bearer original-embedding-secret')])

    async def test_explicit_same_key_choice_overrides_shared_embedding_key(self):
        self.settings.shared_embedding_api_key = 'organisation-embedding-key'
        body = self.body()
        with self.provider():
            response = await self.client.put('/api/settings/provider', json=body)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(response.json()['use_chat_key'])
        connection = await self.store.provider_credentials('local-development')
        self.assertEqual(connection['embedding_key'], body['api_key'])


class CompatibleProviderTest(unittest.IsolatedAsyncioTestCase):
    async def test_actual_chat_call_uses_compatible_parameters(self):
        received = []
        def response(request):
            body = json.loads(request.content)
            received.append(body)
            return httpx.Response(200, json={'id': 'test', 'object': 'chat.completion', 'created': 0,
                'model': 'custom-model', 'choices': [{'index': 0, 'message': {'role': 'assistant', 'content': 'OK'}, 'finish_reason': 'stop'}],
                'usage': {'prompt_tokens': 3, 'completion_tokens': 1, 'total_tokens': 4}})
        settings = SimpleNamespace(api_base='http://localhost:11434/v1', model='custom-model',
            embedding_api_base=provider_settings.OPENAI_BASE, embedding_model='text-embedding-3-small')
        store=SimpleNamespace(settings=settings,record_usage=AsyncMock())
        provider = Provider(store, 'test-user', uuid4(), 'local', 'personal',gateway=immediate_gateway(store))
        await provider.client.close()
        provider.client = AsyncOpenAI(api_key='local', base_url=settings.api_base,
            http_client=httpx.AsyncClient(transport=httpx.MockTransport(response)))
        try:
            self.assertEqual(await provider.llm_model_func('Hello', scp_request_options={'reasoning_effort': 'medium', 'max_completion_tokens': 321}), 'OK')
        finally:
            await provider.close()
        self.assertEqual(received[0]['max_tokens'], 321)
        self.assertNotIn('reasoning_effort', received[0])
        self.assertNotIn('max_completion_tokens', received[0])


class ProviderValidationTest(unittest.TestCase):
    def test_endpoint_rejects_embedded_credentials_and_external_http(self):
        for value in ('http://example.com/v1', 'https://secret@example.com/v1', 'https://example.com/v1?key=secret', 'file:///tmp/api'):
            with self.assertRaises(HTTPException):
                provider_settings.endpoint(value)
        self.assertEqual(provider_settings.endpoint('http://localhost:11434/v1/'), 'http://localhost:11434/v1')

    def test_nonreasoning_models_do_not_get_reasoning_parameters(self):
        options = provider_settings.generation_options({'api_base': provider_settings.OPENAI_BASE, 'model': 'gpt-4o'}, {'reasoning_effort': 'low', 'temperature': 0.2})
        self.assertNotIn('reasoning_effort', options)
        self.assertEqual(options['temperature'], 0.2)
        self.assertIn('max_tokens', options)

    def test_azure_resource_urls_resolve_to_v1_api_and_lookalikes_do_not(self):
        v1 = 'https://bron.openai.azure.com/openai/v1'
        for value in ('https://bron.openai.azure.com', 'https://BRON.openai.azure.com/',
                      'https://bron.openai.azure.com/openai/deployments/chat/chat/completions?api-version=2024-10-21'):
            self.assertEqual(provider_settings.endpoint(value), v1)
        self.assertEqual(provider_settings.endpoint('https://bron.cognitiveservices.azure.com'),
                         'https://bron.cognitiveservices.azure.com/openai/v1')
        for value in ('http://bron.openai.azure.com', 'https://bron.openai.azure.com.evil.example/v1',
                      'https://key@bron.openai.azure.com'):
            self.assertIsNone(provider_settings.azure_base(value))
        with self.assertRaises(HTTPException):
            provider_settings.configuration({'provider': 'azure-openai', 'api_base': 'https://chat.example/v1', 'model': 'chat'})
        config = provider_settings.configuration({'provider': 'openai-compatible', 'api_base': 'https://bron.openai.azure.com', 'model': 'chat'})
        self.assertEqual((config['provider'], config['api_base'], config['embedding_api_base']), ('azure-openai', v1, v1))

    def test_embedding_provider_is_chosen_independently_and_not_stored(self):
        chat = {'provider': 'openai', 'model': 'gpt-6-luna', 'embedding_model': 'embedding-deployment'}
        config = provider_settings.configuration({**chat, 'embedding_provider': 'azure-openai',
                                                  'embedding_api_base': 'https://bron.openai.azure.com'})
        self.assertEqual(config['api_base'], provider_settings.OPENAI_BASE)
        self.assertEqual(config['embedding_api_base'], 'https://bron.openai.azure.com/openai/v1')
        self.assertNotIn('embedding_provider', config)
        config = provider_settings.configuration({**chat, 'embedding_provider': 'openai',
                                                  'embedding_api_base': 'https://ignored.example/v1'})
        self.assertEqual(config['embedding_api_base'], provider_settings.OPENAI_BASE)
        for invalid in ({'embedding_provider': 'azure-openai', 'embedding_api_base': 'https://embed.example/v1'},
                        {'embedding_provider': 'other', 'embedding_api_base': 'https://embed.example/v1'}):
            with self.assertRaises(HTTPException):
                provider_settings.configuration({**chat, **invalid})

    def test_azure_deployments_use_max_completion_tokens(self):
        base = 'https://bron.openai.azure.com/openai/v1'
        options = provider_settings.generation_options({'api_base': base, 'model': 'chat-deployment'}, {'reasoning_effort': 'low', 'temperature': 0.2})
        self.assertEqual(options, {'temperature': 0.2, 'max_completion_tokens': 16384})
        reasoning = provider_settings.generation_options({'api_base': base, 'model': 'gpt-5-mini'}, {'temperature': 0.2})
        self.assertEqual(reasoning, {'reasoning_effort': 'low', 'max_completion_tokens': 16384})


class ProviderProbeTest(unittest.IsolatedAsyncioTestCase):
    config = {'api_base': provider_settings.OPENAI_BASE, 'model': 'gpt-6-luna',
              'embedding_api_base': provider_settings.OPENAI_BASE, 'embedding_model': 'text-embedding-3-small'}
    marker = 'SYNTHETIC-UPSTREAM-SECRET-MUST-NOT-LEAK'

    @staticmethod
    def chat_response(content='OK', finish_reason='stop', reasoning_tokens=0):
        return httpx.Response(200, json={'id': 'test', 'object': 'chat.completion', 'created': 0,
            'model': 'gpt-6-luna', 'choices': [{'index': 0, 'message': {'role': 'assistant', 'content': content}, 'finish_reason': finish_reason}],
            'usage': {'prompt_tokens': 8, 'completion_tokens': 256 if reasoning_tokens else 1,
                      'total_tokens': 264 if reasoning_tokens else 9,
                      'completion_tokens_details': {'reasoning_tokens': reasoning_tokens}}})

    @staticmethod
    def embedding_response(dimensions=1536):
        return httpx.Response(200, json={'data': [{'index': 0, 'embedding': [0.1] * dimensions}],
            'model': 'text-embedding-3-small', 'usage': {'prompt_tokens': 3, 'total_tokens': 3}})

    async def run_probe(self, handler, config=None):
        def factory(**kwargs):
            return AsyncOpenAI(**kwargs, http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
        with patch('backend.provider_settings.AsyncOpenAI', side_effect=factory):
            await provider_settings.probe(config or self.config, self.marker, self.marker)

    async def test_luna_probe_avoids_reasoning_exhaustion_without_changing_runtime_options(self):
        requests = []
        def response(request):
            body = json.loads(request.content)
            requests.append(body)
            if request.url.path.endswith('/embeddings'):
                return self.embedding_response()
            # Reproduces the successful upstream response that the old probe
            # rejected: all 256 tokens consumed before any visible text.
            if body.get('reasoning_effort') != 'none':
                return self.chat_response('', 'length', reasoning_tokens=256)
            return self.chat_response()
        await self.run_probe(response)
        self.assertEqual(len(requests), 2)
        self.assertEqual(requests[0]['reasoning_effort'], 'none')
        self.assertEqual(requests[0]['max_completion_tokens'], 256)
        self.assertEqual(provider_settings.generation_options(self.config, {})['reasoning_effort'], 'low')

    async def test_exhausted_valid_response_is_not_reported_as_key_or_embedding_failure(self):
        with self.assertRaises(HTTPException) as caught:
            await self.run_probe(lambda request: self.chat_response('', 'length', reasoning_tokens=256),
                                 {**self.config, 'model': 'o3'})
        self.assertEqual(caught.exception.status_code, 422)
        self.assertTrue(caught.exception.detail.startswith('Taalmodel:'))
        self.assertIn('uitvoerlimiet', caught.exception.detail)
        self.assertIn('API-verbinding werkt', caught.exception.detail)
        self.assertNotIn('1536', caught.exception.detail)

    async def test_actual_sdk_http_errors_are_stage_specific_and_sanitized(self):
        cases = [
            (401, 'invalid_api_key', 'invalid_request_error', 'niet geaccepteerd'),
            (403, 'permission_denied', 'invalid_request_error', 'schrijfrechten'),
            (404, 'model_not_found', 'invalid_request_error', 'modeltoegang'),
            (429, 'insufficient_quota', 'insufficient_quota', 'API-tegoed'),
            (429, 'credit_balance_exhausted', 'insufficient_quota', 'API-tegoed'),
            (429, 'project_spend_limit_exceeded', 'insufficient_quota', 'API-tegoed'),
            (429, 'rate_limit_exceeded', 'tokens', 'tijdelijk'),
            (400, 'unsupported_parameter', 'invalid_request_error', 'modelinstellingen'),
            (500, 'server_error', 'server_error', 'serverfout'),
        ]
        for stage in ('chat', 'embedding'):
            for status, code, kind, expected in cases:
                with self.subTest(stage=stage, status=status, code=code):
                    def response(request):
                        request_stage = 'embedding' if request.url.path.endswith('/embeddings') else 'chat'
                        if request_stage != stage:
                            return self.chat_response()
                        # Real AsyncOpenAI constructs AuthenticationError,
                        # PermissionDeniedError, NotFoundError, RateLimitError,
                        # BadRequestError or InternalServerError from this HTTP.
                        return httpx.Response(status, json={'error': {'message': self.marker + ' https://private.invalid/secret',
                            'code': code, 'type': kind, 'param': self.marker}})
                    with self.assertRaises(HTTPException) as caught:
                        await self.run_probe(response)
                    detail = caught.exception.detail
                    self.assertTrue(detail.startswith('Taalmodel:' if stage == 'chat' else 'Embeddingmodel:'))
                    self.assertIn(expected, detail)
                    self.assertNotIn(self.marker, detail)
                    self.assertNotIn('private.invalid', detail)

    async def test_actual_sdk_network_errors_are_distinct_and_sanitized(self):
        for stage in ('chat', 'embedding'):
            for error_type, expected in ((httpx.ReadTimeout, 'niet op tijd'), (httpx.ConnectError, 'niet bereikbaar')):
                with self.subTest(stage=stage, error_type=error_type):
                    def response(request):
                        request_stage = 'embedding' if request.url.path.endswith('/embeddings') else 'chat'
                        if request_stage != stage:
                            return self.chat_response()
                        raise error_type(self.marker, request=request)
                    with self.assertRaises(HTTPException) as caught:
                        await self.run_probe(response)
                    self.assertIn(expected, caught.exception.detail)
                    self.assertTrue(caught.exception.detail.startswith('Taalmodel:' if stage == 'chat' else 'Embeddingmodel:'))
                    self.assertNotIn(self.marker, caught.exception.detail)

    async def test_empty_output_and_embedding_mismatch_have_separate_explanations(self):
        with self.assertRaises(HTTPException) as empty:
            await self.run_probe(lambda request: self.chat_response('', 'stop'))
        self.assertIn('zonder leesbare tekst', empty.exception.detail)
        def response(request):
            return self.embedding_response(1535) if request.url.path.endswith('/embeddings') else self.chat_response()
        with self.assertRaises(HTTPException) as embedding:
            await self.run_probe(response)
        self.assertTrue(embedding.exception.detail.startswith('Embeddingmodel:'))
        self.assertIn('1536', embedding.exception.detail)


if __name__ == '__main__':
    unittest.main()
