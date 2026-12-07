"""Regression: source intervals and rejected ratios are not citations/calculations."""
import sys
from pathlib import Path
import unittest
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from backend.pipeline.answer_review import arithmetic_violations


class ReviewLiteralTest(unittest.TestCase):
    def test_explicitly_rejected_ratio_is_not_a_calculation(self):
        text='8/25 is geen geldige teller-noemercombinatie: de populaties verschillen. [1]'
        self.assertEqual(arithmetic_violations(text),[])

    def test_equations_and_positive_ratio_claims_stay_blocked(self):
        for text in ['8/25 = 32% is geen geldige combinatie. [1]',
                     'De verhouding is 8/25. [1]',
                     '8/25 is niet onjuist. [1]',
                     '8/25 is geen geldige combinatie voor groep A, maar wel voor groep B. [1]',
                     '8/25 is geen geldige combinatie? Toch wel. [1]',
                     '8/25 is geen geldige combinatie. Daarnaast is 4/20 de uitkomst. [1]']:
            self.assertTrue(arithmetic_violations(text),text)

    def test_source_bound_intervals_preserve_values_without_citation_syntax(self):
        from backend.pipeline.source_intervals import normalize_source_intervals
        text='De raming is 500 megaton [480–520] en eerder 30,5 [10,2–50,8]. [1]'
        result,changes=normalize_source_intervals(text,{'1':'Raming 50 0 [480-520]. Eerder 30,5 [10,2 - 50,8].'})
        self.assertEqual(result,'De raming is 500 megaton (480–520) en eerder 30,5 (10,2–50,8). [1]')
        self.assertEqual(len(changes),2)

    def test_unknown_citations_and_unverified_intervals_are_not_hidden(self):
        from backend.pipeline.source_intervals import normalize_source_intervals
        source={'1':'Raming 500 [480-520].'}
        for text in ['De raming is 500. [480–520] [1]',
                     'De raming is 500 [480–520]. [2]',
                     'De raming is 500 [1–2]. [1]',
                     'De raming is 501 [480–520]. [1]',
                     'De raming is 500 [480–520].']:
            self.assertEqual(normalize_source_intervals(text,source),(text,[]),text)

    def test_interval_cannot_cite_its_own_bounds_as_support(self):
        from backend.pipeline.source_intervals import normalize_source_intervals
        text='De raming is 12 [10-14] kg. [1]'
        evidence={'1':'Andere gegevens.','10':'De raming is 12 [10-14] kg.'}
        self.assertEqual(normalize_source_intervals(text,evidence),(text,[]))

    def test_spaced_source_interval_does_not_become_subtraction(self):
        from backend.pipeline.source_intervals import normalize_source_intervals
        text='De raming is 500 [480 - 520] megaton. [1]'
        answer,changes=normalize_source_intervals(text,{'1':text})
        self.assertEqual(answer,'De raming is 500 (480 – 520) megaton. [1]')
        self.assertEqual(arithmetic_violations(answer),[])

    def test_prose_before_real_citation_range_cannot_hide_unknown_ids(self):
        from backend.pipeline.source_intervals import normalize_source_intervals
        source={'1':'De raming is 12 [10-14] kg.'}
        for text in ['Zie hoofdstuk 12 en bronnen [10–14]. [1]',
                     '12 onderzoeken volgens bronnen [10–14]. [1]',
                     'Zie hoofdstuk 12 [10–14]. [1]']:
            self.assertEqual(normalize_source_intervals(text,source),(text,[]),text)

if __name__=='__main__':unittest.main()
