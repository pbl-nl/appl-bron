"""A fresh collection must survive a needed translation before review."""
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock,patch
from backend.pipeline.dutch_output import ensure_dutch

class LanguageAuditTests(unittest.IsolatedAsyncioTestCase):
    async def test_missing_audit_directory_is_created_without_storing_answer_text(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder); audit=root/'collection'/'audit'/'user'
            rag=SimpleNamespace(llm_model_name='gpt-6-luna',language_audit_dir=audit,
                llm_model_func=AsyncMock(return_value='De groep telt 25 deelnemers in deze meting. [1]'))
            with patch('backend.pipeline.dutch_output.__file__',str(root/'dutch_output.py')),patch('backend.pipeline.dutch_output.needs_translation',side_effect=[True,False]):
                answer=await ensure_dutch('The group contains 25 participants in this measurement. [1]',rag)
            self.assertIn('25 deelnemers',answer)
            entry=json.loads((audit/'language-repairs.jsonl').read_text(encoding='utf8'))
            self.assertTrue(entry['citations_preserved']);self.assertTrue(entry['numbers_preserved'])
            self.assertNotIn('deelnemers',json.dumps(entry));self.assertNotIn('participants',json.dumps(entry))
            self.assertFalse((root/'logs').exists())
