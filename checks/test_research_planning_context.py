import json
import unittest
import tiktoken

from backend.pipeline.research_planning_context import planning_source_scope


class PlanningScopeTests(unittest.TestCase):
    def setUp(self):
        self.tokenizer = tiktoken.get_encoding('cl100k_base')
        self.documents = {1: {'title': 'Geselecteerd rapport', 'date': '2024-01-01', 'private_field': 'not exported'},
                          2: {'title': 'Uitgesloten rapport', 'content': 'not exported'}}

    def test_selection_exports_only_identity_not_content_or_ambiguous_dates(self):
        result = planning_source_scope(self.documents, [1], self.tokenizer)
        self.assertEqual(result['documents'], [{'document': 1, 'title': 'Geselecteerd rapport', 'title_truncated': False}])
        self.assertEqual(result['identities_omitted'], 0)
        self.assertNotIn('2024', json.dumps(result))
        self.assertNotIn('not exported', json.dumps(result))

    def test_collection_and_empty_selection_remain_distinct_without_biased_sampling(self):
        collection = planning_source_scope(self.documents, None, self.tokenizer)
        empty = planning_source_scope(self.documents, [], self.tokenizer)
        self.assertEqual((collection['kind'], collection['document_count'], collection['documents']), ('collection', 2, []))
        self.assertEqual((empty['kind'], empty['document_count'], empty['documents']), ('empty', 0, []))

    def test_unknown_selection_never_falls_back_to_collection(self):
        for selection in [[3], [True], '1']:
            with self.assertRaises(ValueError):
                planning_source_scope(self.documents, selection, self.tokenizer)

    def test_large_selection_has_bounded_tokens_and_explicit_omissions(self):
        documents = {i: {'title': ('Untrusted title ' + str(i)) * 200} for i in range(30)}
        result = planning_source_scope(documents, list(documents), self.tokenizer, maximum_tokens=240)
        self.assertLessEqual(len(self.tokenizer.encode(json.dumps(result, ensure_ascii=False))), 240)
        self.assertEqual(result['identities_omitted'] + len(result['documents']), 30)
        self.assertTrue(all(r['title_truncated'] for r in result['documents']))

    def test_duplicates_do_not_inflate_scope_and_input_is_unchanged(self):
        before = json.dumps(self.documents)
        result = planning_source_scope(self.documents, [1, 1], self.tokenizer)
        self.assertEqual(result['document_count'], 1)
        self.assertEqual(json.dumps(self.documents), before)


if __name__ == '__main__':
    unittest.main()
