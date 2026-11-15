"""Offline timing/count fixture through the actual LightRAG ingestion path.

Run ``python -B -m checks.benchmark_ingestion``. API latency is simulated;
results establish request overhead, not live-provider throughput or quality.
"""
import argparse
import asyncio
import hashlib
import json
import logging
from pathlib import Path
import tempfile
from time import perf_counter
from unittest.mock import patch
from uuid import uuid4

import numpy as np

from checks.test_ingestion_concurrency import (
    Ingestion, _MemoryStore, _MemoryCheckpoint, initialize_pipeline_status, initialize_share_data,
)


class ImmediateGraphVectors:
    """Benchmark control: use the unmodified pinned upstream vector upserts."""
    def __init__(self, *args, **kwargs): pass
    async def flush(self, progress=None, *, collect_all=False): pass
    async def persist(self): pass
    def close(self): pass


async def run_ingestion(*, entities=96, latency=.02, fail_embeddings=False,
                        batched=True, missing_entity=False, cancel_embeddings=False,
                        fail_persist=False):
    calls = {'embedding_requests': 0, 'embedded_texts': 0, 'llm_requests': 0,
             'max_embedding_concurrency': 0, 'batch_sizes': []}
    active = 0
    snapshot = {}
    embedding_started = asyncio.Event()
    cancelled = False
    with tempfile.TemporaryDirectory() as directory:
        store = _MemoryStore(Path(directory))
        service = Ingestion(store, checkpoint_factory=_MemoryCheckpoint)
        collection, operation = uuid4(), uuid4()
        job = dict(id=operation, collection_id=collection, document_id=1,
                   user_id='offline-benchmark', worker_id=uuid4())
        root = store.settings.data_dir / 'collections' / str(collection)
        root.mkdir(parents=True)
        path = root / 'synthetic.txt'
        path.write_text('Hub onderzoekt de organisaties in deze synthetische publicatie.', encoding='utf-8')
        store.documents[(collection, 1)] = dict(id=1, title='Synthetic benchmark',
            storage_path=path.name, sha256=hashlib.sha256(path.read_bytes()).hexdigest())

        async def commit(job, chunks, graph, vectors, pages):
            # Creation timestamps are operational metadata, not indexed content.
            def clean(value):
                if isinstance(value, dict):
                    return {k: clean(v) for k, v in value.items()
                            if k not in {'__created_at__', 'created_at', 'create_time', 'update_time'}}
                if isinstance(value, (list, tuple)):
                    return [clean(v) for v in value]
                return value
            canonical = clean(dict(chunks=chunks, nodes=sorted(graph.nodes(data=True)),
                edges=sorted(graph.edges(data=True)),
                vectors={k: sorted(v, key=lambda row: row[0]['__id__']) for k, v in vectors.items()}))
            snapshot.update(chunks=len(chunks), entities=graph.number_of_nodes(),
                relations=graph.number_of_edges(),
                vector_counts={name: len(rows) for name, rows in vectors.items()},
                fingerprint=hashlib.sha256(json.dumps(canonical, sort_keys=True).encode()).hexdigest())
            store.results[operation] = ('complete', None)

        service.commit = commit

        class OfflineProvider:
            llm_model_name = 'offline-benchmark'
            def __init__(self, *args, **kwargs): pass
            async def close(self):
                calls['active_on_close'] = active
            async def embedding_func(self, texts):
                nonlocal active
                calls['embedding_requests'] += 1
                calls['embedded_texts'] += len(texts)
                calls['batch_sizes'].append(len(texts))
                active += 1
                calls['max_embedding_concurrency'] = max(active, calls['max_embedding_concurrency'])
                try:
                    if cancel_embeddings and len(texts) > 1:
                        embedding_started.set()
                        await asyncio.Event().wait()
                    await asyncio.sleep(latency)
                    if fail_embeddings and any(text.startswith('Hub\n') for text in texts):
                        raise RuntimeError('Synthetic embedding failure')
                    return np.asarray([np.tile(np.frombuffer(hashlib.sha256(text.encode()).digest(),
                                      dtype=np.uint8), 48) + 1.0 for text in texts], dtype=np.float32)
                finally:
                    active -= 1
            async def llm_model_func(self, *args, **kwargs):
                calls['llm_requests'] += 1
                await asyncio.sleep(latency)
                names = ['Hub'] + [f'Organisatie{i:03d}' for i in range(1, entities)]
                return '\n'.join(
                    [f'entity<|#|>{name}<|#|>organization<|#|>{name} neemt deel aan onderzoek.'
                     for name in (names[:-1] if missing_entity else names)] +
                    [f'relation<|#|>Hub<|#|>{name}<|#|>onderzoek<|#|>Hub onderzoekt {name}.' for name in names[1:]] +
                    ['<|COMPLETE|>'])

        initialize_share_data()
        await initialize_pipeline_status()
        started = perf_counter()
        from backend.ingestion_vectors import DeferredGraphVectors
        class RejectPersistence(DeferredGraphVectors):
            async def persist(self):
                from unittest.mock import AsyncMock
                self.buffers[0][0].index_done_callback = AsyncMock(return_value=False)
                await super().persist()
        adapter = RejectPersistence if fail_persist else DeferredGraphVectors if batched else ImmediateGraphVectors
        with patch('backend.ingestion.Provider', OfflineProvider), patch('backend.ingestion.DeferredGraphVectors', adapter):
            task = asyncio.create_task(service.process(job))
            try:
                if cancel_embeddings:
                    await asyncio.wait_for(embedding_started.wait(), timeout=10)
                    task.cancel()
                await asyncio.wait_for(task, timeout=60)
            except asyncio.CancelledError:
                if not cancel_embeddings:
                    raise
                cancelled = True
            finally:
                if not task.done():
                    task.cancel()
                await asyncio.gather(task, return_exceptions=True)
        from lightrag.kg import shared_storage
        remaining = sum(key.startswith(str(operation) + '-')
            for registry in (shared_storage._shared_dicts, shared_storage._init_flags, shared_storage._update_flags)
            for key in registry)
        progress_updates = [args[2] for sql, args in store.updates if 'SET progress=' in sql]
        return dict(seconds=round(perf_counter()-started, 3), api_latency_ms=round(latency*1000),
                    status=store.results.get(operation), cancelled=cancelled, namespaces_remaining=remaining,
                    progress=progress_updates[-1] if progress_updates else {}, **calls, **snapshot)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--entities', type=int, default=96)
    parser.add_argument('--latency', type=float, default=.02)
    parser.add_argument('--compare', action='store_true', help='Compare original vector writes with batching.')
    args = parser.parse_args()
    if not 2 <= args.entities <= 2000 or not 0 <= args.latency <= 1:
        parser.error('Use 2..2000 entities and 0..1 seconds of simulated latency.')
    logging.getLogger('lightrag').setLevel(logging.CRITICAL)
    async def measure():
        if args.compare:
            # Warm tokenizer/import caches equally before the timed variants.
            await run_ingestion(entities=2, latency=0)
            before = await run_ingestion(entities=args.entities, latency=args.latency, batched=False)
            after = await run_ingestion(entities=args.entities, latency=args.latency)
            if before.get('fingerprint') != after.get('fingerprint') or after['status'][0] != 'complete':
                raise SystemExit('The control and batched indexes differ.')
            result = {'before': before, 'after': after, 'same_index': True}
        else:
            result = await run_ingestion(entities=args.entities, latency=args.latency)
        # Timestamps are covered by tests; omit them from the timing report.
        for item in ([result['before'], result['after']] if args.compare else [result]):
            item.pop('progress')
        return result
    print(json.dumps(asyncio.run(measure()), indent=2))


if __name__ == '__main__':
    main()
