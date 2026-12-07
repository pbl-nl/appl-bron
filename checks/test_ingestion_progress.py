"""Progress must be truthful, bounded, isolated and free of source/log contents."""
import asyncio
from contextvars import Context
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import logging
from types import SimpleNamespace
import unittest
from uuid import uuid4

from backend.ingestion_progress import IngestionProgress, note_activity, public_progress
from backend.ingestion_status import public_job


class Clock:
    def __init__(self):
        self.value = datetime(2026, 11, 15, 12, 0, tzinfo=timezone.utc)

    def __call__(self):
        return self.value

    def advance(self):
        self.value += timedelta(seconds=1)


class Pool:
    def __init__(self):
        self.writes = []
        self.fail = False

    async def execute(self, sql, *args):
        if self.fail:
            raise RuntimeError('PRIVATE-PROVIDER-KEY-and-SOURCE')
        self.writes.append((sql, deepcopy(args)))
        return 'UPDATE 1'


class ProgressTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.clock = Clock()
        self.pool = Pool()
        self.store = SimpleNamespace(pool=self.pool)
        self.job = {'id': uuid4(), 'worker_id': uuid4()}
        self.logger = logging.getLogger('lightrag')
        self.level = self.logger.level
        self.logger.setLevel(logging.INFO)

    async def asyncTearDown(self):
        self.logger.setLevel(self.level)

    def recorder(self, **kwargs):
        return IngestionProgress(self.store, self.job, clock=self.clock, **kwargs)

    async def test_actual_log_events_capture_only_numeric_progress_in_job_context(self):
        async with self.recorder() as progress:
            progress.set_phase('extracting')
            self.logger.info('Chunk 3 of 28 extracted 24 Ent + 17 Rel PRIVATE-DOCUMENT-TEXT')
            self.assertEqual((progress.data['phase'], progress.data['current'], progress.data['total']),
                             ('extracting', 3, 28))
            self.logger.info('Chunk 2 of 28 extracted 24 Ent + 17 Rel PRIVATE-DOCUMENT-TEXT')
            self.assertEqual(progress.data['current'], 3)
            self.logger.info('LLMmrg: `PRIVATE-AUTHOR` | 0+18')
            self.logger.info('Phase 1: Processing 603 entities from PRIVATE-DOCUMENT-ID (async: 4)')
            self.assertEqual(progress.data['phase'], 'entities')
            self.assertIsNone(progress.data['current'])
            self.assertEqual(progress.data['total'], 603)
            self.logger.info('Phase 2: Processing 658 relations from PRIVATE-DOCUMENT-ID (async: 4)')
            self.assertEqual(progress.data['phase'], 'relations')
            self.assertIsNone(progress.data['current'])
            self.logger.error('PRIVATE-PROVIDER-KEY-and-SOURCE')
            progress.set_phase('saving')
            progress.finish('complete')
        saved = self.pool.writes[-1][1][2]
        self.assertNotIn('PRIVATE', str(saved))
        self.assertEqual([e['phase'] for e in saved['events']],
                         ['reading', 'extracting', 'entities', 'relations', 'saving', 'complete'])
        self.assertEqual(saved['phase'], 'complete')
        self.assertIsNotNone(saved['finished_at'])

    async def test_foreign_tasks_cannot_supply_another_jobs_progress(self):
        async with self.recorder() as progress:
            async def foreign():
                self.logger.info('Chunk 99 of 100 extracted 1 Ent + 1 Rel FOREIGN-DOCUMENT')
                note_activity()
            self.clock.advance()
            await asyncio.create_task(foreign(), context=Context())
            self.assertEqual(progress.data['phase'], 'reading')
            self.assertEqual(progress.data['last_activity_at'], progress.data['started_at'])
            async def own_child():
                self.logger.info('Chunk 1 of 2 extracted 1 Ent + 1 Rel OWN-DOCUMENT')
            await asyncio.create_task(own_child())
            self.assertEqual(progress.data['current'], 1)
        sql, args = self.pool.writes[-1]
        self.assertIn('WHERE id=$1 AND worker_id=$2', sql)
        self.assertEqual(args[:2], (self.job['id'], self.job['worker_id']))

    async def test_vector_flush_counts_are_measured_and_do_not_go_backwards(self):
        async with self.recorder() as progress:
            progress.set_phase('embedding', current=0, total=191)
            progress.set_phase('embedding', current=64, total=191)
            progress.set_phase('embedding', current=32, total=191)
            self.assertEqual(progress.data['current'], 64)
            progress.set_phase('embedding', current=191, total=191)
        saved = self.pool.writes[-1][1][2]
        self.assertEqual((saved['phase'], saved['current'], saved['total'], saved['unit']),
                         ('embedding', 191, 191, 'vectors'))

    async def test_activity_is_real_work_and_writes_are_coalesced(self):
        async with self.recorder(interval=.01) as progress:
            start = progress.data['last_activity_at']
            self.clock.advance()
            await asyncio.sleep(.03)
            self.assertEqual(progress.data['last_activity_at'], start)
            self.assertEqual(len(self.pool.writes), 1)
            for _ in range(100):
                note_activity()
            self.assertNotEqual(progress.data['last_activity_at'], start)
            self.assertEqual(len(self.pool.writes), 1)
            await progress.flush()
            self.assertEqual(len(self.pool.writes), 2)
            progress.finish('complete')
            finished = progress.data['finished_at']
            self.clock.advance()
            note_activity()
            progress.finish('complete')
            self.assertEqual(progress.data['finished_at'], finished)
            self.assertEqual(progress.data['last_activity_at'], finished)

    async def test_pause_cleanup_does_not_claim_completion_and_late_logs_are_ignored(self):
        handlers = len(self.logger.handlers)
        async with self.recorder() as progress:
            progress.set_phase('extracting', current=2, total=10)
            progress.pause()
            self.clock.advance()
            note_activity()
            self.logger.info('Chunk 10 of 10 extracted 1 Ent + 1 Rel LATE')
        self.assertEqual(len(self.logger.handlers), handlers)
        saved = self.pool.writes[-1][1][2]
        self.assertEqual(saved['current'], 2)
        self.assertIsNone(saved['finished_at'])

    async def test_progress_database_failure_never_raises_or_logs_secret(self):
        self.pool.fail = True
        with self.assertLogs('backend.ingestion_progress', level='WARNING') as captured:
            async with self.recorder() as progress:
                progress.set_phase('extracting', current=1, total=2)
                await progress.flush()
                self.pool.fail = False
                progress.finish('failed')
        self.assertEqual(len(captured.output), 1)
        self.assertNotIn('PRIVATE', str(captured.output))
        self.assertEqual(self.pool.writes[-1][1][2]['phase'], 'failed')


