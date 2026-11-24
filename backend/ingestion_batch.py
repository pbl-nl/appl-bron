"""Durable OpenAI Batch frontiers over the unchanged LightRAG pipeline.

Batch discovery replays known responses or records exact missing requests.
Hybrid uses regular capacity for dependent work and embeddings. An external
batch owns no worker or transaction.
"""
import asyncio
from collections import defaultdict
from copy import deepcopy
from datetime import datetime, timezone
from functools import partial
import hashlib
import json
from uuid import uuid4

from lightrag.utils import EmbeddingFunc
from openai import AsyncOpenAI

from .ingestion_contract import supports_batch
from .provider_gateway import ProviderDeferred, failure_kind, retry_seconds, InvalidProviderResult


ACTIVE = ('prepared', 'uploading', 'submitting', 'submitted', 'uncertain')
TERMINAL = ('completed', 'expired', 'cancelled', 'failed')


class BatchPending(Exception):
    """Local discovery boundary, deliberately safe for upstream wrapping."""


class BatchRecoveryRequired(ValueError):
    def __init__(self, reason='batch_failed'):
        self.reason = reason
        super().__init__({
            'batch_unsupported': 'Batchverwerking is niet beschikbaar voor deze API-instellingen.',
            'batch_credentials': 'De API-sleutel heeft geen toegang tot Batch. Controleer de rechten en probeer opnieuw.',
            'batch_quota': 'Het API-tegoed of een bestedingslimiet blokkeert de batch. Controleer je API-project.',
            'batch_uncertain': 'De batch is mogelijk ingediend. Controleer het API-project voordat je opnieuw probeert.',
            'batch_incomplete': 'De batch bevat geen volledig herleidbaar resultaat. Controleer de batch in je API-project.',
            'batch_too_large': 'Een aanvraag is groter dan de ingestelde Batch-capaciteit. Vraag de beheerder de limiet te verhogen.',
            'batch_failed': 'De provider kon een batchaanvraag niet verwerken. Controleer je API-instellingen en probeer opnieuw.',
        }.get(reason, 'De batch kan niet worden hervat. Controleer je API-project.'))


def _json(value):
    return value if isinstance(value, dict) else value.model_dump(mode='json')


def _now():
    return datetime.now(timezone.utc)


def _headers(error):
    return getattr(getattr(error, 'response', None), 'headers', None) or getattr(error, 'headers', None)


