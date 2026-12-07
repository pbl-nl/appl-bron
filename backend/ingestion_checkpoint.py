"""Private, job-scoped replay of verified extraction and provider responses.

Only a completed response is reusable. A process lost after dispatch leaves an
uncertain request, rather than quietly sending and charging for it again.
"""
import asyncio
from copy import deepcopy
import hashlib
import hmac
import json

from lightrag import __version__ as lightrag_version
from lightrag.prompt import PROMPTS
from .provider_settings import generation_options


class RecoveryRequired(ValueError):
    def __init__(self, reason):
        messages = {
            'credentials_changed': 'De API-instellingen of sleutel zijn gewijzigd. Controleer deze en probeer opnieuw.',
            'inputs_changed': 'De verwerkingsinstellingen zijn gewijzigd. Probeer opnieuw om een nieuwe verwerking te starten.',
            'uncertain': 'Een eerdere API-aanvraag is mogelijk uitgevoerd. Opnieuw proberen kan extra API-kosten geven.',
            'ownership': 'Deze verwerking is overgenomen door een andere worker.',
            'retry_exhausted': 'De provider blijft aanvragen weigeren. Controleer de capaciteit en probeer later opnieuw.',
        }
        # Upstream sometimes reconstructs an exception with a prefixed message.
        # The ingestion callback retains the original typed cause separately.
        self.reason = reason if reason in messages else 'recovery_required'
        super().__init__(messages.get(reason, 'Verwerking onderbroken. Probeer opnieuw.'))


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     separators=(',', ':')).encode()).hexdigest()


async def finish_write(awaitable):
    """A completed provider result must reach disk before shutdown closes PG."""
    task = asyncio.create_task(awaitable)
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        await task
        raise


