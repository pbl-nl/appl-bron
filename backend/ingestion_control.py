"""Durable user intent, fenced dispatch and independent provider reconciliation."""
import asyncio
import json
import logging
from pathlib import Path

from fastapi import HTTPException

from .store import uid


async def delete_document(db, cid, doc):
    """Remove one document and its index; the caller holds its row lock in a transaction."""
    await db.execute('INSERT INTO document_cleanup(collection_id,document_id,storage_path) VALUES($1,$2,$3) ON CONFLICT DO NOTHING', cid, doc['id'], doc['storage_path'])
    await db.execute('UPDATE ingestion_batches SET next_poll_at=now() WHERE job_id IN (SELECT id FROM jobs WHERE collection_id=$1 AND document_id=$2)', cid, doc['id'])
    await db.execute('DELETE FROM jobs WHERE collection_id=$1 AND document_id=$2', cid, doc['id'])
    for table, column in [('chunks','document_id'), ('media','document_id'), ('vectors','source_document'), ('graph_records','source_document')]:
        await db.execute(f'DELETE FROM {table} WHERE collection_id=$1 AND {column}=$2', cid, doc['id'])
    await db.execute("UPDATE documents SET status='deleted',metadata='{}'::jsonb WHERE collection_id=$1 AND id=$2", cid, doc['id'])
    # An emptied explicit selection stays empty; never broaden to all documents.
    await db.execute('UPDATE chats SET document_ids=array_remove(document_ids,$2),revision=revision+1 WHERE collection_id=$1 AND $2=ANY(document_ids)', cid, doc['id'])


async def delete_all_documents(store, user, body):
    """Empty every collection of this local installation so embeddings can change."""
    from .provider_settings import status
    if not store.settings.dev_user:
        raise HTTPException(403, 'De beheerder stelt de provider en modellen van deze gedeelde omgeving in.')
    expected = body.get('document_count')
    if body.get('confirm') is not True or type(expected) is not int:
        raise HTTPException(422, 'Bevestig het verwijderen van alle documenten.')
    async with store.pool.acquire() as db, db.transaction():
        # Serialize with provider saves, and block new imports until committed so
        # the installation is verifiably empty when the embedding lock is released.
        await db.execute('SELECT pg_advisory_xact_lock(71280334)')
        await db.execute('LOCK TABLE documents, vectors IN EXCLUSIVE MODE')
        docs = await db.fetch("SELECT * FROM documents WHERE status<>'deleted' ORDER BY collection_id,id FOR UPDATE")
        if len(docs) != expected:
            raise HTTPException(409, 'Het aantal documenten is ondertussen gewijzigd. Vernieuw de instellingen en probeer opnieuw.')
        for doc in docs:
            await delete_document(db, doc['collection_id'], doc)
        # Index rows not tied to a live document (e.g. copied legacy indexes)
        # would otherwise keep the embedding configuration locked.
        for table in ('chunks', 'media', 'vectors', 'graph_records'):
            await db.execute(f'DELETE FROM {table}')
        await db.execute('UPDATE collections SET revision=revision+1')
    return await status(store, user)


