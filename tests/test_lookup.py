"""Tests for database lookups using a small synthetic dictionary."""

import sqlite3
import tempfile
import unittest
import zlib
from pathlib import Path

import wordz.database as db


def make_database(path: Path) -> None:
    conn = sqlite3.connect(path)
    cur = conn.cursor()
    cur.execute("CREATE TABLE bodies (id INTEGER PRIMARY KEY, body BLOB NOT NULL)")
    cur.execute(
        """CREATE TABLE entries (
               id INTEGER PRIMARY KEY,
               word_key TEXT NOT NULL,
               word TEXT NOT NULL,
               source TEXT NOT NULL,
               pos INTEGER NOT NULL,
               body_id INTEGER NOT NULL
           )"""
    )
    cur.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")

    bodies: dict[tuple[str, str], int] = {}

    def add_entry(key: str, word: str, source: str, pos: int, body: str) -> None:
        body_key = (source, body)
        if body_key not in bodies:
            bodies[body_key] = len(bodies) + 1
            cur.execute(
                "INSERT INTO bodies (id, body) VALUES (?, ?)",
                (bodies[body_key], zlib.compress(body.encode("utf-8"))),
            )
        cur.execute(
            "INSERT INTO entries (word_key, word, source, pos, body_id) VALUES (?, ?, ?, ?, ?)",
            (key, word, source, pos, bodies[body_key]),
        )

    add_entry(
        "dune",
        "dune",
        "WordNet",
        0,
        "    n 1: a ridge of sand created by the wind [syn: {dune}, {sand dune}]",
    )
    add_entry(
        "dune",
        "Dune",
        "GCIDE",
        1,
        " Dune \\Dune\\, n. A low hill of drifting sand.\n   [1913 Webster]",
    )
    add_entry(
        "house",
        "house",
        "WordNet",
        0,
        "    n 1: a dwelling that serves as living quarters\n    v 1: contain or cover",
    )
    add_entry(
        "house",
        "House",
        "GCIDE",
        1,
        " House \\House\\, n. A building for human habitation.\n   [1913 Webster]",
    )
    add_entry("dusk", "dusk", "WordNet", 0, "    n 1: the time of day immediately following sunset")
    add_entry("due", "due", "WordNet", 0, "    adj 1: owed and payable immediately")
    add_entry("sand dune", "sand dune", "WordNet", 0, "    n 1: a ridge of sand")
    add_entry("run", "run", "WordNet", 0, "    v 1: move fast by using one's feet")
    conn.commit()
    conn.close()


class LookupTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "test.sqlite"
        make_database(self.db_path)
        self.conn = db.connect(self.db_path)

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def test_exact_lookup_cleans_and_orders_sources(self):
        matched, entries = db.fetch_entries(self.conn, "dune")
        self.assertEqual(matched, "dune")
        self.assertEqual([entry.source for entry in entries], ["WordNet", "GCIDE"])
        self.assertIn("Noun 1: a ridge of sand", entries[0].text)
        self.assertIn("(synonyms: dune, sand dune)", entries[0].text)
        self.assertIn("A low hill of drifting sand.", entries[1].text)
        self.assertNotIn("1913 Webster", entries[1].text)

    def test_lookup_text_single_word(self):
        tokens, sections = db.lookup_text(self.conn, "  “Dune.”  ")
        self.assertEqual(tokens, ["Dune"])
        self.assertEqual(len(sections), 1)
        self.assertTrue(sections[0].has_results)
        self.assertEqual(sections[0].matched, "dune")
        self.assertEqual(len(sections[0].entries), 2)

    def test_inflection_fallback(self):
        tokens, sections = db.lookup_text(self.conn, "houses")
        self.assertEqual(tokens, ["houses"])
        section = sections[0]
        self.assertTrue(section.has_results)
        self.assertEqual(section.matched, "house")
        self.assertEqual(section.token, "houses")

    def test_phrase_lookup(self):
        tokens, sections = db.lookup_text(self.conn, "sand dune")
        self.assertEqual(tokens, ["sand dune"])
        self.assertEqual(len(sections), 1)
        self.assertTrue(sections[0].has_results)
        self.assertIn("a ridge of sand", sections[0].entries[0].text)

    def test_multi_word_selection(self):
        tokens, sections = db.lookup_text(self.conn, "house dune")
        self.assertEqual(tokens, ["house", "dune"])
        self.assertEqual([section.matched for section in sections], ["house", "dune"])

    def test_unknown_word_returns_suggestions(self):
        tokens, sections = db.lookup_text(self.conn, "dume")
        self.assertEqual(tokens, ["dume"])
        section = sections[0]
        self.assertFalse(section.has_results)
        self.assertTrue(section.suggestions)
        self.assertLessEqual(len(section.suggestions), 6)
        # Suggestions should be related words from the dictionary.
        self.assertTrue({"dune", "dusk", "due"} & {s.casefold() for s in section.suggestions})

    def test_console_report(self):
        tokens, sections = db.lookup_text(self.conn, "dune")
        report = db.console_report(tokens, sections)
        self.assertIn("== dune ==", report)
        self.assertIn("[WordNet]", report)
        self.assertIn("[GCIDE / Webster's 1913]", report)

        tokens, sections = db.lookup_text(self.conn, "zzzz")
        report = db.console_report(tokens, sections)
        self.assertIn("No definition found for 'zzzz'.", report)

    def test_empty_query(self):
        self.assertEqual(db.lookup_text(self.conn, "   "), ([], []))


if __name__ == "__main__":
    unittest.main()
