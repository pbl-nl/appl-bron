"""Researcher chronology regressions; run against v2 or the isolated candidate."""
import os
import unittest

if os.environ.get("BRON_TEMPORAL_TEST_BASELINE"):
    from backend.pipeline.temporal_context import interpret_time
else:
    from backend.pipeline.research_temporal import interpret_time

PUBLICATION = ("Ik moet de stand van kennis uit dit op 17 oktober 2024 verschenen rapport vastleggen. "
    "Kan onze tekst zeggen dat het cijfer voor 2023 al op alle werkelijk betaalde woon- en energielasten berust? "
    "Noteer wat toen beschikbaar was, wat werd vervangen door normen, en wat alleen nog werd verwacht.")
VERSION_AUDIT = ("Voor een historische audit wil ik exact vastleggen wat in de eerste publicatie van Toegang voor iedereen? "
    "uit 2022 over de herkomst van GTFS stond. Kan dat uit deze geselecteerde bestanden? Maak de oorspronkelijke publicatie, "
    "de beschikbare PDF-versie en het erratum van elkaar los; citeer geen 2025-tekst alsof die al in 2022 beschikbaar was.")


class ResearchTemporalTest(unittest.TestCase):
    def test_reporting_year_does_not_compete_with_knowledge_cutoff(self):
        intent = interpret_time(PUBLICATION)
        self.assertEqual(intent["cutoff"], "2024-10-17")
        self.assertFalse(intent["needs_clarification"])

    def test_retrospective_version_audit_can_use_erratum_as_later_evidence(self):
        intent = interpret_time(VERSION_AUDIT)
        self.assertEqual(intent["mode"], "version_comparison")
        self.assertIsNone(intent["cutoff"])

    def test_explicit_cutoff_still_excludes_later_sources(self):
        intent = interpret_time(VERSION_AUDIT, cutoff="2022")
        self.assertEqual(intent["mode"], "as_of")
        self.assertEqual(intent["cutoff"], "2022-12-31")

    def test_textual_strict_scope_still_wins(self):
        intent = interpret_time(VERSION_AUDIT + " Gebruik alleen bronnen die vóór 2023 beschikbaar waren.")
        self.assertEqual(intent["mode"], "as_of")

    def test_document_selection_is_not_a_historical_cutoff(self):
        intent = interpret_time(VERSION_AUDIT + " Gebruik alleen de geselecteerde bronnen.")
        self.assertEqual(intent["mode"], "version_comparison")

    @unittest.skipIf(bool(os.environ.get("BRON_TEMPORAL_TEST_BASELINE")), "v2 has no history argument")
    def test_followup_uses_user_cutoff_not_assistant_date(self):
        intent = interpret_time("Voor die kennisstand: welke aanvullende gegevens ontbreken?", history=[
            {"role": "user", "content": PUBLICATION},
            {"role": "assistant", "content": "De peildatum is 2025-12-31."}])
        self.assertEqual(intent["cutoff"], "2024-10-17")
        self.assertEqual(intent["inherited_from_user_turn"], 0)

    @unittest.skipIf(bool(os.environ.get("BRON_TEMPORAL_TEST_BASELINE")), "v2 has no history argument")
    def test_current_explicit_date_overrides_history(self):
        intent = interpret_time("Stand van kennis op 2025-01-01?", history=[{"role": "user", "content": PUBLICATION}])
        self.assertEqual(intent["cutoff"], "2025-01-01")

    @unittest.skipIf(bool(os.environ.get("BRON_TEMPORAL_TEST_BASELINE")), "v2 has no history argument")
    def test_ambiguous_prior_cutoffs_are_not_guessed(self):
        intent = interpret_time("Voor die kennisstand: wat ontbrak?", history=[
            {"role": "user", "content": "Wat was bekend op 2020-01-01 en op 2022-01-01?"}])
        self.assertTrue(intent["needs_clarification"])

    @unittest.skipIf(bool(os.environ.get("BRON_TEMPORAL_TEST_BASELINE")), "v2 has no history argument")
    def test_current_version_request_does_not_inherit_old_cutoff(self):
        intent = interpret_time("Voor de actuele bronverantwoording van die audit: herstel de zin.",
                                history=[{"role": "user", "content": PUBLICATION}])
        self.assertNotEqual(intent["mode"], "as_of")


if __name__ == "__main__":
    unittest.main()