async def control_jobs(store, user, collection, identifiers, action, *, only_due=False):
    if action not in {'cancel', 'quick', 'resume', 'delete'}:
        raise HTTPException(422, 'Ongeldige verwerkingsactie.')
    if not isinstance(identifiers, list) or not 1 <= len(identifiers) <= 100:
        raise HTTPException(422, 'Selecteer 1 tot 100 bestanden.')
    identifiers = list(dict.fromkeys(uid(value) for value in identifiers))
    cid = uid(collection)
    async with store.pool.acquire() as db, db.transaction():
        await store.collection(user, cid, write=True, connection=db)
        rows = await db.fetch('SELECT * FROM jobs WHERE collection_id=$1 AND id=ANY($2::uuid[]) ORDER BY id FOR UPDATE', cid, identifiers)
        if len(rows) != len(identifiers):
            raise HTTPException(409, 'De selectie is gewijzigd. Vernieuw het overzicht.')
        if only_due:
            # Lock/recheck the deadline: completion or a manual stop may have won.
            due = await db.fetchval("SELECT EXISTS(SELECT 1 FROM jobs WHERE id=ANY($1::uuid[]) AND status IN ('pending','processing') AND mode<>'quick' AND quick_after<=now())", identifiers)
            if not due: return {'accepted': 0, 'action': action}
        for row in rows:
            if action != 'delete' and row['status'] == 'complete':
                raise HTTPException(409, 'Een voltooid bestand hoeft niet opnieuw te worden verwerkt.')
            if action == 'resume' and row['status'] not in {'cancelled', 'cancelling'}:
                raise HTTPException(409, 'Alleen gestopte verwerking kan worden hervat.')
            if action == 'quick' and row['status'] == 'failed' and row['wait_reason'] in {'inputs_changed','credentials_changed'}:
                raise HTTPException(409, 'Controleer de gewijzigde instellingen en kies eerst Opnieuw proberen.')
        for row in rows:
            if action == 'delete':
                doc = await db.fetchrow('SELECT * FROM documents WHERE collection_id=$1 AND id=$2 FOR UPDATE', cid, row['document_id'])
                if doc is None: continue
                await delete_document(db, cid, doc)
                continue
            desired = 'quick' if action == 'quick' else row['mode'] if action == 'resume' else None
            if row['status'] == 'cancelled' and action == 'cancel': continue
            if row['status'] == 'cancelling' and row['desired_mode'] == desired:
                await db.execute('UPDATE jobs SET next_run_at=now(),control_error=NULL WHERE id=$1', row['id'])
                continue
            await db.execute("""UPDATE jobs SET status='cancelling',generation=generation+1,
                desired_mode=$2,control_lease_until=coalesce(control_lease_until,lease_until),
                worker_id=NULL,lease_until=NULL,wait_reason='cancellation',stage='Wacht op stoppen',
                control_error=NULL,quick_after=NULL,next_run_at=now(),updated_at=now() WHERE id=$1""", row['id'], desired)
            await db.execute('UPDATE ingestion_batches SET next_poll_at=now() WHERE job_id=$1', row['id'])
            await db.execute("UPDATE documents SET status='cancelled' WHERE collection_id=$1 AND id=$2", cid, row['document_id'])
        await db.execute('UPDATE collections SET revision=revision+1 WHERE id=$1', cid)
    return {'accepted': len(identifiers), 'action': action}


async def reconcile_job(store, job):
    """Never send new model work here; collect known results before resuming."""
    from .ingestion_batch import BatchExecution, BatchRecoveryRequired, TERMINAL, _json
    from .ingestion_checkpoint import IngestionCheckpoint
    from .provider import Provider
    from .provider_settings import current

    # The old lease bounds unresolved local HTTP. Known results can still arrive
    # and be journalled, but all new sends/publication have already been fenced.
    sending = await store.pool.fetchval("SELECT EXISTS(SELECT 1 FROM ingestion_requests WHERE job_id=$1 AND status='sending')", job['id'])
    lease_live = await store.pool.fetchval('SELECT coalesce($1::timestamptz>now(),false)', job['control_lease_until'])
    if sending and lease_live: return
    rows = await store.pool.fetch("SELECT * FROM ingestion_batches WHERE job_id=$1 AND state NOT IN ('complete','cleaned') ORDER BY created_at", job['id'])
    for saved in rows:
        row = dict(saved)
        # A recorded upload with state=uploading has not acquired the separate
        # submission fence. The cancelled worker can no longer acquire it.
        upload_only = row['state'] == 'uploading' and row['input_file_id'] and not row['provider_batch_id']
        if row['state'] in {'uploading','submitting','uncertain'} and lease_live and not upload_only and not row['provider_batch_id']: return
        if upload_only or row['state'] == 'prepared' or (row['state'] == 'failed' and not row['provider_batch_id']):
            await store.pool.execute("UPDATE ingestion_batches SET state='complete',next_poll_at=now() WHERE id=$1", row['id'])
            continue
        if not row['credential_ciphertext']:
            raise BatchRecoveryRequired('batch_credentials')
        credentials = json.loads(store.cipher.decrypt(row['credential_ciphertext'].encode()))
        config = {**current(store.settings), 'api_base': credentials['base'], 'embedding_api_base': credentials['base']}
        connection = {'key': credentials['key'], 'embedding_key': credentials['key'], 'config': config, 'source': row['credential_source']}
        provider = Provider(store, job['user_id'], job['collection_id'], credentials['key'],
            row['credential_source'], job['id'], purpose='ingestion', connection=connection)
        try:
            checkpoint = IngestionCheckpoint(store, job)
            await checkpoint.load()
            execution = BatchExecution(store, job, provider, checkpoint, control=True)
            if not row['provider_batch_id']:
                await execution._reconcile(row)
                if not row['provider_batch_id']: return
            batch = _json(await provider.client.batches.retrieve(row['provider_batch_id']))
            if batch['status'] not in TERMINAL:
                if batch['status'] != 'cancelling':
                    await provider.client.batches.cancel(row['provider_batch_id'])
                return
            try:
                await execution._poll_result(row)
            except BatchRecoveryRequired as exc:
                if exc.reason != 'batch_failed': raise
                # Explicit Continue/Resume authorizes retry of known failures,
                # but malformed or unattributable files remain a visible blocker.
                await store.pool.execute("UPDATE ingestion_batches SET state='complete',next_poll_at=now() WHERE id=$1", row['id'])
        finally:
            await provider.close()
    async with store.pool.acquire() as db, db.transaction():
        valid = await db.fetchrow("SELECT * FROM jobs WHERE id=$1 AND generation=$2 AND status='cancelling' FOR UPDATE", job['id'], job['generation'])
        if valid is None: return
        await db.execute("UPDATE ingestion_requests SET status='uncertain' WHERE job_id=$1 AND status='sending'", job['id'])
        uncertain = await db.fetchval("SELECT EXISTS(SELECT 1 FROM ingestion_requests WHERE job_id=$1 AND status='uncertain')", job['id'])
        desired = valid['desired_mode']
        status = ('failed' if uncertain else 'pending') if desired else 'cancelled'
        reason = 'uncertain' if desired and uncertain else None
        await db.execute("""UPDATE jobs SET status=$3,mode=coalesce(desired_mode,mode),desired_mode=NULL,
            control_lease_until=NULL,control_error=NULL,wait_reason=$4,next_run_at=NULL,attempt=0,
            stage=$5,error=NULL,updated_at=now() WHERE id=$1 AND generation=$2""",
            job['id'], job['generation'], status, reason, 'Gestopt' if not desired else 'In wachtrij')
        await db.execute('UPDATE documents SET status=$3 WHERE collection_id=$1 AND id=$2',
            job['collection_id'], job['document_id'], 'cancelled' if not desired else status)
        await db.execute('UPDATE collections SET revision=revision+1 WHERE id=$1', job['collection_id'])


