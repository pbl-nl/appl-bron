"""Batching regressions at the real graph-merger/embedding call boundary."""
import unittest

from checks.benchmark_ingestion import run_ingestion


class IngestionBatchingTests(unittest.IsolatedAsyncioTestCase):
    async def test_hub_graph_batches_vectors_without_losing_records(self):
        result = await run_ingestion(entities=16, latency=.001)
        self.assertEqual(result['status'], ('complete', None))
        self.assertEqual((result['chunks'], result['entities'], result['relations']), (1, 16, 15))
        self.assertEqual(result['vector_counts'], {'chunks': 1, 'entities': 16, 'relationships': 15})
        self.assertEqual(result['embedded_texts'], 32)
        self.assertEqual(result['llm_requests'], 2)
        self.assertLessEqual(result['max_embedding_concurrency'], 2)
        self.assertLessEqual(result['embedding_requests'], 3,
            'A hub graph must not make one remote request for every node and edge.')
        phases = {event['phase']: event for event in result['progress']['events']}
        self.assertEqual((phases['embedding']['current'], phases['embedding']['total']), (31, 31))
        self.assertEqual(phases['embedding']['unit'], 'vectors')

    async def test_batched_index_equals_original_vectors_graph_and_sources(self):
        # Also covers a node introduced by an edge rather than entity extraction.
        before = await run_ingestion(entities=12, latency=0, batched=False, missing_entity=True)
        after = await run_ingestion(entities=12, latency=0, missing_entity=True)
        self.assertEqual(before['status'], ('complete', None))
        self.assertEqual(after['status'], ('complete', None))
        self.assertEqual(before['fingerprint'], after['fingerprint'])
        self.assertEqual(before['embedded_texts'], after['embedded_texts'])
        self.assertEqual(before['llm_requests'], after['llm_requests'])

    async def test_vector_failure_never_commits_and_cleans_attempt(self):
        result = await run_ingestion(entities=8, latency=.001, fail_embeddings=True)
        self.assertEqual(result['status'][0], 'failed')
        self.assertNotIn('fingerprint', result)
        self.assertEqual(result['active_on_close'], 0)
        self.assertEqual(result['namespaces_remaining'], 0)

    async def test_cancellation_during_batch_flush_stops_provider_calls(self):
        result = await run_ingestion(entities=8, latency=0, cancel_embeddings=True)
        self.assertTrue(result['cancelled'])
        self.assertIsNone(result['status'])
        self.assertEqual(result['active_on_close'], 0)
        self.assertEqual(result['namespaces_remaining'], 0)

    async def test_rejected_vector_persistence_never_commits(self):
        result = await run_ingestion(entities=8, latency=0, fail_persist=True)
        self.assertEqual(result['status'][0], 'failed')
        self.assertNotIn('fingerprint', result)
        self.assertEqual(result['namespaces_remaining'], 0)


if __name__ == '__main__':
    unittest.main()
