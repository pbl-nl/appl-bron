"""A complete Batch upload/restart/publication through real PostgreSQL and SDK."""
from collections import Counter
from email import policy
from email.parser import BytesParser
import json
import logging
import time
from unittest.mock import patch

import httpx
from openai import AsyncOpenAI

from backend.ingestion import Ingestion
from backend.store import uid
from checks.test_ingestion_batch import answer
from checks.test_ingestion_execution import IngestionDatabaseCase


class BatchWorkflowTests(IngestionDatabaseCase):
    async def test_uploaded_batch_recovers_partial_results_and_publishes_once_after_restarts(self):
        for name in ('lightrag', 'nano-vectordb'):
            logger = logging.getLogger(name)
            self.addCleanup(logger.setLevel, logger.level)
            logger.setLevel(logging.CRITICAL)
        remote_files, batches = {}, {}
        executions, submissions = Counter(), Counter()
        expired_key = None
        remote_counter = 0

        async def transport(request):
            nonlocal remote_counter, expired_key
            path = request.url.path
            if request.method == 'POST' and path == '/v1/files':
                message = BytesParser(policy=policy.default).parsebytes(
                    ('Content-Type: ' + request.headers['content-type'] + '\r\n\r\n').encode() + await request.aread())
                upload = next(part for part in message.iter_parts() if part.get_filename())
                records = [json.loads(line) for line in upload.get_payload(decode=True).splitlines()]
                self.assertTrue(records)
                self.assertEqual(len(records), len({record['custom_id'] for record in records}))
                identifier = f'file-{len(remote_files) + 1}-{remote_counter}'
                remote_counter += 1
                remote_files[identifier] = records
                return httpx.Response(200, json={'id': identifier, 'object': 'file', 'bytes': 100,
                    'created_at': int(time.time()), 'filename': upload.get_filename(), 'purpose': 'batch'})
            if request.method == 'POST' and path == '/v1/batches':
                body = json.loads(request.content)
                self.assertEqual(body['completion_window'], '24h')
                records = remote_files[body['input_file_id']]
                self.assertTrue(all(record['url'] == body['endpoint'] for record in records))
                identifier = f'batch-{len(batches)+1}'
                output, failed = [], []
                for record in reversed(records):
                    key = record['custom_id']
                    submissions[key] += 1
                    if expired_key is None and record['url'] == '/v1/chat/completions':
                        expired_key = key
                        failed.append({'custom_id': key, 'error': {'code': 'batch_expired'}})
                        continue
                    executions[key] += 1
                    output.append({'custom_id': key, 'response': {'status_code': 200, 'request_id': 'req-' + key,
                        'body': answer(record['url'][3:], record['body'])}})
                output_id, error_id = identifier + '-output', identifier + '-errors' if failed else None
                remote_files[output_id] = '\n'.join(map(json.dumps, output))
                if failed:
                    remote_files[error_id] = '\n'.join(map(json.dumps, failed))
                batches[identifier] = {'id': identifier, 'object': 'batch', 'created_at': int(time.time()),
                    **body, 'status': 'expired' if failed else 'completed', 'output_file_id': output_id,
                    'error_file_id': error_id, 'request_counts': {'total': len(records), 'completed': len(output),
                                                               'failed': len(failed)}}
                return httpx.Response(200, json={**batches[identifier], 'status': 'in_progress'})
            if request.method == 'GET' and path.startswith('/v1/batches/'):
                return httpx.Response(200, json=batches[path.rsplit('/', 1)[-1]])
            if request.method == 'GET' and path.endswith('/content'):
                return httpx.Response(200, text=remote_files[path.split('/')[-2]])
            if request.method == 'DELETE' and path.startswith('/v1/files/'):
                identifier = path.rsplit('/', 1)[-1]
                remote_files.pop(identifier, None)
                return httpx.Response(200, json={'id': identifier, 'object': 'file', 'deleted': True})
            self.fail(f'Batch must never fall through to a regular model API: {request.method} {path}')

        def client(**kwargs):
            return AsyncOpenAI(**kwargs, http_client=httpx.AsyncClient(transport=httpx.MockTransport(transport)))

        text = ' '.join(f'Bevinding{i}: onderzoekers bespreken hun gemeenschap.' for i in range(300))
        response = await self.client.post(self.url + '/uploads',
            files={'files': ('synthetic-batch.txt', text.encode())}, data={'mode': 'batch'})
        self.assertEqual(response.status_code, 202, response.text)
        uploaded = response.json()['files'][0]
        waits = 0
        with patch('backend.provider.AsyncOpenAI', client), patch('backend.ingestion_batch.AsyncOpenAI', client):
            for _ in range(30):
                # A fresh worker instance/provider each time; only PostgreSQL
                # checkpoints, submission intents and results survive.
                service = Ingestion(self.store)
                job = await service.claim()
                self.assertIsNotNone(job)
                await service.process(job)
                saved = await self.store.pool.fetchrow('SELECT * FROM jobs WHERE id=$1', job['id'])
                if saved['status'] == 'complete':
                    break
                self.assertEqual(saved['status'], 'pending', saved['error'])
                self.assertEqual(saved['wait_reason'], 'batch')
                self.assertEqual(saved['attempt'], 0, 'Normal batch waiting must not spend failure attempts.')
                self.assertIsNone(saved['worker_id'])
                self.assertIsNone(saved['lease_until'])
                waits += 1
                await self.store.pool.execute('UPDATE jobs SET next_run_at=now() WHERE id=$1', job['id'])
                await self.store.pool.execute('UPDATE ingestion_batches SET next_poll_at=now() WHERE job_id=$1', job['id'])
            self.assertEqual(saved['status'], 'complete')
        self.assertGreater(waits, 2)
        self.assertIsNotNone(expired_key)
        self.assertEqual(submissions[expired_key], 2, 'Retry only the known unexecuted expired request.')
        self.assertTrue(all(count == 1 for count in executions.values()), 'No completed provider result may run twice.')
        self.assertEqual(await self.store.pool.fetchval('SELECT count(*) FROM usage_events'), len(executions))
        self.assertEqual(await self.store.pool.fetchval("SELECT count(*) FROM usage_events WHERE execution_mode='batch'"), len(executions))
        self.assertEqual(await self.store.pool.fetchval('SELECT status FROM documents WHERE collection_id=$1 AND id=$2',
            uid(self.collection), uploaded['document_id']), 'processed')
        self.assertGreater(await self.store.pool.fetchval('SELECT count(*) FROM chunks'), 2)
        self.assertGreater(await self.store.pool.fetchval('SELECT count(*) FROM graph_records'), 0)
        self.assertEqual(set(await self.store.pool.fetch('SELECT DISTINCT namespace FROM vectors')),
                         {('chunks',), ('entities',), ('relationships',)})
        self.assertEqual(await self.store.pool.fetchval("SELECT count(*) FROM ingestion_requests WHERE status<>'complete'"), 0)
        self.assertEqual(await self.store.pool.fetchval("SELECT count(*) FROM ingestion_batches WHERE credential_ciphertext<>''"), 0)
        self.assertEqual(remote_files, {}, 'Retrieved private provider files are cleaned up.')


if __name__ == '__main__':
    import unittest
    unittest.main()
