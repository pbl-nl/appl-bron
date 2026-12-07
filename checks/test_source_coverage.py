import unittest
from backend.pipeline.source_coverage import source_coverage


class SourceCoverageTests(unittest.TestCase):
    publications = [
        {'title':'Het heft in eigen handen', 'pdf_url':'doc4'},
        {'title':'Zet de mens centraal in de crisisaanpak', 'pdf_url':'doc5'},
        {'title':'Op zoek naar verbinding: perspectieven op werk en mantelzorg', 'pdf_url':'doc10'}]

    def test_missing_named_report_is_identified(self):
        result = source_coverage('Vergelijk Het heft in eigen handen en Zet de mens centraal in de crisisaanpak.', [{'file_path':'doc5'}], self.publications)
        self.assertEqual([item['pdf_url'] for item in result['missing']], ['doc4'])

    def test_short_main_title_and_case_are_recognized(self):
        result = source_coverage('Tabel 3.1 in OP ZOEK NAAR VERBINDING?', [{'file_path':'doc10'}], self.publications)
        self.assertEqual(len(result['requested']), 1)
        self.assertFalse(result['missing'])

    def test_general_subject_does_not_require_all_reports(self):
        self.assertEqual(source_coverage('Hoe verbeteren we eigen regie?', [], self.publications)['requested'], [])
