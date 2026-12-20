"""Unit tests for text normalization and definition formatting."""

import unittest

from wordz.database import (
    candidate_keys,
    clean_gcide,
    clean_token,
    clean_wordnet,
    normalize_text,
)


class TextCleaningTests(unittest.TestCase):
    def test_normalize_text(self):
        self.assertEqual(normalize_text("  hello\u200b\n  world  "), "hello world")
        self.assertEqual(normalize_text(""), "")

    def test_clean_token_strips_punctuation(self):
        self.assertEqual(clean_token("  “Dune.”  "), "Dune")
        self.assertEqual(clean_token("(serendipity)"), "serendipity")
        self.assertEqual(clean_token("well-known"), "well-known")
        self.assertEqual(clean_token("don't"), "don't")
        self.assertEqual(clean_token("..."), "")

    def test_clean_wordnet_formats_senses_and_marks(self):
        raw = """    n 1: a ridge of sand created by the wind; found in deserts or
         near lakes and oceans [syn: {dune}, {sand dune}]
    2: a second sense
       [ant: {first sense}]
    v 1: to act
       [also: {acting}]"""
        cleaned = clean_wordnet(raw)
        lines = cleaned.splitlines()
        self.assertEqual(len(lines), 3)
        self.assertIn("Noun 1: a ridge of sand", lines[0])
        self.assertIn("(synonyms: dune, sand dune)", lines[0])
        self.assertTrue(lines[1].startswith("Noun 2: a second sense"))
        self.assertIn("(antonyms: first sense)", lines[1])
        self.assertTrue(lines[2].startswith("Verb 1: to act"))
        self.assertIn("(see also: acting)", lines[2])
        self.assertNotIn("{", cleaned)
        self.assertNotIn("[syn:", cleaned)

    def test_clean_gcide_reflows_and_drops_citations(self):
        raw = """
 Dune \\Dune\\ (d[=u]n), n. [The same word as down: cf. D. duin.
   See {Down} a bank of sand.]
   A low hill of drifting sand usually formed on the coats, but
   often carried far inland by the prevailing winds.
   [1913 Webster]

         Three great rivers had deposited their slime for ages.
         --Motley.
   [1913 Webster]
"""
        cleaned = clean_gcide(raw)
        paragraphs = cleaned.split("\n\n")
        self.assertEqual(len(paragraphs), 2)
        self.assertIn("Dune \\Dune\\ (d[=u]n), n.", paragraphs[0])
        self.assertIn("See Down a bank of sand.", paragraphs[0])
        self.assertNotIn("1913 Webster", cleaned)
        self.assertNotIn("{", cleaned)
        self.assertNotIn("  ", cleaned)

    def test_candidate_keys_cover_common_inflections(self):
        self.assertIn("house", candidate_keys("houses"))
        self.assertIn("study", candidate_keys("studies"))
        self.assertIn("box", candidate_keys("boxes"))
        self.assertIn("carry", candidate_keys("carried"))
        self.assertIn("run", candidate_keys("running"))
        self.assertIn("house", candidate_keys("house's"))
        self.assertEqual(candidate_keys("dune")[0], "dune")


if __name__ == "__main__":
    unittest.main()
