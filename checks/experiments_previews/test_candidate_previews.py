"""Retain the rejected preview prototype's regression for experiment replay."""
import json
from pathlib import Path
import sys
import unittest
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from backend.pipeline.candidate_previews import source_preview

class CandidatePreviewRegression(unittest.TestCase):
    def test_table_header_and_count_survive_experimental_window(self):
        fixture=json.loads((ROOT/'checks/fixtures/twitter16-preview.json').read_text(encoding='utf-8'))
        preview=source_preview(fixture['content'],fixture['queries'])
        self.assertIn('Twitter15 Twitter16',preview)
        self.assertIn('# source tweets 742 412',preview)
        self.assertLessEqual(len(preview),3000)

if __name__=='__main__':unittest.main()
