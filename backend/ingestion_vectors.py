"""Batch graph vectors in a fresh, private ingestion workspace.

LightRAG 1.4.9.3 awaits a one-record vector upsert while holding each graph
entity lock. This also serializes relationships sharing an entity. During a
fresh insert, graph merging reads the graph, never these vector stores. Keep
its final vector records here and flush them before BRON can commit the index.
Do not use this adapter for query workspaces or incremental index updates.
"""
import asyncio
from copy import deepcopy
from itertools import islice

from lightrag.utils import safe_vdb_operation_with_exception


class DeferredGraphVectors:
    def __init__(self, *storages, batch_size=64, concurrency=2):
        if not 1 <= batch_size <= 64 or not 1 <= concurrency <= 2:
            raise ValueError('Invalid ingestion vector batch limits.')
        self.batch_size, self.concurrency = batch_size, concurrency
        self.buffers = []
        self.accepting = True
        for storage in storages:
            pending = {}
            original = storage.upsert

            async def collect(records, pending=pending):
                if not self.accepting:
                    raise RuntimeError('Graph vector collection has finished.')
                # Upserts retain their last value for an ID, just like the
                # original store. Copy records so later graph work cannot alter
                # an already accepted vector description or source list.
                pending.update(deepcopy(records))

            self.buffers.append((storage, original, pending))
            storage.upsert = collect

    @property
    def total(self):
        return sum(len(pending) for _, _, pending in self.buffers)

    async def flush(self, progress=None):
        self.accepting = False
        total, completed = self.total, 0
        if progress:
            progress(completed, total)

        def batches():
            for _, original, pending in self.buffers:
                records = iter(pending.items())
                while batch := dict(islice(records, self.batch_size)):
                    yield original, batch

        remaining = batches()

        async def worker():
            nonlocal completed
            for original, batch in remaining:
                # Preserve the pinned merger's bounded VDB retry policy. The
                # provider remains responsible for transport limits and usage.
                await safe_vdb_operation_with_exception(
                    operation=lambda: original(batch),
                    operation_name='ingestion_vector_batch',
                    entity_name='private ingestion workspace',
                    max_retries=3, retry_delay=.1)
                completed += len(batch)
                if progress:
                    progress(completed, total)

        tasks = [asyncio.create_task(worker()) for _ in range(self.concurrency)]
        try:
            await asyncio.gather(*tasks)
        except BaseException:
            # gather alone does not cancel siblings after an error. Never
            # leave a provider call running after this attempt is disposed.
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            raise

    async def persist(self):
        # finalize_storages() closes handles; NanoVectorDB's finalize() is a
        # no-op. The normal ainsert callback ran before these deferred writes,
        # so explicitly persist them and fail closed on a rejected save.
        for storage, _, _ in self.buffers:
            if await storage.index_done_callback() is False:
                raise RuntimeError('Could not persist ingestion vectors.')

    def close(self):
        self.accepting = False
        for storage, original, pending in self.buffers:
            storage.upsert = original
            pending.clear()
        self.buffers.clear()
