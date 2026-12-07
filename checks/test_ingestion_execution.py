"""Ingestion execution contracts through HTTP and disposable PostgreSQL."""
import asyncio
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import tempfile
import unittest
from uuid import uuid4

import asyncpg
from cryptography.fernet import Fernet
from dotenv import load_dotenv
import httpx
import networkx as nx

from backend.app import create_app
from backend.config import ROOT, Settings
from backend.identity import Principal
from backend.ingestion import Ingestion
from backend.store import uid

load_dotenv(ROOT / '.env.local')
DSN = os.environ['BRON_DATABASE_URL']


class IngestionDatabaseCase(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.database = 'bron_execution_test_' + uuid4().hex[:12]
        admin = await asyncpg.connect(DSN.rsplit('/', 1)[0] + '/postgres')
        try:
            await admin.execute('CREATE DATABASE ' + self.database)
        finally:
            await admin.close()
        self.addAsyncCleanup(self.drop_database)
        self.temp = tempfile.TemporaryDirectory(dir=ROOT / 'var')
        self.addCleanup(self.temp.cleanup)
        self.settings = Settings(
            database_url=DSN.rsplit('/', 1)[0] + '/' + self.database,
            encryption_key=Fernet.generate_key().decode(), data_dir=Path(self.temp.name),
            shared_api_key='offline-fixture-key', shared_embedding_api_key='',
            dev_user='alice@scp.nl', allowed_hosts=('testserver',),
            api_base='https://api.openai.com/v1', model='gpt-6-luna',
            embedding_api_base='https://api.openai.com/v1',
            embedding_model='text-embedding-3-small',
            import_roots={'alice@scp.nl': {'Fixture': self.temp.name}})
        self.settings.dev_user = ''

        async def identity(request):
            user = request.headers.get('x-test-user', 'alice')
            return Principal(user, user + '@scp.nl')

        self.app = create_app(self.settings, identity=identity, start_workers=False)
        self.lifespan = self.app.router.lifespan_context(self.app)
        await self.lifespan.__aenter__()
        self.addAsyncCleanup(self.lifespan.__aexit__, None, None, None)
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=self.app), base_url='http://testserver')
        self.addAsyncCleanup(self.client.aclose)
        self.store = self.app.state.store
        created = await self.client.post('/api/collections', json={'name': 'Execution fixture'})
        self.assertEqual(created.status_code, 201, created.text)
        self.collection = created.json()['id']
        self.url = '/api/collections/' + self.collection

    async def drop_database(self):
        admin = await asyncpg.connect(DSN.rsplit('/', 1)[0] + '/postgres')
        try:
            await admin.execute('DROP DATABASE ' + self.database)
        finally:
            await admin.close()

    async def upload(self, name='report.txt', mode=None):
        response = await self.client.post(self.url + '/uploads',
            files={'files': (name, ('Research fixture ' + name).encode())},
            data={} if mode is None else {'mode': mode})
        self.assertEqual(response.status_code, 202, response.text)
        return response.json()['files'][0]


