"""Real LightRAG ingestion regressions without database or network access."""
import asyncio
from contextlib import AbstractAsyncContextManager
import hashlib
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import numpy as np

with patch.object(sys, 'argv', ['ingestion-concurrency-test']):
    from backend.ingestion import Ingestion
    from lightrag.kg.shared_storage import initialize_share_data, initialize_pipeline_status


class _Context(AbstractAsyncContextManager):
    def __init__(self, value): self.value = value
    async def __aenter__(self): return self.value
    async def __aexit__(self, *args): pass


class _MemoryStore:
    def __init__(self, root):
        self.settings = SimpleNamespace(data_dir=root,ingestion_llm_concurrency=4,ingestion_embedding_concurrency=4)
        self.pool = self
        self.documents = {}
        self.results = {}
        self.updates = []
        self.checkpoints = {}

    async def collection(self, *args, **kwargs): pass
    async def provider_credentials(self, user): return {'key': 'offline', 'source': 'test'}
    def acquire(self): return _Context(self)
    def transaction(self, **kwargs): return _Context(self)

    async def fetchrow(self, sql, collection, number):
        assert sql.startswith('SELECT * FROM documents'), sql
        return self.documents[(collection, number)]

    async def execute(self, sql, *args):
        # Only local fake progress/error updates; commit is captured below.
        assert sql.startswith('UPDATE '), sql
        self.updates.append((sql, args))

    async def fetchval(self, sql, jobid, worker, message=None, *extra):
        if sql.startswith('SELECT EXISTS(SELECT 1 FROM jobs'):
            return True  # Ownership races are exercised against PostgreSQL.
        if sql.startswith('SELECT payload FROM ingestion_checkpoints'):
            return self.checkpoints.get((jobid, worker))
        if sql.startswith('INSERT INTO ingestion_checkpoints'):
            return self.checkpoints.setdefault((jobid, worker), message)
        assert "status='failed'" in sql, sql
        self.results[jobid] = ('failed', message)
        return jobid


class _MemoryCheckpoint:
    """Disk-free checkpoint boundary; the ingestion/LightRAG code stays real."""
    def __init__(self, store, job): self.store, self.job = store, job
    async def prepare(self, connection, document): self.fingerprint = document['sha256']
    async def extraction(self, path, title, extractor): return extractor(path, title)
    async def _owner(self, db): pass
    async def request(self, endpoint, body, send, record):
        response = await send()
        await record(response)
        return response


class IngestionConcurrencyTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = _MemoryStore(Path(self.temp.name))
        self.service = Ingestion(self.store, checkpoint_factory=_MemoryCheckpoint)
        self.jobs = []
        self.started = asyncio.Event()
        self.release = asyncio.Event()
        initialize_share_data()
        await initialize_pipeline_status()

        async def commit(job, chunks, graph, vectors, pages):
            self.assertTrue(chunks, 'A committed document must retain original chunks.')
            self.assertTrue(vectors['chunks'], 'A committed document must retain vectors.')
            self.store.results[job['id']] = ('complete', None)
        self.service.commit = commit

    async def asyncTearDown(self):
        self.release.set()
        self.temp.cleanup()

    def job(self, number):
        collection = self.jobs[0]['collection_id'] if self.jobs else uuid4()
        job = dict(id=uuid4(), collection_id=collection, document_id=number,
                   user_id='offline-user', worker_id=uuid4())
        root = self.store.settings.data_dir / 'collections' / str(collection)
        root.mkdir(parents=True, exist_ok=True)
        text = f'Linde onderzoekt de bibliotheek. Publicatie nummer {number}.'
        path = root / f'{number}.txt'
        path.write_text(text, encoding='utf-8')
        self.store.documents[(collection, number)] = dict(id=number,
            title=f'Rapport {number}', storage_path=path.name,
            sha256=hashlib.sha256(path.read_bytes()).hexdigest())
        self.jobs.append(job)
        return job

    def provider(self, blocked_job=None):
        started, release = self.started, self.release
        class OfflineProvider:
            llm_model_name = 'offline-test'
            def __init__(self, store, user, collection, key, source, operation, **kwargs):
                self.operation = operation
            async def close(self): pass
            async def embedding_func(self, texts):
                return np.ones((len(texts), 1536), dtype=np.float32)
            async def llm_model_func(self, *args, **kwargs):
                if self.operation == blocked_job:
                    started.set()
                    await release.wait()
                return '\n'.join([
                    'entity<|#|>Linde<|#|>organization<|#|>Linde onderzoekt de bibliotheek.',
                    'entity<|#|>Bibliotheek<|#|>location<|#|>Een bibliotheek in de buurt.',
                    'relation<|#|>Linde<|#|>Bibliotheek<|#|>onderzoek<|#|>Linde onderzoekt de bibliotheek.',
                    '<|COMPLETE|>'])
        return OfflineProvider

    async def test_two_live_jobs_both_produce_committable_indexes(self):
        first, second = self.job(1), self.job(2)
        with patch('backend.ingestion.Provider', self.provider(first['id'])):
            task = asyncio.create_task(self.service.process(first))
            await asyncio.wait_for(self.started.wait(), timeout=8)
            concurrent = asyncio.create_task(self.service.process(second))
            try:
                # An occupied upstream pipeline must wait, not return a false success.
                await asyncio.wait({concurrent}, timeout=.2)
            finally:
                self.release.set()
            await asyncio.wait_for(asyncio.gather(task, concurrent), timeout=12)
        for job in (first, second):
            self.assertEqual(self.store.results.get(job['id']), ('complete', None))

    async def test_retry_rebuilds_deleted_temporary_index_for_same_job(self):
        job = self.job(1)
        with patch('backend.ingestion.Provider', self.provider()):
            await asyncio.wait_for(self.service.process(job), timeout=12)
            self.assertEqual(self.store.results.get(job['id']), ('complete', None))
            # Reclaiming a job must not reuse the deleted temporary index namespace.
            self.store.results.pop(job['id'])
            job = {**job, 'worker_id': uuid4()}
            await asyncio.wait_for(self.service.process(job), timeout=12)
        self.assertEqual(self.store.results.get(job['id']), ('complete', None))

    async def test_waiting_worker_does_not_claim_job_or_strand_slot_on_cancellation(self):
        first = self.job(1)
        other_service = Ingestion(self.store, checkpoint_factory=_MemoryCheckpoint)
        other_service.commit = self.service.commit
        other_service.claim = AsyncMock(return_value=None)
        with patch('backend.ingestion.Provider', self.provider(first['id'])):
            active = asyncio.create_task(self.service.process(first))
            await asyncio.wait_for(self.started.wait(), timeout=8)
            waiting = asyncio.create_task(other_service.loop())
            try:
                await asyncio.wait({waiting}, timeout=.15)
                other_service.claim.assert_not_awaited()
                waiting.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await waiting
            finally:
                waiting.cancel()
                self.release.set()
                await asyncio.gather(waiting, return_exceptions=True)
            await asyncio.wait_for(active, timeout=12)
            # Cancellation of the waiting worker cannot steal/strand the slot.
            second = self.job(2)
            await asyncio.wait_for(other_service.process(second), timeout=12)
        self.assertEqual(self.store.results.get(second['id']), ('complete', None))

    async def test_running_cancellation_expires_lease_and_next_job_runs(self):
        first, second = self.job(1), self.job(2)
        with patch('backend.ingestion.Provider', self.provider(first['id'])):
            active = asyncio.create_task(self.service.process(first))
            await asyncio.wait_for(self.started.wait(), timeout=8)
            active.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await asyncio.wait_for(active, timeout=12)
            self.assertNotIn(first['id'], self.store.results)
            self.assertTrue(any('lease_until=now()' in sql and args[0] == first['id']
                                for sql, args in self.store.updates))
            await asyncio.wait_for(self.service.process(second), timeout=12)
        self.assertEqual(self.store.results.get(second['id']), ('complete', None))

    async def test_cleanup_removes_only_the_attempt_namespaces(self):
        from lightrag.kg import shared_storage
        sentinel_namespace = 'query-cache-' + uuid4().hex
        query_cache = await shared_storage.get_namespace_data(sentinel_namespace)
        query_cache['keep'] = 'unrelated query data'
        job = self.job(1)
        with patch('backend.ingestion.Provider', self.provider()):
            await asyncio.wait_for(self.service.process(job), timeout=12)
        self.assertEqual(self.store.results.get(job['id']), ('complete', None))
        self.assertEqual(query_cache['keep'], 'unrelated query data')
        self.assertIn(sentinel_namespace, shared_storage._shared_dicts)
        for registry in (shared_storage._shared_dicts, shared_storage._init_flags,
                         shared_storage._update_flags):
            self.assertFalse(any(key.startswith(str(job['id']) + '-') for key in registry))
        self.assertIn('pipeline_status', shared_storage._shared_dicts)

    async def test_actual_ingestion_reports_fragment_merge_and_commit_progress(self):
        job = self.job(1)
        with patch('backend.ingestion.Provider', self.provider()):
            await asyncio.wait_for(self.service.process(job), timeout=12)
        updates = [args[2] for sql, args in self.store.updates if 'SET progress=' in sql]
        self.assertTrue(updates)
        final = updates[-1]
        self.assertEqual(final['phase'], 'complete')
        self.assertIsNotNone(final['finished_at'])
        events = {event['phase']: event for event in final['events']}
        self.assertTrue({'reading','extracting','entities','relations','saving','complete'} <= set(events))
        self.assertEqual((events['extracting']['current'], events['extracting']['total']), (1, 1))
        self.assertEqual(events['entities']['total'], 2)
        self.assertEqual(events['relations']['total'], 1)
        self.assertNotIn('Linde', str(final))
        self.assertNotIn('Bibliotheek', str(final))


if __name__ == '__main__':
    unittest.main()
