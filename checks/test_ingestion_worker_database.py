"""Two real workers, disposable PostgreSQL and a loopback fake model provider."""
import asyncio
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from uuid import uuid4

import asyncpg
from cryptography.fernet import Fernet
from dotenv import dotenv_values

from backend.config import ROOT, Settings
from backend.identity import Principal
from backend.ingestion import enqueue
from backend.ingestion_worker import IngestionWorkers
from backend.store import Store, uid


class LocalProvider(ThreadingHTTPServer):
    def __init__(self, auto_release=True):
        self.active = self.maximum = 0
        self.requests = 0
        self.auto_release = auto_release
        self.lock = threading.Lock()
        self.release = threading.Event()
        super().__init__(('127.0.0.1', 0), ProviderHandler)


class ProviderHandler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_POST(self):
        with self.server.lock:
            self.server.requests += 1
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if self.path == '/v1/embeddings':
            result = {'object': 'list', 'model': body['model'],
                      'data': [{'object': 'embedding', 'index': index, 'embedding': [1.] + [0.] * 1535}
                               for index, _ in enumerate(body['input'])],
                      'usage': {'prompt_tokens': 10, 'total_tokens': 10}}
        elif self.path == '/v1/chat/completions':
            with self.server.lock:
                self.server.active += 1
                self.server.maximum = max(self.server.maximum, self.server.active)
                if self.server.active == 2 and self.server.auto_release:
                    self.server.release.set()
            # Each tiny report has one chunk; overlap requires two worker processes.
            # Only the test releases responses. A wall-clock timeout could let
            # a report finish while the test is trying to interrupt its request.
            self.server.release.wait()
            with self.server.lock:
                self.server.active -= 1
            answer = '\n'.join([
                'entity<|#|>Linde<|#|>organization<|#|>Linde onderzoekt de bibliotheek.',
                'entity<|#|>Bibliotheek<|#|>location<|#|>Een bibliotheek in de buurt.',
                'relation<|#|>Linde<|#|>Bibliotheek<|#|>onderzoek<|#|>Linde onderzoekt de bibliotheek.',
                '<|COMPLETE|>'])
            result = {'id': 'chatcmpl-' + uuid4().hex, 'object': 'chat.completion', 'created': int(time.time()),
                      'model': body['model'], 'choices': [{'index': 0, 'finish_reason': 'stop',
                      'message': {'role': 'assistant', 'content': answer}}],
                      'usage': {'prompt_tokens': 10, 'completion_tokens': 20, 'total_tokens': 30}}
        else:
            self.send_error(404)
            return
        output = json.dumps(result).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(output)))
        self.send_header('x-request-id', 'fixture-' + uuid4().hex)
        self.end_headers()
        try:
            self.wfile.write(output)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass  # Expected when a synthetic in-flight request is cancelled.