class IngestionCheckpoint:
    def __init__(self, store, job):
        self.store, self.job = store, job
        self.records = {}
        self.fingerprint = None
        self.locks = {}

    async def _owner(self, db):
        row = await db.fetchrow(
            "SELECT * FROM jobs WHERE id=$1 AND worker_id=$2 AND status='processing' AND lease_until>now() FOR UPDATE",
            self.job['id'], self.job['worker_id'])
        if row is None:
            raise RecoveryRequired('ownership')
        return row

    async def prepare(self, connection, document):
        # Prompt and parser changes invalidate replay even if the model name did
        # not change. Credentials are compared privately, never stored in clear.
        self.fingerprint = digest({
            'contract': 1, 'document': document['sha256'], 'title': document['title'],
            'provider': connection['config'], 'lightrag': lightrag_version,
            'generation': generation_options(connection['config'], {}),
            'chunk_tokens': 1200, 'chunk_overlap': 150, 'language': 'Dutch',
            'prompts': {key: value for key, value in PROMPTS.items()
                        if key.startswith(('entity_', 'DEFAULT_')) or key == 'summarize_entity_descriptions'},
        })
        credential = hmac.new(self.store.settings.encryption_key.encode(),
            json.dumps([connection.get('key'), connection.get('embedding_key'),
                        connection.get('source')]).encode(), hashlib.sha256).hexdigest()
        async with self.store.pool.acquire() as db, db.transaction():
            row = await self._owner(db)
            if row['input_fingerprint'] and row['input_fingerprint'] != self.fingerprint:
                raise RecoveryRequired('inputs_changed')
            if row['credential_fingerprint'] and row['credential_fingerprint'] != credential:
                raise RecoveryRequired('credentials_changed')
            await db.execute(
                'UPDATE jobs SET input_fingerprint=$3,credential_fingerprint=$4 WHERE id=$1 AND worker_id=$2',
                self.job['id'], self.job['worker_id'], self.fingerprint, credential)
        await self.load()

    async def load(self):
        rows = await self.store.pool.fetch('SELECT * FROM ingestion_requests WHERE job_id=$1', self.job['id'])
        self.records = {row['request_key']: dict(row) for row in rows}

    async def extraction(self, path, title, extractor):
        key = 'extracted:' + self.fingerprint
        result = await self.store.pool.fetchval(
            'SELECT payload FROM ingestion_checkpoints WHERE job_id=$1 AND key=$2', self.job['id'], key)
        if result is None:
            text, pages = await asyncio.to_thread(extractor, path, title)
            result = {'text': text, 'pages': pages}
            async with self.store.pool.acquire() as db, db.transaction():
                await self._owner(db)
                await db.execute(
                    "INSERT INTO ingestion_checkpoints(job_id,key,kind,payload) VALUES($1,$2,'extraction',$3) "
                    'ON CONFLICT(job_id,key) DO NOTHING', self.job['id'], key, result)
        return result['text'], result['pages']

    def key(self, endpoint, body):
        return digest([self.fingerprint, endpoint, body])

    async def put_pending(self, endpoint, body):
        key = self.key(endpoint, body)
        if key in self.records:
            return key
        async with self.store.pool.acquire() as db, db.transaction():
            await self._owner(db)
            row = await db.fetchrow(
                "INSERT INTO ingestion_requests(job_id,request_key,endpoint,body,status,worker_id) "
                "VALUES($1,$2,$3,$4,'pending',$5) ON CONFLICT(job_id,request_key) DO UPDATE "
                'SET request_key=excluded.request_key RETURNING *',
                self.job['id'], key, endpoint, body, self.job['worker_id'])
        self.records[key] = dict(row)
        return key

    async def complete(self, key, response, record):
        from .provider_gateway import validate_response, InvalidProviderResult
        invalid = None
        async with self.store.pool.acquire() as db, db.transaction():
            # Accept a late known result for this exact request even after its
            # lease expires. A deleted job cascades away the row and wins here.
            row = await db.fetchrow(
                'SELECT status FROM ingestion_requests WHERE job_id=$1 AND request_key=$2 FOR UPDATE',
                self.job['id'], key)
            if row is None:
                raise RecoveryRequired('ownership')
            try:
                request = self.records[key]
                validate_response(request['endpoint'], request['body'], response)
            except InvalidProviderResult as exc:
                invalid = exc
            if row['status'] != 'complete':
                await db.execute(
                    "UPDATE ingestion_requests SET status=$5,response=$3,provider_request_id=$4,updated_at=now() "
                    'WHERE job_id=$1 AND request_key=$2', self.job['id'], key,
                    None if invalid else response, response.get('_request_id'), 'pending' if invalid else 'complete')
            outcome = response.get('_request_id') or response.get('id') or str(self.records[key]['worker_id'])
            await record(response, connection=db, request_id=key + ':' + str(outcome))
        if row['status'] != 'complete':
            self.records[key].update(status='pending' if invalid else 'complete',
                                     response=None if invalid else deepcopy(response))
        # Known billed usage survives validation failure; malformed results do
        # not become permanent cache hits, and only explicit retry resends them.
        if invalid: raise invalid

    async def request(self, endpoint, body, send, record):
        key = self.key(endpoint, body)
        # Identical concurrent calls share one dispatch and one usage event.
        async with self.locks.setdefault(key, asyncio.Lock()):
            await self.put_pending(endpoint, body)
            row = self.records[key]
            if row['status'] == 'complete':
                return deepcopy(row['response'])
            async with self.store.pool.acquire() as db, db.transaction():
                await self._owner(db)
                # A previous worker may have saved a late known response since
                # this attempt loaded its journal. Never overwrite that result.
                current = await db.fetchrow(
                    'SELECT * FROM ingestion_requests WHERE job_id=$1 AND request_key=$2 FOR UPDATE',
                    self.job['id'], key)
                if current is None:
                    raise RecoveryRequired('ownership')
                row = self.records[key] = dict(current)
                if row['status'] == 'complete':
                    return deepcopy(row['response'])
                if row['status'] in {'sending', 'uncertain'}:
                    raise RecoveryRequired('uncertain')
                if row.get('retry_count', 0) >= 8:
                    raise RecoveryRequired('retry_exhausted')
                await db.execute(
                    "UPDATE ingestion_requests SET status='sending',worker_id=$3,updated_at=now() "
                    'WHERE job_id=$1 AND request_key=$2', self.job['id'], key, self.job['worker_id'])
            row['status'] = 'sending'
            row['worker_id'] = self.job['worker_id']
            try:
                response = await send()
            except BaseException as exc:
                from .provider_gateway import ProviderDeferred, failure_kind
                # An explicit provider rejection/capacity deferral can be safely
                # retried. A cancelled or disconnected send is ambiguous.
                safe = getattr(exc, 'provider_dispatched', None) is False or isinstance(exc, ProviderDeferred) or failure_kind(exc) in {
                    'rate_limit', 'quota', 'authentication', 'invalid_request'}
                state = 'pending' if safe else 'uncertain'
                row['status'] = state
                increment = int(isinstance(exc, ProviderDeferred) and exc.reason == 'provider_retry')
                row['retry_count'] = row.get('retry_count', 0) + increment
                await finish_write(self.store.pool.execute(
                    'UPDATE ingestion_requests SET status=$3,retry_count=retry_count+$5,updated_at=now() '
                    "WHERE job_id=$1 AND request_key=$2 AND status='sending' AND worker_id=$4",
                    self.job['id'], key, state, self.job['worker_id'], increment))
                if row['retry_count'] >= 8:
                    raise RecoveryRequired('retry_exhausted') from exc
                raise
            await finish_write(self.complete(key, response, record))
            return response
