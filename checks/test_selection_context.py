"""Requested source labels survive bounded previews without invented context."""
import unittest

from backend.pipeline.selection_context import contextual_preview, preview_spans, requested_labels, SEPARATOR


class SelectionContextTests(unittest.TestCase):
    def test_dutch_question_finds_original_english_note_in_long_chunk(self):
        text = "General discussion about religious participation.\n" * 100
        note = "Note\n1 Representatives of the following organisations were consulted: councils and government bodies.\n"
        text += note
        preview = contextual_preview(text, ["Wat verduidelijkt noot 1 over de gesprekspartners?"], 600)
        self.assertIn(note.strip(), preview)
        self.assertLessEqual(len(preview), 600)

    def test_numbered_label_does_not_match_prefix_of_another_number(self):
        text = "background\n" * 100 + "Table 1.2\nwrong row\n" + "background\n" * 100 + "Table 1\nrequested row\n"
        preview = contextual_preview(text, ["Toon tabel 1"], 300)
        self.assertIn("requested row", preview)
        self.assertNotIn("wrong row", preview)

    def test_every_window_is_original_bounded_and_nonoverlapping(self):
        text = ("population and period\n" * 40 + "Tabel 2.1\nEenheid: procent\nGroep A 25\n" + "more observations\n" * 50)
        for limit in [1, 30, 160, 600, 1800, 10000]:
            spans = preview_spans(text, ["tabel 2.1 populatie"], limit)
            preview = contextual_preview(text, ["tabel 2.1 populatie"], limit)
            self.assertEqual(preview, SEPARATOR.join(text[a:b] for a, b in spans))
            self.assertLessEqual(len(preview), limit)
            self.assertTrue(all(0 <= a < b <= len(text) for a,b in spans))
            self.assertTrue(all(b < c for (_,b),(c,_) in zip(spans,spans[1:])))

    def test_empty_and_short_sources_are_unchanged(self):
        self.assertEqual(contextual_preview("", ["noot 1"]), "")
        text = "Table 1\nMissing values are unknown."
        self.assertEqual(contextual_preview(text, ["tabel 1"]), text)
        self.assertEqual(requested_labels(["Noot 1 en tabel 3.2", "Note 1"]), [("note", "1"), ("table", "3.2")])
