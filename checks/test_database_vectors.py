"""Retrieval contracts against real SQL; the provider and corpus are synthetic."""
from backend.runtime import DatabaseVectors
from backend.store import uid
from checks.test_ingestion_execution import IngestionDatabaseCase


class DatabaseVectorTests(IngestionDatabaseCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        other = await self.store.create_collection('alice', 'Other collection', 'personal')
        collection = uid(self.collection)
        rows = [
            (collection, 'chunks', 'near', 1, {'__id__': 'near'}, [.8, .6]),
            # A larger magnitude must not outrank a better cosine match.
            (collection, 'chunks', 'far', 1, {'__id__': 'far'}, [3., 4.]),
            (collection, 'chunks', 'opposite', 1, {'__id__': 'opposite'}, [-1., 0.]),
            (collection, 'chunks', 'excluded', 2, {'__id__': 'excluded'}, [1., 0.]),
            (uid(other['id']), 'chunks', 'foreign-collection', 1, {'__id__': 'foreign-collection'}, [1., 0.]),
            (collection, 'entities', 'foreign-namespace', 1, {'__id__': 'foreign-namespace'}, [1., 0.]),
            (collection, 'entities', 'e1', 1, {'entity_name': 'Bibliotheek'}, [1., 0.]),
            (collection, 'entities', 'e2', 2, {'entity_name': 'Bibliotheek'}, [.8, .6]),
            (collection, 'entities', 'e3', 1, {'entity_name': 'Buurt'}, [.6, .8]),
        ]
        await self.store.pool.executemany('INSERT INTO vectors VALUES($1,$2,$3,$4,$5,$6)',
            [(*row[:-1], row[-1] + [0.] * 1534) for row in rows])

    async def assert_ranking_contract(self):
        vectors = DatabaseVectors(self.store, self.collection, 'chunks')
        x, y = [1., 0.] + [0.] * 1534, [0., 1.] + [0.] * 1534
        # Include foreign IDs in the allowlist so it cannot hide a missing
        # collection/namespace predicate. The excluded same-collection row wins
        # globally, so filtering after top-k would also produce a wrong result.
        allowed = {'near', 'far', 'opposite', 'foreign-collection', 'foreign-namespace'}
        cases = [
            ('scope before top-k', [x], allowed, {'limit': 1}, [['near']]),
            ('cosine order per query', [x, y], allowed, {}, [['near', 'far'], ['far', 'near', 'opposite']]),
            ('minimum similarity', [x], allowed, {'minimum': .7}, [['near']]),
            ('empty scope', [x, y], set(), {}, [[], []]),
            ('missing IDs', [x], {'missing'}, {}, [[]]),
        ]
        for name, queries, scope, options, expected in cases:
            with self.subTest(contract=name):
                self.assertEqual(await vectors.rank(queries, scope, **options), expected)
        entities = DatabaseVectors(self.store, self.collection, 'entities')
        self.assertEqual(await entities.rank([x], {'Bibliotheek', 'Buurt'}, key='entity_name', limit=2),
                         [['Bibliotheek', 'Buurt']])

    async def test_postgres_fallback_filters_and_ranks_real_rows(self):
        self.store.vector_extension = False
        await self.assert_ranking_contract()

    async def test_pgvector_obeys_the_same_retrieval_contract(self):
        if not self.store.vector_extension:
            self.skipTest('pgvector is not installed in this PostgreSQL server.')
        await self.assert_ranking_contract()
