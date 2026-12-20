"""Build the offline dictionary database from dictd-format GCIDE and WordNet.

Sources live under <data-dir>/sources/:
  gcide/gcide.index + gcide/gcide.dict.dz
  wordnet/wn.index + wordnet/wn.dict.dz

The dictd index is tab separated: headword, base64(offset), base64(length).
Offsets refer to the uncompressed .dict file; dictzip (.dict.dz) is
gzip-compatible, so gzip.decompress() gives the full text.

GCIDE's index points many headwords at the same article, so article bodies are
stored once (zlib-compressed) in `bodies`; `entries` maps headwords to them.
"""

from __future__ import annotations

import argparse
import gzip
import os
import sqlite3
import sys
import unicodedata
import zlib
from pathlib import Path

from .paths import data_dir as default_data_dir, sources_dir as default_sources_dir

B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"


def decode_offset(text: str) -> int:
    value = 0
    for ch in text:
        value = value * 64 + B64.index(ch)
    return value


def word_key(word: str) -> str:
    return unicodedata.normalize("NFC", word).strip().casefold()


def load_source(
    name: str,
    index_path: Path,
    dict_path: Path,
    source_label: str,
    pos: int,
) -> list[tuple[str, str, str, int, str]]:
    print(f"Loading {name} ...", flush=True)
    with gzip.open(dict_path, "rb") as fh:
        data = fh.read()
    rows: list[tuple[str, str, str, int, str]] = []
    skipped = 0
    with index_path.open("r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            line = line.rstrip("\n")
            if not line:
                continue
            parts = line.split("\t")
            if len(parts) < 3:
                skipped += 1
                continue
            headword = parts[0].strip()
            if not headword or headword.startswith("00-"):
                skipped += 1
                continue
            try:
                offset = decode_offset(parts[1])
                length = decode_offset(parts[2])
            except ValueError:
                skipped += 1
                continue
            if offset >= len(data) or length <= 0:
                skipped += 1
                continue
            body = data[offset : min(offset + length, len(data))].decode("utf-8", "replace").strip()
            if not body:
                continue
            first, _, rest = body.partition("\n")
            # WordNet repeats the headword as its own first line.
            if first.strip().casefold() == headword.casefold() and rest.strip():
                body = rest.strip()
            rows.append((word_key(headword), headword, source_label, pos, body))
    print(f"  {len(rows)} entries ({skipped} skipped)", flush=True)
    return rows


def build_database(sources: Path, db_path: Path) -> None:
    gcide = sources / "gcide"
    wordnet = sources / "wordnet"
    required = [
        gcide / "gcide.index",
        gcide / "gcide.dict.dz",
        wordnet / "wn.index",
        wordnet / "wn.dict.dz",
    ]
    missing = [str(path) for path in required if not path.exists()]
    if missing:
        raise FileNotFoundError(
            "Missing dictionary source files:\n  " + "\n  ".join(missing)
        )

    db_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = db_path.with_name(db_path.name + ".building")
    if tmp_path.exists():
        tmp_path.unlink()

    conn = sqlite3.connect(tmp_path)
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

    all_rows: list[tuple[str, str, str, int, str]] = []
    all_rows += load_source("WordNet 3.0", wordnet / "wn.index", wordnet / "wn.dict.dz", "WordNet", 0)
    all_rows += load_source("GCIDE 0.48.5", gcide / "gcide.index", gcide / "gcide.dict.dz", "GCIDE", 1)

    print("Compressing and deduplicating articles ...", flush=True)
    body_ids: dict[tuple[str, str], int] = {}
    entries: list[tuple[str, str, str, int, int]] = []
    for key, word, source, pos, body in all_rows:
        body_key = (source, body)
        body_id = body_ids.get(body_key)
        if body_id is None:
            body_id = len(body_ids) + 1
            body_ids[body_key] = body_id
            cur.execute(
                "INSERT INTO bodies (id, body) VALUES (?, ?)",
                (body_id, zlib.compress(body.encode("utf-8"), 9)),
            )
        entries.append((key, word, source, pos, body_id))

    cur.executemany(
        "INSERT INTO entries (word_key, word, source, pos, body_id) VALUES (?, ?, ?, ?, ?)",
        entries,
    )
    cur.executemany(
        "INSERT INTO meta (key, value) VALUES (?, ?)",
        [
            ("source", "GCIDE 0.48.5 and WordNet 3.0 (dictd format)"),
            ("entries", str(len(entries))),
            ("articles", str(len(body_ids))),
            (
                "unique_words",
                str(cur.execute("SELECT COUNT(DISTINCT word_key) FROM entries").fetchone()[0]),
            ),
        ],
    )
    print("Building index ...", flush=True)
    cur.execute("CREATE INDEX idx_entries_word_key ON entries(word_key)")
    conn.commit()
    cur.execute("VACUUM")
    cur.execute("ANALYZE")
    conn.commit()
    conn.close()

    os.replace(tmp_path, db_path)
    size_mb = db_path.stat().st_size / (1024 * 1024)
    print(
        f"Done: {db_path} ({size_mb:.1f} MB, {len(entries)} entries, "
        f"{len(body_ids)} unique articles)",
        flush=True,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the Wordz dictionary database.")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=default_data_dir(),
        help="Application data directory (default: %(default)s)",
    )
    parser.add_argument(
        "--sources-dir",
        type=Path,
        default=None,
        help="Directory with gcide/ and wordnet/ sources (default: <data-dir>/sources)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Database path (default: <data-dir>/dictionary.sqlite)",
    )
    args = parser.parse_args(argv)
    sources = args.sources_dir or (args.data_dir / "sources")
    output = args.output or (args.data_dir / "dictionary.sqlite")
    try:
        build_database(sources, output)
    except FileNotFoundError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