async def cleanup_documents(store):
    for row in await store.pool.fetch('SELECT * FROM document_cleanup ORDER BY created_at LIMIT 20'):
        root = (store.settings.data_dir / 'collections' / str(row['collection_id'])).resolve()
        target = (root / row['storage_path']).resolve()
        if not target.is_relative_to(root) or target == root:
            continue
        try:
            await asyncio.to_thread(target.unlink, missing_ok=True)
            previews = root / 'previews'
            if previews.is_dir() and not previews.is_symlink():
                for preview in previews.glob(f"{row['document_id']}-*.png"):
                    if preview.resolve().is_relative_to(root):
                        await asyncio.to_thread(preview.unlink, missing_ok=True)
            await store.pool.execute('DELETE FROM document_cleanup WHERE collection_id=$1 AND document_id=$2', row['collection_id'], row['document_id'])
        except OSError:
            pass  # An old reader can still hold the Windows file; retry later.


async def maintenance_tick(store):
    from .ingestion_batch import cleanup_deleted_batches
    # A session lock elects one janitor; no transaction spans provider HTTP.
    async with store.pool.acquire() as guard:
        if not await guard.fetchval('SELECT pg_try_advisory_lock(71280339)'): return
        try:
            due = await store.pool.fetch("SELECT id,user_id,collection_id FROM jobs WHERE status IN ('pending','processing') AND mode<>'quick' AND quick_after<=now() ORDER BY quick_after LIMIT 8")
            for row in due:
                try:
                    await control_jobs(store,row['user_id'],row['collection_id'],[row['id']],'quick',only_due=True)
                except HTTPException:
                    pass  # Deleted selection or revoked access; never broaden authority.
            jobs = await store.pool.fetch("SELECT * FROM jobs WHERE status='cancelling' AND (next_run_at IS NULL OR next_run_at<=now()) ORDER BY updated_at LIMIT 8")
            for row in jobs:
                error = None
                try:
                    await asyncio.wait_for(reconcile_job(store, row), timeout=45)
                except Exception as exc:
                    error = getattr(exc, 'reason', 'cleanup_retry')
                await store.pool.execute("UPDATE jobs SET control_error=$3,next_run_at=now()+interval '10 seconds' WHERE id=$1 AND generation=$2 AND status='cancelling'", row['id'], row['generation'], error)
            await cleanup_deleted_batches(store)
            await cleanup_documents(store)
        finally:
            await guard.execute('SELECT pg_advisory_unlock(71280339)')


async def maintenance_loop(store):
    while True:
        try:
            await maintenance_tick(store)
        except Exception as exc:
            logging.getLogger(__name__).warning('Processing maintenance will retry: %s', type(exc).__name__)
        await asyncio.sleep(2)