class BatchExecution:
    def __init__(self, store, job, provider, checkpoint, *, control=False):
        self.store, self.job, self.provider, self.checkpoint = store, job, provider, checkpoint
        self.control = control
        self.regular_gate = asyncio.Semaphore(getattr(getattr(store, "settings", None), "ingestion_llm_concurrency", 4))
        self.pending = {}
        self.clients = {}

    async def request(self, endpoint, body, send, record):
        # No await before the miss boundary: all independent upstream tasks can
        # expose their ready requests before FIRST_EXCEPTION cancels siblings.
        key = self.checkpoint.key(endpoint, body)
        existing = self.checkpoint.records.get(key)
        if existing and existing['status'] == 'complete':
            return deepcopy(existing['response'])
        initial_extraction = endpoint == '/chat/completions' and len(body.get('messages', [])) > 1 and not any(m.get('role') == 'assistant' for m in body.get('messages', []))
        if self.job.get('mode') == 'hybrid' and not initial_extraction:
            async with self.regular_gate:
                return await self.checkpoint.request(endpoint, body, send, record)
        self.pending[key] = (endpoint, deepcopy(body))
        raise BatchPending('Waiting for an asynchronous provider result.')

    async def configure_discovery(self, rag, llm, embed):
        # Expose all independent extraction requests. Hybrid regular calls use
        # regular_gate and the shared admission controller instead of these queues.
        rag.llm_model_func = llm
        rag.llm_model_max_async = 50000
        async def collect_all(operations):
            results = await asyncio.gather(*(operation() for operation in operations), return_exceptions=True)
            for result in results:
                if isinstance(result, BaseException):
                    raise result
            return results
        self.provider.embedding_dispatch = collect_all
        local_embedding = EmbeddingFunc(embedding_dim=1536, max_token_size=8192, func=embed)
        rag.embedding_func = local_embedding
        for name in ('chunks_vdb', 'entities_vdb', 'relationships_vdb'):
            getattr(rag, name).embedding_func = local_embedding

    def _client(self, endpoint):
        if endpoint != '/embeddings' or self.provider.embedding_key == self.provider.key:
            return self.provider.client
        if self.provider.embedding_client is None:
            self.provider.embedding_client = AsyncOpenAI(api_key=self.provider.embedding_key,
                base_url=self.provider.config['embedding_api_base'], max_retries=0, timeout=60)
        return self.provider.embedding_client

    def _credential(self, endpoint):
        key = self.provider.embedding_key if endpoint == '/embeddings' else self.provider.key
        base = self.provider.config['embedding_api_base' if endpoint == '/embeddings' else 'api_base']
        digest = hashlib.sha256((base + '\n' + key).encode()).hexdigest()
        encrypted = self.store.cipher.encrypt(json.dumps({'key': key, 'base': base}).encode()).decode()
        return digest, encrypted

    def _tokens(self, endpoint, body):
        values = body['input'] if endpoint == '/embeddings' else [json.dumps(body['messages'], ensure_ascii=False)]
        return sum(len(self.provider.embedding_tokenizer.encode(value, disallowed_special=())) for value in values)

    async def _update(self, row, **values):
        # Column names are internal constants; values remain bound parameters.
        columns = list(values)
        await self.store.pool.execute('UPDATE ingestion_batches SET ' +
            ','.join(f'{name}=${i+2}' for i, name in enumerate(columns)) + ',updated_at=now() WHERE id=$1',
            row['id'], *(values[name] for name in columns))
        row.update(values)

    async def _delay(self, row, seconds=60, **values):
        from datetime import timedelta
        await self._update(row, next_poll_at=_now() + timedelta(seconds=seconds), **values)

    async def _owned_update(self, row, allowed, **values):
        """Fence each new remote side effect, without holding a lock over it."""
        async with self.store.pool.acquire() as db, db.transaction():
            if self.control:
                if not await db.fetchval("SELECT id FROM jobs WHERE id=$1 AND status='cancelling' AND generation=$2 FOR UPDATE", self.job['id'], self.job['generation']):
                    from .ingestion_checkpoint import RecoveryRequired
                    raise RecoveryRequired('ownership')
            else:
                await self.checkpoint._owner(db)
            current = await db.fetchrow('SELECT * FROM ingestion_batches WHERE id=$1 FOR UPDATE', row['id'])
            if current is None or current['job_id'] != self.job['id']:
                raise BatchRecoveryRequired('batch_incomplete')
            if current['state'] not in allowed:
                row.update(dict(current))
                return False
            columns = list(values)
            await db.execute('UPDATE ingestion_batches SET ' +
                ','.join(f'{name}=${i+2}' for i, name in enumerate(columns)) + ',updated_at=now() WHERE id=$1',
                row['id'], *(values[name] for name in columns))
        row.update(values)
        return True

    async def _remember(self, row, name, value):
        # A successful POST response must remain recoverable even after takeover
        # or deletion. It may add an ID, but never regress another worker's state.
        await self.store.pool.execute(f'UPDATE ingestion_batches SET {name}=coalesce({name},$2),updated_at=now() WHERE id=$1',
                                      row['id'], value)
        row[name] = value

    async def prepare(self):
        rows = await self.store.pool.fetch('SELECT * FROM ingestion_batches WHERE job_id=$1 ORDER BY created_at,id', self.job['id'])
        waiting = []
        for record in rows:
            row = dict(record)
            if row['state'] == 'failed':
                raise BatchRecoveryRequired(row['error_code'] or 'batch_failed')
            if row['state'] not in ACTIVE:
                continue
            group, _ = self._credential(row['endpoint'])
            if group != row['credential_group']:
                raise BatchRecoveryRequired('batch_credentials')
            delay = (row['next_poll_at'] - _now()).total_seconds()
            if delay > 0:
                waiting.append(delay)
                continue
            if row['state'] in {'uploading', 'submitting', 'uncertain'}:
                await self._reconcile(row)
            if row['state'] == 'prepared':
                if not getattr(self.store.settings, 'batch_enabled', True):
                    waiting.append(60)
                    continue
                await self._submit(row)
            if row['state'] == 'submitted':
                await self._poll(row)
            if row['state'] in ACTIVE:
                waiting.append(max(1, (row['next_poll_at'] - _now()).total_seconds()))
        await self.checkpoint.load()
        if waiting:
            raise ProviderDeferred(min(waiting), reason='batch')

    async def finish_discovery(self):
        if not self.pending:
            return
        if not supports_batch(self.provider.config):
            raise BatchRecoveryRequired('batch_unsupported')
        if not getattr(self.store.settings, 'batch_enabled', True):
            raise ProviderDeferred(60, reason='batch')
        groups = defaultdict(list)
        for key, (endpoint, body) in self.pending.items():
            await self.checkpoint.put_pending(endpoint, body)
            groups[(endpoint, body['model'])].append((key, self._tokens(endpoint, body)))
        limit = getattr(self.store.settings, 'batch_queue_tokens', 100000)
        quota = getattr(self.store.settings, 'batch_quota_group', 'default')
        submitted = False
        for (endpoint, model), requests in groups.items():
            group, encrypted = self._credential(endpoint)
            async with self.store.pool.acquire() as db, db.transaction():
                await self.checkpoint._owner(db)
                await db.execute('SELECT pg_advisory_xact_lock(hashtextextended($1,71280338))', quota + ':' + model)
                used = await db.fetchval('SELECT coalesce(sum(input_tokens),0) FROM ingestion_batches '
                    'WHERE model=$1 AND quota_group=$2 AND state=ANY($3::text[])', model, quota, list(ACTIVE))
                available = max(0, limit - used)
                selected, tokens, embedding_inputs, size = [], 0, 0, 0
                for key, count in sorted(requests):
                    if count > limit:
                        raise BatchRecoveryRequired('batch_too_large')
                    body = self.checkpoint.records[key]['body']
                    inputs = len(body['input']) if endpoint == '/embeddings' else 0
                    encoded = len(json.dumps({'custom_id': key, 'method': 'POST', 'url': '/v1' + endpoint,
                        'body': body}, ensure_ascii=False, separators=(',', ':')).encode()) + 1
                    if encoded > 200 * 1024 * 1024 or inputs > 50000:
                        raise BatchRecoveryRequired('batch_too_large')
                    if tokens + count > available or size + encoded > 200 * 1024 * 1024 or embedding_inputs + inputs > 50000:
                        continue
                    selected.append(key)
                    tokens += count
                    size += encoded
                    embedding_inputs += inputs
                    if len(selected) == 50000: break
                if not selected: continue
                row = dict(await db.fetchrow("""INSERT INTO ingestion_batches
                    (id,job_id,user_id,credential_group,credential_ciphertext,endpoint,model,request_ids,input_tokens,quota_group,credential_source)
                    VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11) RETURNING *""", uuid4(), self.job['id'],
                    self.job['user_id'], group, encrypted, endpoint, model, selected, tokens, quota, self.provider.source))
            await self._submit(row)
            submitted = True
        raise ProviderDeferred(60 if submitted else 30, reason='batch')

    async def _submit(self, row):
        client = self._client(row['endpoint'])
        try:
            if row['input_file_id'] is None:
                data = '\n'.join(json.dumps({'custom_id': key, 'method': 'POST',
                    'url': '/v1' + row['endpoint'], 'body': self.checkpoint.records[key]['body']},
                    ensure_ascii=False, separators=(',', ':')) for key in row['request_ids']).encode()
                if len(data) > 200 * 1024 * 1024:
                    raise BatchRecoveryRequired('batch_too_large')
                if not await self._owned_update(row, {'prepared'}, state='uploading'):
                    return
                uploaded = _json(await client.files.create(file=(f"bron-{row['id']}.jsonl", data, 'application/jsonl'),
                    purpose='batch', expires_after={'anchor': 'created_at', 'seconds': 7 * 86400}))
                await self._remember(row, 'input_file_id', uploaded['id'])
                if not await self._owned_update(row, {'uploading', 'uncertain'}, state='prepared'):
                    return
            if not await self._owned_update(row, {'prepared'}, state='submitting'):
                return
            batch = _json(await client.batches.create(input_file_id=row['input_file_id'],
                endpoint='/v1' + row['endpoint'], completion_window='24h',
                metadata={'bron_intent': str(row['id'])}))
            await self._remember(row, 'provider_batch_id', batch['id'])
            await self._owned_update(row, {'submitting', 'uncertain'}, state='submitted', error_code=None)
            await self._delay(row, 60)
        except (asyncio.CancelledError, BatchRecoveryRequired):
            raise
        except Exception as error:
            from .ingestion_checkpoint import RecoveryRequired
            if isinstance(error, RecoveryRequired):
                raise
            kind = failure_kind(error)
            if kind == 'rate_limit' or getattr(error, 'code', None) in {'batch_limit_exceeded', 'token_limit_exceeded'}:
                await self._owned_update(row, {'uploading', 'submitting', 'uncertain'}, state='prepared')
                await self._delay(row, retry_seconds(_headers(error), 60))
                return
            if kind in {'uncertain', 'transient', 'unknown'}:
                await self._owned_update(row, {'uploading', 'submitting'}, state='uncertain', error_code='batch_uncertain')
                await self._delay(row, 60)
                return
            reason = {'authentication': 'batch_credentials', 'quota': 'batch_quota'}.get(kind, 'batch_failed')
            await self._owned_update(row, {'uploading', 'submitting'}, state='failed', error_code=reason)
            raise BatchRecoveryRequired(reason) from None

    async def _reconcile(self, row):
        """Find the exact durable intent, never resubmit an ambiguous POST."""
        try:
            return await self._reconcile_result(row)
        except BatchRecoveryRequired:
            raise
        except Exception as error:
            if failure_kind(error) in {'rate_limit', 'transient', 'uncertain'}:
                await self._delay(row, retry_seconds(_headers(error), 60))
                return
            raise BatchRecoveryRequired('batch_credentials' if failure_kind(error) == 'authentication' else 'batch_failed') from None

    async def _reconcile_result(self, row):
        client = self._client(row['endpoint'])
        if row['input_file_id'] is None:
            async for item in client.files.list(purpose='batch', limit=100):
                value = _json(item)
                if value.get('filename') == f"bron-{row['id']}.jsonl":
                    await self._remember(row, 'input_file_id', value['id'])
                    await self._owned_update(row, {'uploading', 'uncertain'}, state='prepared', error_code=None)
                    return
                if value.get('created_at', 0) < row['created_at'].timestamp() - 600:
                    break
        else:
            async for item in client.batches.list(limit=100):
                value = _json(item)
                if (value.get('metadata') or {}).get('bron_intent') == str(row['id']):
                    if value.get('input_file_id') != row['input_file_id'] or value.get('endpoint') != '/v1' + row['endpoint']:
                        raise BatchRecoveryRequired('batch_incomplete')
                    await self._remember(row, 'provider_batch_id', value['id'])
                    await self._owned_update(row, {'submitting', 'uncertain'}, state='submitted', error_code=None)
                    return
                if value.get('created_at', 0) < row['created_at'].timestamp() - 600:
                    break
        count = row['poll_count'] + 1
        await self._delay(row, min(900, 60 * 2 ** min(count, 4)), state='uncertain',
            poll_count=count, error_code='batch_uncertain')
        if count >= 3:
            raise BatchRecoveryRequired('batch_uncertain')

    async def _poll(self, row):
        try:
            return await self._poll_result(row)
        except InvalidProviderResult:
            await self._update(row, state='failed', error_code='batch_failed')
            raise BatchRecoveryRequired('batch_failed') from None
        except BatchRecoveryRequired:
            raise
        except Exception as error:
            from .ingestion_checkpoint import RecoveryRequired
            if isinstance(error, RecoveryRequired):
                raise
            kind = failure_kind(error)
            if kind in {'rate_limit', 'transient', 'uncertain'}:
                await self._delay(row, retry_seconds(_headers(error), 60))
                return
            raise BatchRecoveryRequired('batch_credentials' if kind == 'authentication' else 'batch_failed') from None

    async def _poll_result(self, row):
        client = self._client(row['endpoint'])
        batch = _json(await client.batches.retrieve(row['provider_batch_id']))
        status = batch['status']
        if status not in TERMINAL:
            count = row['poll_count'] + 1
            await self._delay(row, min(900, 60 * 2 ** min(count, 4)), poll_count=count)
            return
        await self._update(row, output_file_id=batch.get('output_file_id'), error_file_id=batch.get('error_file_id'))
        seen, permanent, incomplete = set(), False, False
        for name in ('output_file_id', 'error_file_id'):
            if not row[name]:
                continue
            response = await client.files.content(row[name])
            for line in response.text.splitlines():
                if not line.strip():
                    continue
                try:
                    item = json.loads(line)
                except (TypeError, ValueError):
                    incomplete = True
                    continue
                if not isinstance(item, dict):
                    incomplete = True
                    continue
                key = item.get('custom_id')
                if key not in row['request_ids'] or key in seen:
                    incomplete = True
                    continue
                seen.add(key)
                result = item.get('response') or {}
                if not isinstance(result, dict):
                    incomplete = True
                    continue
                status_code = result.get('status_code', 0)
                status_code = status_code if type(status_code) is int else 0
                if status_code == 200:
                    body = result.get('body')
                    if not isinstance(body, dict):
                        incomplete = True
                        continue
                    body = {**body, '_request_id': result.get('request_id'), '_bron': {'execution_mode': 'batch'}}
                    request = self.checkpoint.records.get(key)
                    if request is None:
                        # A document deleted while polling cannot be restored.
                        raise BatchRecoveryRequired('batch_incomplete')
                    record = partial(self.provider.record_response, row['endpoint'], request['body'])
                    try:
                        await self.checkpoint.complete(key, body, record)
                    except InvalidProviderResult:
                        # A malformed paid item must not discard other valid
                        # paid results appearing later in the same output file.
                        permanent = True
                elif ((item.get('error') or {}).get('code') not in {'batch_expired', 'batch_cancelled'}
                      and status_code != 429 and not 500 <= status_code < 600):
                    permanent = True
        if incomplete or (status == 'completed' and seen != set(row['request_ids'])):
            raise BatchRecoveryRequired('batch_incomplete')
        if status == 'failed' or permanent:
            await self._update(row, state='failed', error_code='batch_failed')
            raise BatchRecoveryRequired('batch_failed')
        await self._update(row, state='complete', error_code=None)
        if await _delete_files(client, row):
            await self._update(row, credential_ciphertext='')


