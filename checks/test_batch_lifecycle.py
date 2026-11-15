"""Adversarial Batch boundaries through real PostgreSQL and the OpenAI SDK.

HTTP is intercepted in memory. These tests exercise ownership loss, transient
downloads and durable remote cleanup without sending documents to a provider.
"""
import json
import time
from unittest.mock import patch
from uuid import uuid4

import httpx
from openai import AsyncOpenAI

from backend.ingestion import Ingestion
from backend.ingestion_batch import BatchExecution, BatchPending, BatchRecoveryRequired, cleanup_deleted_batches
from backend.ingestion_checkpoint import IngestionCheckpoint, RecoveryRequired
from backend.provider import Provider
from backend.provider_gateway import ProviderDeferred
from checks.test_ingestion_execution import IngestionDatabaseCase


class BatchLifecycleTests(IngestionDatabaseCase):
    async def fixture(self, state='prepared', input_id=None, batch_id=None):
        uploaded = await self.upload(mode='batch')
        job = await Ingestion(self.store).claim()
        document = await self.store.pool.fetchrow(
            'SELECT * FROM documents WHERE collection_id=$1 AND id=$2', job['collection_id'], job['document_id'])
        connection = await self.store.provider_credentials('alice')
        checkpoint = IngestionCheckpoint(self.store, job)
        await checkpoint.prepare(connection, document)
        provider = Provider(self.store, 'alice', job['collection_id'], connection['key'], connection['source'],
                            job['id'], purpose='ingestion', connection=connection)
        await provider.client.close()
        self.addAsyncCleanup(provider.close)
        self.requests = []
        self.handler = None

        async def transport(request):
            self.requests.append((request.method, request.url.path))
            return await self.handler(request)

        def client(**kwargs):
            return AsyncOpenAI(**kwargs, http_client=httpx.AsyncClient(transport=httpx.MockTransport(transport)))

        self.client_factory = client
        provider.client = client(api_key='offline-fixture-key', base_url='https://api.openai.com/v1', max_retries=0)
        self.clients = patch('backend.ingestion_batch.AsyncOpenAI', client)
        self.clients.start()
        self.addCleanup(self.clients.stop)
        body = {'model': 'gpt-6-luna', 'messages': [{'role': 'user', 'content': 'Synthetic report only.'}]}
        key = await checkpoint.put_pending('/chat/completions', body)
        execution = BatchExecution(self.store, job, provider, checkpoint)
        credential, encrypted = execution._credential('/chat/completions')
        row = dict(await self.store.pool.fetchrow('''INSERT INTO ingestion_batches
            (id,job_id,user_id,credential_group,credential_ciphertext,endpoint,model,request_ids,input_tokens,
             state,input_file_id,provider_batch_id)
            VALUES($1,$2,'alice',$3,$4,'/chat/completions','gpt-6-luna',$5,10,$6,$7,$8) RETURNING *''',
            uuid4(), job['id'], credential, encrypted, [key], state, input_id, batch_id))
        return execution, row, key, uploaded

    def batch_result(self, row, **values):
        return {'id': row['provider_batch_id'] or 'batch-fixture', 'object': 'batch',
                'endpoint': '/v1/chat/completions', 'completion_window': '24h',
                'input_file_id': row['input_file_id'] or 'file-input', 'created_at': int(time.time()),
                'status': 'completed', 'output_file_id': 'file-output', 'error_file_id': None,
                'request_counts': {'total': 1, 'completed': 1, 'failed': 0}, **values}

    def completed_line(self, key):
        return json.dumps({'custom_id': key, 'response': {'status_code': 200, 'request_id': 'request-fixture',
            'body': {'id': 'chatcmpl-fixture', 'object': 'chat.completion', 'model': 'gpt-6-luna',
                     'choices': [{'index': 0, 'finish_reason': 'stop',
                                  'message': {'role': 'assistant', 'content': 'A valid synthetic result.'}}],
                     'usage': {'prompt_tokens': 10, 'completion_tokens': 5, 'total_tokens': 15}}}})

    async def test_takeover_during_upload_retains_file_id_without_submitting_batch(self):
        execution, row, _, _ = await self.fixture()

        async def handler(request):
            self.assertEqual((request.method, request.url.path), ('POST', '/v1/files'))
            # No job transaction may span HTTP. Another worker can acquire the
            # lease while this upload's response is in flight.
            import asyncio
            async with asyncio.timeout(2):
                await self.store.pool.execute('UPDATE jobs SET worker_id=$2 WHERE id=$1', row['job_id'], uuid4())
            return httpx.Response(200, json={'id': 'file-late-known', 'object': 'file', 'bytes': 100,
                'created_at': int(time.time()), 'filename': f"bron-{row['id']}.jsonl", 'purpose': 'batch'})

        self.handler = handler
        try:
            await execution._submit(row)
        except RecoveryRequired:
            pass
        saved = await self.store.pool.fetchrow('SELECT * FROM ingestion_batches WHERE id=$1', row['id'])
        self.assertEqual(saved['input_file_id'], 'file-late-known')
        self.assertIsNone(saved['provider_batch_id'])
        self.assertNotIn(('POST', '/v1/batches'), self.requests)

    async def test_transient_output_download_defers_then_records_exact_result_once(self):
        execution, row, key, _ = await self.fixture('submitted', 'file-input', 'batch-fixture')
        downloads = 0

        async def handler(request):
            nonlocal downloads
            if request.url.path == '/v1/batches/batch-fixture':
                return httpx.Response(200, json=self.batch_result(row))
            if request.url.path == '/v1/files/file-output/content':
                downloads += 1
                if downloads == 1:
                    return httpx.Response(503, json={'error': {'message': 'Fixture unavailable', 'type': 'server_error'}})
                return httpx.Response(200, text=self.completed_line(key))
            if request.method == 'DELETE':
                return httpx.Response(200, json={'id': request.url.path.rsplit('/', 1)[-1], 'object': 'file', 'deleted': True})
            self.fail(f'Unexpected fixture request: {request.method} {request.url.path}')

        self.handler = handler
        with self.assertRaises(ProviderDeferred):
            await execution.prepare()
        saved = await self.store.pool.fetchrow('SELECT state,next_poll_at>now() AS deferred FROM ingestion_batches WHERE id=$1', row['id'])
        self.assertEqual((saved['state'], saved['deferred']), ('submitted', True))
        self.assertEqual(await self.store.pool.fetchval('SELECT count(*) FROM usage_events'), 0)
        await self.store.pool.execute('UPDATE ingestion_batches SET next_poll_at=now() WHERE id=$1', row['id'])
        await execution.prepare()
        await execution.prepare()
        self.assertEqual(await self.store.pool.fetchval('SELECT status FROM ingestion_requests'), 'complete')
        self.assertEqual(await self.store.pool.fetchval('SELECT count(*) FROM usage_events'), 1)
        self.assertEqual(downloads, 2)

    async def test_failed_external_delete_retains_cleanup_credential_until_retry_succeeds(self):
        _, row, _, _ = await self.fixture('submitted', 'file-input', 'batch-fixture')
        await self.store.pool.execute('DELETE FROM jobs WHERE id=$1', row['job_id'])
        fail_delete = True
        deleted = set()

        async def handler(request):
            if request.url.path == '/v1/batches/batch-fixture':
                return httpx.Response(200, json=self.batch_result(row))
            if request.method == 'DELETE':
                identifier = request.url.path.rsplit('/', 1)[-1]
                if identifier == 'file-input' and fail_delete:
                    return httpx.Response(503, json={'error': {'message': 'Fixture unavailable', 'type': 'server_error'}})
                if identifier in deleted:
                    return httpx.Response(404, json={'error': {'message': 'Already deleted', 'type': 'invalid_request_error'}})
                deleted.add(identifier)
                return httpx.Response(200, json={'id': identifier, 'object': 'file', 'deleted': True})
            self.fail(f'Unexpected fixture request: {request.method} {request.url.path}')

        self.handler = handler
        await cleanup_deleted_batches(self.store)
        saved = await self.store.pool.fetchrow('SELECT state,credential_ciphertext FROM ingestion_batches WHERE id=$1', row['id'])
        self.assertNotEqual(saved['state'], 'cleaned')
        self.assertTrue(saved['credential_ciphertext'])
        fail_delete = False
        await self.store.pool.execute('UPDATE ingestion_batches SET next_poll_at=now() WHERE id=$1', row['id'])
        await cleanup_deleted_batches(self.store)
        saved = await self.store.pool.fetchrow('SELECT state,credential_ciphertext FROM ingestion_batches WHERE id=$1', row['id'])
        self.assertEqual((saved['state'], saved['credential_ciphertext']), ('cleaned', ''))
        self.assertEqual(deleted, {'file-input', 'file-output'})

    async def test_deleted_ambiguous_upload_finds_only_its_exact_remote_filename(self):
        _, row, _, _ = await self.fixture('uploading')
        await self.store.pool.execute('DELETE FROM jobs WHERE id=$1', row['job_id'])

        async def handler(request):
            if request.method == 'GET' and request.url.path == '/v1/batches':
                return httpx.Response(200, json={'object': 'list', 'data': [], 'has_more': False})
            if request.method == 'GET' and request.url.path == '/v1/files':
                data = [{'id': identifier, 'object': 'file', 'bytes': 100, 'created_at': int(time.time()),
                         'filename': filename, 'purpose': 'batch'} for identifier, filename in (
                             ('file-unrelated', 'bron-some-other-job.jsonl'),
                             ('file-orphan', f"bron-{row['id']}.jsonl"))]
                return httpx.Response(200, json={'object': 'list', 'data': data, 'has_more': False})
            if request.method == 'DELETE':
                self.assertEqual(request.url.path, '/v1/files/file-orphan')
                return httpx.Response(200, json={'id': 'file-orphan', 'object': 'file', 'deleted': True})
            self.fail(f'Unexpected fixture request: {request.method} {request.url.path}')

        self.handler = handler
        await cleanup_deleted_batches(self.store)
        saved = await self.store.pool.fetchrow('SELECT state,credential_ciphertext FROM ingestion_batches WHERE id=$1', row['id'])
        self.assertEqual((saved['state'], saved['credential_ciphertext']), ('cleaned', ''))
        self.assertIn(('DELETE', '/v1/files/file-orphan'), self.requests)
        self.assertNotIn(('DELETE', '/v1/files/file-unrelated'), self.requests)

    async def test_deleted_upload_still_in_flight_keeps_cleanup_intent(self):
        _, row, _, _ = await self.fixture('uploading')
        await self.store.pool.execute('DELETE FROM jobs WHERE id=$1', row['job_id'])
        visible = False

        async def handler(request):
            if request.method == 'GET' and request.url.path == '/v1/batches':
                return httpx.Response(200, json={'object': 'list', 'data': [], 'has_more': False})
            if request.method == 'GET' and request.url.path == '/v1/files':
                data = [{'id': 'file-eventual', 'object': 'file', 'bytes': 100,
                         'created_at': int(time.time()), 'filename': f"bron-{row['id']}.jsonl", 'purpose': 'batch'}] if visible else []
                return httpx.Response(200, json={'object': 'list', 'data': data, 'has_more': False})
            if request.method == 'DELETE':
                self.assertEqual(request.url.path, '/v1/files/file-eventual')
                return httpx.Response(200, json={'id': 'file-eventual', 'object': 'file', 'deleted': True})
            self.fail(f'Unexpected fixture request: {request.method} {request.url.path}')

        self.handler = handler
        await cleanup_deleted_batches(self.store)
        saved = await self.store.pool.fetchrow('SELECT state,credential_ciphertext FROM ingestion_batches WHERE id=$1', row['id'])
        self.assertNotEqual(saved['state'], 'cleaned', 'An in-flight upload cannot be declared deleted from an empty listing.')
        self.assertTrue(saved['credential_ciphertext'])
        visible = True
        await self.store.pool.execute('UPDATE ingestion_batches SET next_poll_at=now() WHERE id=$1', row['id'])
        await cleanup_deleted_batches(self.store)
        self.assertEqual(await self.store.pool.fetchval('SELECT state FROM ingestion_batches WHERE id=$1', row['id']), 'cleaned')
        self.assertIn(('DELETE', '/v1/files/file-eventual'), self.requests)

    async def test_transient_reconciliation_retains_intent_and_finds_existing_batch_without_post(self):
        execution, row, _, _ = await self.fixture('submitting', 'file-input')
        listings = 0

        async def handler(request):
            nonlocal listings
            if request.method == 'GET' and request.url.path == '/v1/batches':
                listings += 1
                if listings == 1:
                    return httpx.Response(503, headers={'Retry-After': '120'},
                                          json={'error': {'message': 'Fixture unavailable', 'type': 'server_error'}})
                value = self.batch_result(row, status='in_progress', metadata={'bron_intent': str(row['id'])})
                return httpx.Response(200, json={'object': 'list', 'data': [value], 'has_more': False})
            if request.method == 'GET' and request.url.path == '/v1/batches/batch-fixture':
                return httpx.Response(200, json=self.batch_result(row, status='in_progress'))
            self.fail(f'Reconciliation must not resubmit: {request.method} {request.url.path}')

        self.handler = handler
        with self.assertRaises(ProviderDeferred):
            await execution.prepare()
        self.assertEqual(await self.store.pool.fetchval('SELECT state FROM ingestion_batches WHERE id=$1', row['id']), 'submitting')
        delay = await self.store.pool.fetchval('SELECT extract(epoch FROM next_poll_at-now()) FROM ingestion_batches WHERE id=$1', row['id'])
        self.assertGreaterEqual(float(delay), 115, 'Provider Retry-After must reach the durable schedule.')
        await self.store.pool.execute('UPDATE ingestion_batches SET next_poll_at=now() WHERE id=$1', row['id'])
        with self.assertRaises(ProviderDeferred):
            await execution.prepare()
        saved = await self.store.pool.fetchrow('SELECT state,provider_batch_id FROM ingestion_batches WHERE id=$1', row['id'])
        self.assertEqual((saved['state'], saved['provider_batch_id']), ('submitted', 'batch-fixture'))
        self.assertTrue(all(method == 'GET' for method, _ in self.requests))

    async def test_matching_intent_with_wrong_input_file_is_never_adopted(self):
        execution, row, _, _ = await self.fixture('submitting', 'file-input')

        async def handler(request):
            self.assertEqual((request.method, request.url.path), ('GET', '/v1/batches'))
            value = self.batch_result(row, input_file_id='file-unrelated', metadata={'bron_intent': str(row['id'])})
            return httpx.Response(200, json={'object': 'list', 'data': [value], 'has_more': False})

        self.handler = handler
        with self.assertRaises(BatchRecoveryRequired) as failed:
            await execution.prepare()
        self.assertEqual(failed.exception.reason, 'batch_incomplete')
        self.assertIsNone(await self.store.pool.fetchval('SELECT provider_batch_id FROM ingestion_batches WHERE id=$1', row['id']))
        self.assertEqual(await self.store.pool.fetchval('SELECT count(*) FROM usage_events'), 0)

    async def test_explicit_retry_after_fixed_permissions_submits_a_new_safe_intent(self):
        execution, row, key, uploaded = await self.fixture()
        denied = True

        async def handler(request):
            if request.method == 'POST' and request.url.path == '/v1/files':
                if denied:
                    return httpx.Response(403, json={'error': {'message': 'Fixture permission denied', 'type': 'permission_error'}})
                return httpx.Response(200, json={'id': 'file-input', 'object': 'file', 'bytes': 100,
                    'created_at': int(time.time()), 'filename': 'fixture.jsonl', 'purpose': 'batch'})
            if request.method == 'POST' and request.url.path == '/v1/batches':
                submitted = json.loads(request.content)
                return httpx.Response(200, json=self.batch_result(row, status='validating', metadata=submitted['metadata']))
            self.fail(f'Unexpected fixture request: {request.method} {request.url.path}')

        self.handler = handler
        with self.assertRaises(BatchRecoveryRequired):
            await execution._submit(row)
        service = Ingestion(self.store)
        with patch('backend.provider.AsyncOpenAI', self.client_factory):
            await service.process(execution.job)
        self.assertEqual(await self.store.pool.fetchval('SELECT status FROM jobs WHERE id=$1', row['job_id']), 'failed')
        denied = False
        retried = await self.client.post(self.url + '/jobs/' + uploaded['job_id'] + '/retry', json={})
        self.assertEqual(retried.status_code, 202, retried.text)
        self.assertIsNone(await self.store.pool.fetchval('SELECT job_id FROM ingestion_batches WHERE id=$1', row['id']))
        job = await service.claim()
        document = await self.store.pool.fetchrow('SELECT * FROM documents WHERE collection_id=$1 AND id=$2',
                                                  job['collection_id'], job['document_id'])
        checkpoint = IngestionCheckpoint(self.store, job)
        await checkpoint.prepare(await self.store.provider_credentials('alice'), document)
        resumed = BatchExecution(self.store, job, execution.provider, checkpoint)
        body = checkpoint.records[key]['body']
        with self.assertRaises(BatchPending):
            await resumed.request('/chat/completions', body, None, None)
        with self.assertRaises(ProviderDeferred):
            await resumed.finish_discovery()
        active = await self.store.pool.fetch('SELECT id,state,provider_batch_id FROM ingestion_batches WHERE job_id=$1', job['id'])
        self.assertEqual(len(active), 1)
        self.assertNotEqual(active[0]['id'], row['id'])
        self.assertEqual((active[0]['state'], active[0]['provider_batch_id']), ('submitted', 'batch-fixture'))
        self.assertEqual(self.requests.count(('POST', '/v1/batches')), 1)