class WorkerDatabaseTest(unittest.IsolatedAsyncioTestCase):
    async def test_isolated_workers_publish_both_reports_and_release_connections(self):
        await self.run_workers()

    async def test_shutdown_during_provider_calls_preserves_uncertainty_and_no_partial_index(self):
        await self.run_workers(interrupt=True)

    async def run_workers(self, interrupt=False):
        dsn = os.getenv('BRON_DATABASE_URL') or dotenv_values(ROOT / '.env.local').get('BRON_DATABASE_URL')
        if not dsn:
            self.skipTest('Configure a local PostgreSQL test connection.')
        database = 'bron_workers_test_' + uuid4().hex[:12]
        admin_dsn = dsn.rsplit('/', 1)[0] + '/postgres'
        admin = await asyncpg.connect(admin_dsn)
        try:
            await admin.execute('CREATE DATABASE ' + database)
        finally:
            await admin.close()
        temporary = tempfile.TemporaryDirectory(dir=ROOT / 'var')
        provider = LocalProvider(auto_release=not interrupt)
        thread = threading.Thread(target=provider.serve_forever, daemon=True)
        thread.start()
        store = pool = blocker = transaction = None
        try:
            endpoint = f'http://127.0.0.1:{provider.server_port}/v1'
            settings = Settings(database_url=dsn.rsplit('/', 1)[0] + '/' + database,
                                encryption_key=Fernet.generate_key().decode(), data_dir=Path(temporary.name),
                                dev_user='worker@scp.nl', shared_api_key='synthetic-local-provider-key',
                                shared_embedding_api_key='synthetic-local-provider-key',
                                api_base=endpoint, embedding_api_base=endpoint, model='fixture-model',
                                ingestion_workers=2, provider_default_rpm=10000, provider_default_tpm=10000000)
            store = await Store(settings).open(pool_size=4)
            await store.register(Principal('worker-fixture', 'worker@scp.nl'))
            collection = await store.create_collection('worker-fixture', 'Worker fixture', 'personal')
            files = []
            for index in range(2):
                path = Path(temporary.name) / f'synthetic-{index}.txt'
                content = f'Linde onderzoekt de bibliotheek. Dit is synthetisch rapport {index}.'.encode()
                path.write_bytes(content)
                files.append((path.name, path, hashlib.sha256(content).hexdigest()))
            await enqueue(store, 'worker-fixture', collection['id'], files)
            # Ordinary job writes can remain open while a child starts/restarts.
            # This permits worker DML but exposes unnecessary schema migrations.
            blocker = await store.pool.acquire()
            transaction = blocker.transaction()
            await transaction.start()
            await blocker.execute('LOCK TABLE jobs IN ROW EXCLUSIVE MODE')
            pool = IngestionWorkers(settings, poll_interval=.1)
            pool.start()

            async def assert_no_worker_schema_lock():
                waiting = await store.pool.fetchval("""SELECT EXISTS(
                    SELECT 1 FROM pg_locks WHERE relation='jobs'::regclass
                    AND database=(SELECT oid FROM pg_database WHERE datname=current_database())
                    AND mode IN ('ShareLock','ShareRowExclusiveLock','AccessExclusiveLock')
                    AND NOT granted)""")
                self.assertFalse(waiting, 'Worker startup must not migrate tables used by active jobs.')

            if interrupt:
                async def wait_for_dispatch():
                    while provider.active < 2:
                        await assert_no_worker_schema_lock()
                        await asyncio.sleep(.025)
                await asyncio.wait_for(wait_for_dispatch(), timeout=30)
                children = list(pool.processes.values())
                await pool.close()
                self.assertTrue(all(child.returncode == 0 for child in children))
                self.assertEqual(await store.pool.fetchval('SELECT count(*) FROM chunks'), 0)
                self.assertEqual(await store.pool.fetchval("SELECT count(*) FROM jobs WHERE lease_until>now()"), 0)
                self.assertGreater(await store.pool.fetchval("SELECT count(*) FROM ingestion_requests WHERE status='uncertain'"), 0)
                requests_before_restart = provider.requests
                provider.release.set()
                pool = IngestionWorkers(settings, poll_interval=.1)
                pool.start()

            async def wait_for_jobs():
                while True:
                    await assert_no_worker_schema_lock()
                    rows = await store.pool.fetch('SELECT status,error FROM jobs ORDER BY created_at')
                    if all(row['status'] in {'complete', 'failed'} for row in rows):
                        return rows
                    await asyncio.sleep(.1)
            jobs = await asyncio.wait_for(wait_for_jobs(), timeout=45)
            expected = ['failed', 'failed'] if interrupt else ['complete', 'complete']
            self.assertEqual([row['status'] for row in jobs], expected, [row['error'] for row in jobs])
            self.assertGreaterEqual(provider.maximum, 2, 'The two independent report extractions never overlapped.')
            if interrupt:
                self.assertEqual(provider.requests, requests_before_restart,
                                 'Restart must not silently resend an uncertain paid request.')
            for table, column in [('chunks', 'document_id'), ('vectors', 'source_document'), ('graph_records', 'source_document')]:
                count = await store.pool.fetchval(f'SELECT count(DISTINCT {column}) FROM {table} WHERE collection_id=$1', uid(collection['id']))
                self.assertEqual(count, 0 if interrupt else 2, table)
            children = list(pool.processes.values())
            self.assertEqual(len(children), 2)
            await pool.close()
            self.assertTrue(all(child.returncode == 0 for child in children))
            # A closed pool must leave only this test's own PostgreSQL connections.
            connections = await store.pool.fetchval('SELECT count(*) FROM pg_stat_activity WHERE datname=$1', database)
            self.assertLessEqual(connections, 4)
        finally:
            provider.release.set()
            if transaction:
                await transaction.rollback()
                await store.pool.release(blocker)
            if pool:
                await pool.close()
            if store:
                await store.close()
            await asyncio.to_thread(provider.shutdown)
            provider.server_close()
            thread.join()
            temporary.cleanup()
            admin = await asyncpg.connect(admin_dsn)
            try:
                await admin.execute('DROP DATABASE ' + database)
            finally:
                await admin.close()


if __name__ == '__main__':
    unittest.main()
