"""Regular-user background ingestion visibility against isolated PostgreSQL."""
import asyncio
import os
from pathlib import Path
import tempfile
import unittest
from uuid import uuid4

import asyncpg
from cryptography.fernet import Fernet
from dotenv import load_dotenv
import httpx

from backend.app import create_app
from backend.config import ROOT, Settings, DEFAULT_COLLECTION
from backend.identity import Principal
from backend.store import uid
from backend.ingestion_progress import IngestionProgress

load_dotenv(ROOT / '.env.local')
DSN = os.environ['BRON_DATABASE_URL']


class IngestionOverviewTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.database = 'bron_progress_test_' + uuid4().hex[:10]
        connection = await asyncpg.connect(DSN.rsplit('/', 1)[0] + '/postgres')
        await connection.execute('CREATE DATABASE ' + self.database)
        await connection.close()
        self.temp = tempfile.TemporaryDirectory(dir=ROOT / 'var')
        settings = Settings(database_url=DSN.rsplit('/', 1)[0] + '/' + self.database,
            encryption_key=Fernet.generate_key().decode(), data_dir=Path(self.temp.name),
            dev_user='fixture@scp.nl', allowed_hosts=('testserver',), admin_emails=('admin@scp.nl',))
        settings.dev_user = ''
        async def identity(request):
            user = request.headers.get('x-test-user', 'alice')
            return Principal(user, user + '@scp.nl')
        self.app = create_app(settings, identity=identity, start_workers=False)
        self.lifespan = self.app.router.lifespan_context(self.app)
        await self.lifespan.__aenter__()
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app), base_url='http://testserver')
        self.store = self.app.state.store
        self.collection = (await self.client.post('/api/collections', json={'name': 'Mijn import', 'kind': 'personal'})).json()['id']

    async def asyncTearDown(self):
        await self.client.aclose()
        await self.lifespan.__aexit__(None, None, None)
        self.temp.cleanup()
        connection = await asyncpg.connect(DSN.rsplit('/', 1)[0] + '/postgres')
        await connection.execute('DROP DATABASE ' + self.database)
        await connection.close()

    async def document(self, number, status='pending', collection=None, user='alice', job=True):
        cid = uid(collection or self.collection)
        await self.store.pool.execute('''INSERT INTO documents(collection_id,id,title,filename,sha256,storage_path,status,uploaded_by)
            VALUES($1,$2,$3,$4,$5,$6,$7,$8)''', cid, number, 'Rapport ' + str(number), str(number) + '.pdf',
            'hash-' + str(number), 'PRIVATE-SERVER-PATH', status, user)
        if job:
            jobid = uuid4()
            await self.store.pool.execute('''INSERT INTO jobs(id,collection_id,document_id,user_id,status,stage)
                VALUES($1,$2,$3,$4,$5,$6)''', jobid, cid, number, user,
                {'processed': 'complete', 'deleted': 'complete'}.get(status, status), 'In wachtrij')
            return jobid

    async def overview(self, user='alice'):
        response = await self.client.get('/api/ingestion', headers={'x-test-user': user})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertNotIn('PRIVATE-SERVER-PATH', response.text)
        return response.json()

    async def test_regular_user_sees_background_queue_failure_and_completion(self):
        first = await self.document(1)
        await self.document(2, 'failed')
        await self.document(3, 'processed')
        await self.document(4, 'deleted')
        await self.store.pool.execute("UPDATE jobs SET error='SECRET-UPSTREAM-TEXT',stage='SECRET-UPSTREAM-STAGE' WHERE document_id=2")
        state = await self.overview()
        collection = next(c for c in state['collections'] if c['id'] == self.collection)
        self.assertEqual([collection[k] for k in ('queued_count', 'running_count', 'failed_count', 'document_count', 'total_count', 'pending_count')], [1, 0, 1, 1, 3, 1])
        self.assertEqual(len(state['jobs']), 3)
        self.assertTrue(all(j['mine'] for j in state['jobs']))
        self.assertNotIn('SECRET-UPSTREAM', str(state))
        self.assertFalse(state['truncated'])
        await self.store.pool.execute("UPDATE documents SET status='processed' WHERE collection_id=$1 AND id=1", uid(self.collection))
        await self.store.pool.execute("UPDATE jobs SET status='complete',stage='Beschikbaar voor vragen' WHERE id=$1", first)
        ready = next(c for c in (await self.overview())['collections'] if c['id'] == self.collection)
        self.assertEqual(ready['pending_count'], 0)
        self.assertEqual(ready['document_count'], 2)

    async def test_permissions_and_latest_job_per_document(self):
        old = await self.document(1, 'failed')
        await self.store.pool.execute('''INSERT INTO jobs(id,collection_id,document_id,user_id,status,created_at)
            VALUES($1,$2,1,'alice','pending',now()+interval '1 second')''', uuid4(), uid(self.collection))
        state = await self.overview()
        self.assertEqual(len(state['jobs']), 1)
        self.assertNotEqual(state['jobs'][0]['id'], str(old))
        self.assertEqual(state['jobs'][0]['status'], 'pending')
        for user in ('bob', 'admin'):
            hidden = await self.overview(user)
            self.assertNotIn(self.collection, [c['id'] for c in hidden['collections']])
            self.assertFalse(hidden['jobs'])
        await self.document(2, 'processed', collection=DEFAULT_COLLECTION)
        shared = await self.overview('bob')
        self.assertEqual(len(shared['jobs']), 1)
        self.assertFalse(shared['jobs'][0]['mine'])
        self.assertFalse(next(c for c in shared['collections'] if c['id'] == str(DEFAULT_COLLECTION))['can_write'])

    async def test_progress_is_authorized_persists_terminal_state_and_checks_worker(self):
        jobid = await self.document(1, 'processing')
        worker = uuid4()
        await self.store.pool.execute('UPDATE jobs SET worker_id=$2 WHERE id=$1', jobid, worker)
        job = {'id': jobid, 'worker_id': worker}
        async with IngestionProgress(self.store, job) as progress:
            progress.set_phase('extracting', current=3, total=28)
            await progress.flush()
            state = (await self.overview())['jobs'][0]
            self.assertEqual((state['progress']['current'], state['progress']['total']), (3, 28))
            self.assertFalse((await self.overview('bob'))['jobs'])
            detail = await self.client.get(f'/api/collections/{self.collection}/documents')
            self.assertEqual(detail.json()['jobs'][0]['progress'], state['progress'])
            await self.store.pool.execute("UPDATE jobs SET status='complete' WHERE id=$1", jobid)
            await self.store.pool.execute("UPDATE documents SET status='processed' WHERE collection_id=$1 AND id=1", uid(self.collection))
            progress.finish('complete')
        final = (await self.overview())['jobs'][0]['progress']
        self.assertEqual(final['phase'], 'complete')
        self.assertIsNotNone(final['finished_at'])
        # A superseded worker cannot replace a new attempt's progress, including
        # its final cleanup flush after cancellation or delayed API completion.
        await self.store.pool.execute('UPDATE jobs SET worker_id=$2,progress=$3::jsonb WHERE id=$1',
                                      jobid, uuid4(), {})
        progress.revision += 1
        await progress.flush()
        self.assertEqual((await self.overview())['jobs'][0]['progress'], {})

    async def test_nested_progress_source_details_are_not_public(self):
        jobid = await self.document(1, 'processing')
        at = '2026-11-15T12:00:00+00:00'
        await self.store.pool.execute('UPDATE jobs SET progress=$2::jsonb WHERE id=$1', jobid,
            {'version': 1, 'phase': 'extracting', 'current': 1, 'total': 2,
             'started_at': at, 'last_activity_at': at, 'message': 'SECRET-UPSTREAM-TEXT',
             'events': [{'phase': 'extracting', 'at': at, 'raw': 'SECRET-UPSTREAM-TEXT'}]})
        state = await self.overview()
        self.assertNotIn('SECRET-UPSTREAM', str(state))
        self.assertEqual(state['jobs'][0]['progress']['current'], 1)

    async def test_truncation_keeps_exact_summary_and_prioritizes_active_jobs(self):
        for number in range(1, 503):
            await self.document(number, 'processed' if number < 502 else 'processing')
        state = await self.overview()
        self.assertTrue(state['truncated'])
        self.assertEqual(len(state['jobs']), 500)
        self.assertEqual(state['jobs'][0]['status'], 'processing')
        collection = next(c for c in state['collections'] if c['id'] == self.collection)
        self.assertEqual(collection['total_count'], 502)
        self.assertEqual(collection['document_count'], 501)
        self.assertEqual(collection['running_count'], 1)


if __name__ == '__main__':
    unittest.main()
