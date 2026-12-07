"""A real indexed table must remain recognizable at the selector boundary."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.pipeline.evidence_retrieval import EvidenceRetriever


class TablePreviewRegression(unittest.TestCase):
    def test_selector_sees_relevant_rows_headers_population_and_unit(self):
        record = json.loads((ROOT/'checks/fixtures/table-preview.json').read_text(encoding='utf-8'))
        records = {record['id']: record}
        retriever = object.__new__(EvidenceRetriever)
        retriever.media = records
        retriever.media_text = {record['id']: record['title'] + '\n' + json.dumps(
            [f['item'] for f in record['fragments']], ensure_ascii=False)}
        preview = retriever.previews([], [record['id']], [
            'Hoeveel mantelzorgers geven hun partner persoonlijke verzorging of verpleegkundige hulp?'])['media'][0]['preview']
        for required in ['persoonlijke verzorging', 'verpleegkundige hulp', 'partner',
                         'geeft al', 'wil geven', 'procenten', '2024', '197', '28', '24']:
            self.assertIn(required, preview)
        self.assertLessEqual(len(preview), 3000)


if __name__ == '__main__':
    unittest.main()