class IngestionExecutionTest(IngestionDatabaseCase):
    @staticmethod
    def publication_index():
        # Fresh objects: publication deliberately remaps upstream source IDs.
        graph = nx.Graph()
        graph.add_node('Bibliotheek', source_id='source', description='Onderzoek in de buurt.')
        return ({'source': {'content': 'De bibliotheek is een ontmoetingsplek.'}}, graph,
                {'chunks': [({'__id__': 'source'}, [1.] + [0.] * 1535)]}, 1)

    async def test_failure_at_end_of_publication_rolls_back_entire_index_and_can_retry(self):
        uploaded = await self.upload()
        service = Ingestion(self.store)
        job = await service.claim()
        self.assertEqual(str(job['id']), uploaded['job_id'])
        revision = await self.store.pool.fetchval('SELECT revision FROM collections WHERE id=$1', uid(self.collection))
        # Fail at the last write, after chunks, vectors, graph and document state
        # have changed. A fake commit or a failure before commit cannot test this.
        await self.store.pool.execute("""
            CREATE FUNCTION reject_publication() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN
                IF NEW.status='complete' THEN RAISE EXCEPTION 'fixture publication failure'; END IF;
                RETURN NEW;
            END $$;
            CREATE TRIGGER reject_publication BEFORE UPDATE ON jobs
            FOR EACH ROW EXECUTE FUNCTION reject_publication();
        """)
        with self.assertRaisesRegex(asyncpg.RaiseError, 'fixture publication failure'):
            await service.commit(job, *self.publication_index())
        for table in ('chunks', 'vectors', 'graph_records'):
            self.assertEqual(await self.store.pool.fetchval('SELECT count(*) FROM ' + table), 0, table)
        self.assertEqual(await self.store.pool.fetchval('SELECT status FROM documents'), 'processing')
        self.assertEqual(await self.store.pool.fetchval('SELECT status FROM jobs'), 'processing')
        self.assertEqual(await self.store.pool.fetchval('SELECT revision FROM collections WHERE id=$1', uid(self.collection)), revision)

        await self.store.pool.execute('DROP TRIGGER reject_publication ON jobs')
        await service.commit(job, *self.publication_index())
        for table in ('chunks', 'vectors', 'graph_records'):
            self.assertEqual(await self.store.pool.fetchval('SELECT count(*) FROM ' + table), 1, table)
        self.assertEqual(await self.store.pool.fetchval('SELECT status FROM documents'), 'processed')
        self.assertEqual(await self.store.pool.fetchval('SELECT status FROM jobs'), 'complete')
        self.assertEqual(await self.store.pool.fetchval('SELECT revision FROM collections WHERE id=$1', uid(self.collection)), revision + 1)
        chunk_id = await self.store.pool.fetchval('SELECT id FROM chunks')
        self.assertEqual(await self.store.pool.fetchval("SELECT payload->>'__id__' FROM vectors"), chunk_id)
        self.assertEqual(await self.store.pool.fetchval("SELECT payload->>'source_id' FROM graph_records"), chunk_id)

    async def test_expired_worker_cannot_publish_after_another_worker_takes_over(self):
        await self.upload()
        original = Ingestion(self.store)
        stale_job = await original.claim()
        await self.store.pool.execute("UPDATE jobs SET lease_until=now()-interval '1 second' WHERE id=$1", stale_job['id'])
        with self.assertRaises(ValueError):
            await original.commit(stale_job, *self.publication_index())
        replacement = Ingestion(self.store)
        current_job = await replacement.claim()
        self.assertEqual(current_job['id'], stale_job['id'])
        self.assertNotEqual(current_job['worker_id'], stale_job['worker_id'])
        with self.assertRaises(ValueError):
            await original.commit(stale_job, *self.publication_index())
        self.assertEqual(await self.store.pool.fetchval('SELECT count(*) FROM chunks'), 0)
        await replacement.commit(current_job, *self.publication_index())
        self.assertEqual(await self.store.pool.fetchval('SELECT status FROM jobs'), 'complete')
        self.assertEqual(await self.store.pool.fetchval('SELECT count(*) FROM chunks'), 1)

    async def test_default_upload_and_invalid_mode_are_atomic(self):
        uploaded = await self.upload()
        job = (await self.client.get(self.url + '/documents')).json()['jobs'][0]
        self.assertEqual(job['mode'], 'quick')
        self.assertEqual(job['document_id'], uploaded['document_id'])
        rejected = await self.client.post(self.url + '/uploads',
            files={'files': ('invalid.txt', b'Not queued')}, data={'mode': 'automatic'})
        self.assertEqual(rejected.status_code, 422, rejected.text)
        self.assertEqual(await self.store.pool.fetchval('SELECT count(*) FROM documents'), 1)
        self.assertEqual(await self.store.pool.fetchval('SELECT count(*) FROM jobs'), 1)

    async def test_batch_file_and_server_folder_preserve_mode_on_retry(self):
        capability = await self.client.get('/api/ingestion/capabilities')
        self.assertEqual(capability.status_code, 200, capability.text)
        self.assertTrue(capability.json()['batch']['available'])
        uploaded = await self.upload(mode='batch')
        folder = Path(self.temp.name) / 'incoming'
        folder.mkdir()
        (folder / 'folder.txt').write_text('A second independent research fixture.', encoding='utf-8')
        imported = await self.client.post(self.url + '/import-folder',
            json={'location': 'Fixture', 'path': 'incoming', 'mode': 'batch'})
        self.assertEqual(imported.status_code, 202, imported.text)
        jobs = (await self.client.get(self.url + '/documents')).json()['jobs']
        self.assertEqual(len(jobs), 2)
        self.assertEqual({job['mode'] for job in jobs}, {'batch'})
        jobid = uid(uploaded['job_id'])
        await self.store.pool.execute("UPDATE jobs SET status='failed',attempt=3,"
            "next_run_at=now()+interval '1 hour',wait_reason='retry' WHERE id=$1", jobid)
        await self.store.pool.execute("UPDATE documents SET status='failed' WHERE collection_id=$1 AND id=$2",
                                      uid(self.collection), uploaded['document_id'])
        await self.store.pool.execute("INSERT INTO ingestion_checkpoints(job_id,key,kind,payload) "
            "VALUES($1,'extraction','text',$2)", jobid, {'text': 'Completed private extraction'})
        retried = await self.client.post(self.url + '/jobs/' + str(jobid) + '/retry', json={})
        self.assertEqual(retried.status_code, 202, retried.text)
        row = await self.store.pool.fetchrow('SELECT mode,status,attempt,next_run_at FROM jobs WHERE id=$1', jobid)
        self.assertEqual((row['mode'], row['status'], row['attempt'], row['next_run_at']),
                         ('batch', 'pending', 0, None))
        self.assertEqual(await self.store.pool.fetchval('SELECT count(*) FROM ingestion_checkpoints WHERE job_id=$1', jobid), 1)

    async def test_capacity_wait_retains_progress_and_is_counted_separately(self):
        waiting = await self.upload('waiting.txt')
        queued = await self.upload('queued.txt')
        at = datetime.now(timezone.utc).isoformat()
        next_run = datetime.now(timezone.utc) + timedelta(minutes=3)
        progress = {'version': 1, 'phase': 'extracting', 'current': 3, 'total': 9,
            'started_at': at, 'last_activity_at': at, 'events': []}
        await self.store.pool.execute("UPDATE jobs SET wait_reason='capacity',next_run_at=$2,progress=$3 "
                                      'WHERE id=$1', uid(waiting['job_id']), next_run, progress)
        overview = await self.client.get('/api/ingestion')
        detail = await self.client.get(self.url + '/documents')
        self.assertEqual(overview.status_code, 200, overview.text)
        public = next(j for j in overview.json()['jobs'] if j['id'] == waiting['job_id'])
        detail_job = next(j for j in detail.json()['jobs'] if j['id'] == waiting['job_id'])
        self.assertEqual(public['progress']['current'], 3)
        self.assertEqual(public['progress']['last_activity_at'], at)
        self.assertEqual(public['wait_reason'], 'capacity')
        self.assertEqual(datetime.fromisoformat(public['next_run_at']), next_run)
        self.assertEqual(public['progress'], detail_job['progress'])
        summary = next(c for c in overview.json()['collections'] if c['id'] == self.collection)
        self.assertEqual([summary[k] for k in ('queued_count', 'waiting_count', 'running_count', 'pending_count')],
                         [1, 1, 0, 2])
        hidden = await self.client.get('/api/ingestion', headers={'x-test-user': 'bob'})
        self.assertEqual(hidden.json()['jobs'], [])
        claimed = await self.app.state.ingestion.claim()
        self.assertEqual(str(claimed['id']), queued['job_id'])
        self.assertEqual(await self.store.pool.fetchval('SELECT attempt FROM jobs WHERE id=$1',
                                                       uid(waiting['job_id'])), 0)
        self.assertIsNone(await self.app.state.ingestion.claim())

    async def test_unsupported_batch_is_refused_without_silent_quick_fallback(self):
        self.settings.api_base = 'https://compatible.example/v1'
        self.settings.embedding_api_base = self.settings.api_base
        capability = (await self.client.get('/api/ingestion/capabilities')).json()['batch']
        self.assertFalse(capability['available'])
        self.assertEqual(capability['reason_code'], 'unsupported_provider')
        rejected = await self.client.post(self.url + '/uploads',
            files={'files': ('batch.txt', b'Unsupported route')}, data={'mode': 'batch'})
        self.assertEqual(rejected.status_code, 422, rejected.text)
        self.assertEqual(await self.store.pool.fetchval('SELECT count(*) FROM jobs'), 0)
        await self.upload(mode='quick')

    async def test_legacy_job_migrates_to_quick_and_reopen_is_idempotent(self):
        original = await self.upload()
        await self.store.close()
        legacy = await asyncpg.connect(self.settings.database_url)
        try:
            # An existing installation has jobs before execution-mode columns exist.
            for column in ('mode', 'phase', 'wait_reason', 'next_run_at',
                           'input_fingerprint', 'credential_fingerprint'):
                await legacy.execute('ALTER TABLE jobs DROP COLUMN ' + column + ' CASCADE')
        finally:
            await legacy.close()
        await self.store.open()
        await self.store.close()
        await self.store.open()
        row = await self.store.pool.fetchrow('SELECT mode,status,document_id FROM jobs WHERE id=$1', uid(original['job_id']))
        self.assertEqual((row['mode'], row['status'], row['document_id']),
                         ('quick', 'pending', original['document_id']))
        self.assertEqual(len((await self.client.get(self.url + '/documents')).json()['documents']), 1)

    async def test_usage_commit_is_atomic_and_repeated_result_is_not_double_charged(self):
        job = await self.upload()
        event = uuid4()
        values = ('alice', self.collection, job['job_id'], 'ingestion_llm',
                  'offline', 'organisation', {'prompt_tokens': 15, 'completion_tokens': 4})
        with self.assertRaises(RuntimeError):
            async with self.store.pool.acquire() as db, db.transaction():
                await self.store.record_usage(*values, connection=db, event_id=event)
                raise RuntimeError('Simulated result-persistence failure')
        self.assertEqual(await self.store.pool.fetchval('SELECT count(*) FROM usage_events'), 0)
        await asyncio.gather(*(self.store.record_usage(*values, event_id=event) for _ in range(3)))
        usage = (await self.client.get('/api/usage')).json()['rows']
        self.assertEqual(len(usage), 1)
        self.assertEqual((usage[0]['calls'], usage[0]['input_tokens'], usage[0]['output_tokens']), (1, 15, 4))

    async def test_explicit_retry_keeps_verified_results_and_does_not_resubmit_uncertain_batches(self):
        response = {'id': 'completed-provider-result', 'choices': [{'message': {'content': 'Verified answer'}}]}
        for mode in ('quick', 'batch'):
            with self.subTest(mode=mode):
                upload = await self.upload(mode + '.txt', mode=mode)
                jobid = uid(upload['job_id'])
                await self.store.pool.execute("UPDATE jobs SET status='failed',wait_reason='uncertain' WHERE id=$1", jobid)
                await self.store.pool.execute("UPDATE documents SET status='failed' WHERE collection_id=$1 AND id=$2",
                                             uid(self.collection), upload['document_id'])
                for key, state, result in (('known', 'complete', response), ('lost', 'uncertain', None)):
                    await self.store.pool.execute("INSERT INTO ingestion_requests(job_id,request_key,endpoint,body,status,response) "
                        "VALUES($1,$2,'/chat/completions',$3,$4,$5)", jobid, key,
                        {'model': 'gpt-6-luna', 'messages': []}, state, result)
                retried = await self.client.post(self.url + '/jobs/' + str(jobid) + '/retry', json={})
                self.assertEqual(retried.status_code, 202, retried.text)
                saved = {r['request_key']: r for r in await self.store.pool.fetch(
                    'SELECT request_key,status,response FROM ingestion_requests WHERE job_id=$1', jobid)}
                self.assertEqual((saved['known']['status'], saved['known']['response']), ('complete', response))
                self.assertEqual(saved['lost']['status'], 'pending' if mode == 'quick' else 'uncertain')
                self.assertEqual(await self.store.pool.fetchval('SELECT mode FROM jobs WHERE id=$1', jobid), mode)

    async def test_document_deletion_discards_retained_work_and_fences_late_publication(self):
        upload = await self.upload()
        service = Ingestion(self.store)
        claimed = await service.claim()
        self.assertEqual(str(claimed['id']), upload['job_id'])
        await self.store.pool.execute("INSERT INTO ingestion_checkpoints(job_id,key,kind,payload) "
            "VALUES($1,'extraction','text',$2)", claimed['id'], {'text': 'Private extraction'})
        await self.store.pool.execute("INSERT INTO ingestion_requests(job_id,request_key,endpoint,body,status,response) "
            "VALUES($1,'request','/v1/chat/completions',$2,'complete',$3)",
            claimed['id'], {'messages': []}, {'choices': []})
        await self.store.pool.execute('DELETE FROM documents WHERE collection_id=$1 AND id=$2',
                                     uid(self.collection), upload['document_id'])
        self.assertEqual(await self.store.pool.fetchval('SELECT count(*) FROM ingestion_checkpoints'), 0)
        self.assertEqual(await self.store.pool.fetchval('SELECT count(*) FROM ingestion_requests'), 0)
        with self.assertRaises(ValueError):
            await service.commit(claimed, {}, nx.Graph(), {}, None)
        self.assertEqual(await self.store.pool.fetchval('SELECT count(*) FROM chunks'), 0)
        self.assertEqual(await self.store.pool.fetchval('SELECT count(*) FROM documents'), 0)


if __name__ == '__main__':
    unittest.main()