class PublicProgressTest(unittest.TestCase):
    def test_nested_fields_and_counts_are_allowlisted(self):
        at = '2026-11-15T12:00:00+00:00'
        raw = {'version': 1, 'phase': 'entities', 'current': 300, 'total': 603,
               'unit': 'PRIVATE-ENTITY-NAME', 'started_at': at, 'last_activity_at': at,
               'finished_at': at, 'message': 'PRIVATE-PROVIDER-SECRET',
               'events': [{'phase': 'extracting', 'current': 1, 'total': 28, 'unit': 'PRIVATE',
                           'at': at, 'raw_message': 'PRIVATE'} for _ in range(30)]}
        safe = public_progress(raw)
        self.assertIsNone(safe['current'])
        self.assertIsNone(safe['finished_at'])
        self.assertEqual(safe['unit'], 'entities')
        self.assertEqual(len(safe['events']), 12)
        self.assertNotIn('PRIVATE', str(safe))
        raw.update(phase='extracting', current=50, total=28)
        self.assertIsNone(public_progress(raw)['current'])
        raw.update(current=True)
        self.assertIsNone(public_progress(raw)['current'])
        for value in [None, [], {'version': True}, {**raw, 'phase': []}, {**raw, 'started_at': 'PRIVATE'}]:
            self.assertEqual(public_progress(value), {})
        raw['events'] = [{'phase': []}, {'phase': 'reading', 'at': 'PRIVATE'}]
        self.assertEqual(public_progress(raw)['events'], [])

    def test_pending_and_legacy_jobs_do_not_show_stale_progress(self):
        at = '2026-11-15T12:00:00+00:00'
        raw = {'version': 1, 'phase': 'failed', 'started_at': at, 'finished_at': at}
        job = {'status': 'pending', 'stage': 'In wachtrij', 'error': None, 'progress': raw}
        self.assertEqual(public_job(job)['progress'], {})
        self.assertEqual(public_job({'status': 'processing', 'stage': 'Tekst lezen'})['progress'], {})


if __name__ == '__main__':
    unittest.main()
