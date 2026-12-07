"""Retain upstream extraction order and timestamps across local index replay.

The pinned extractor's result order and completion timestamps affect merge
prompts. Save its first complete output verbatim; never reconstruct that order
from provider completion order, batch output order, or a later wall clock.
"""
from copy import deepcopy


def pack_results(results):
    return [{'nodes': nodes, 'edges': [[list(key), value] for key, value in edges.items()]}
            for nodes, edges in results]


def unpack_results(payload):
    return [(item['nodes'], {tuple(key): value for key, value in item['edges']})
            for item in deepcopy(payload)]


async def install_stage_checkpoint(rag, checkpoint):
    key = 'graph-extraction:' + checkpoint.fingerprint
    saved = await checkpoint.store.pool.fetchval(
        'SELECT payload FROM ingestion_checkpoints WHERE job_id=$1 AND key=$2',
        checkpoint.job['id'], key)
    original = rag._process_extract_entities

    async def extract(chunks, pipeline_status=None, pipeline_status_lock=None):
        nonlocal saved
        if saved is not None:
            return unpack_results(saved)
        result = await original(chunks, pipeline_status, pipeline_status_lock)
        payload = pack_results(result)
        async with checkpoint.store.pool.acquire() as db, db.transaction():
            await checkpoint._owner(db)
            saved = await db.fetchval(
                "INSERT INTO ingestion_checkpoints(job_id,key,kind,payload) VALUES($1,$2,'graph_extraction',$3) "
                'ON CONFLICT(job_id,key) DO UPDATE SET payload=ingestion_checkpoints.payload RETURNING payload',
                checkpoint.job['id'], key, payload)
        return unpack_results(saved)

    rag._process_extract_entities = extract