async def _delete_files(client, row):
    """Return whether every retained remote file is deleted or already absent."""
    complete = True
    for name in ('input_file_id', 'output_file_id', 'error_file_id'):
        if row.get(name):
            try:
                await client.files.delete(row[name])
            except Exception as error:
                if getattr(error, 'status_code', None) != 404:
                    complete = False
    return complete


async def cleanup_deleted_batches(store):
    """Keep deletion cleanup recoverable after the job/request rows are removed."""
    rows = await store.pool.fetch("SELECT * FROM ingestion_batches WHERE (job_id IS NULL OR state='complete') "
        "AND state<>'cleaned' AND credential_ciphertext<>'' "
        'AND next_poll_at<=now() ORDER BY created_at LIMIT 4')
    for record in rows:
        row = dict(record)
        try:
            saved = json.loads(store.cipher.decrypt(row['credential_ciphertext'].encode()))
            async with AsyncOpenAI(api_key=saved['key'], base_url=saved['base'], max_retries=0, timeout=20) as client:
                if row['provider_batch_id']:
                    try:
                        batch = _json(await client.batches.retrieve(row['provider_batch_id']))
                    except Exception as error:
                        if getattr(error, 'status_code', None) != 404:
                            raise
                        batch = {'status': 'cancelled'}
                    if batch['status'] not in TERMINAL:
                        if batch['status'] != 'cancelling':
                            await client.batches.cancel(row['provider_batch_id'])
                        await store.pool.execute("UPDATE ingestion_batches SET next_poll_at=now()+interval '60 seconds' WHERE id=$1", row['id'])
                        continue
                    for field in ('output_file_id', 'error_file_id'):
                        if batch.get(field):
                            row[field] = batch[field]
                elif row['state'] in {'uploading', 'submitting', 'uncertain'}:
                    # Preserve the orphan intent until the exact submission can
                    # be found. Unknown outcomes must not discard cleanup keys.
                    if row['input_file_id'] is None:
                        async for item in client.files.list(purpose='batch', limit=100):
                            value = _json(item)
                            if value.get('filename') == f"bron-{row['id']}.jsonl":
                                row['input_file_id'] = value['id']
                                await store.pool.execute('UPDATE ingestion_batches SET input_file_id=$2 WHERE id=$1', row['id'], value['id'])
                                break
                            if value.get('created_at', 0) < row['created_at'].timestamp() - 600:
                                break
                        if row['input_file_id'] is None:
                            await store.pool.execute("UPDATE ingestion_batches SET next_poll_at=now()+interval '15 minutes' WHERE id=$1", row['id'])
                            continue
                    found = False
                    async for item in client.batches.list(limit=100):
                        value = _json(item)
                        if (value.get('metadata') or {}).get('bron_intent') == str(row['id']):
                            await store.pool.execute('UPDATE ingestion_batches SET provider_batch_id=$2 WHERE id=$1', row['id'], value['id'])
                            found = True
                            break
                        if value.get('created_at', 0) < row['created_at'].timestamp() - 600:
                            break
                    if found or row['state'] != 'uploading':
                        await store.pool.execute("UPDATE ingestion_batches SET next_poll_at=now()+interval '15 minutes' WHERE id=$1", row['id'])
                        continue
                if not await _delete_files(client, row):
                    await store.pool.execute("UPDATE ingestion_batches SET next_poll_at=now()+interval '15 minutes' WHERE id=$1", row['id'])
                    continue
            await store.pool.execute("UPDATE ingestion_batches SET state=CASE WHEN job_id IS NULL THEN 'cleaned' ELSE 'complete' END,credential_ciphertext='',updated_at=now() WHERE id=$1", row['id'])
        except Exception:
            await store.pool.execute("UPDATE ingestion_batches SET next_poll_at=now()+interval '15 minutes' WHERE id=$1", row['id'])
