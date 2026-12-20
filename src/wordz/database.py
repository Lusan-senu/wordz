"""Database access, word normalization, definition cleaning and fuzzy suggestions."""

from __future__ import annotations

import difflib
import os
import re
import sqlite3
import subprocess
import unicodedata
import zlib
from dataclasses import dataclass, field
from pathlib import Path

from .paths import find_wl_paste

SOURCE_WORDNET = "WordNet"
SOURCE_GCIDE = "GCIDE"
SOURCE_ORDER = (SOURCE_WORDNET, SOURCE_GCIDE)
MAX_WORDS = 4
MAX_ENTRIES_PER_SOURCE = 4

PUNCT_EDGE = " \t\r\n.,;:!?\"'“”‘’()[]{}<>«»…"
ZERO_WIDTH_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060\ufeff\u00ad]")

_WORD_CACHE: dict[str, dict[str, str]] = {}


@dataclass(frozen=True)
class Entry:
    source: str
    text: str


@dataclass
class Section:
    token: str
    matched: str | None = None
    entries: list[Entry] = field(default_factory=list)
    suggestions: list[str] = field(default_factory=list)

    @property
    def has_results(self) -> bool:
        return bool(self.entries)

    def by_source(self, source: str) -> list[Entry]:
        return [entry for entry in self.entries if entry.source == source]


# ---------------------------------------------------------------------------
# Text cleaning helpers


def normalize_text(text: str) -> str:
    """Normalize selection text: NFC, strip zero-width chars and collapse spaces."""
    text = unicodedata.normalize("NFC", text or "")
    text = ZERO_WIDTH_RE.sub("", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def clean_token(token: str) -> str:
    token = normalize_text(token).strip(PUNCT_EDGE)
    # Remove punctuation/symbols hugging the word (quotes, brackets, etc.).
    token = re.sub(r"^[^\w]+|[^\w]+$", "", token, flags=re.UNICODE)
    return token


_WORDNET_LABELS = {
    "syn": "synonyms",
    "ant": "antonyms",
    "also": "see also",
    "see also": "see also",
    "same as": "same as",
    "derived from": "derived from",
    "participle": "participle",
    "pertains to": "pertains to",
}
_WORDNET_BRACKET_RE = re.compile(r"\[([A-Za-z][A-Za-z .-]*):\s*([^\]]*)\]")
_WORDNET_SENSE_RE = re.compile(r"^\s*(?:(n|v|adj|adv|adj\.|adv\.)\s+)?(\d+):\s*(.*)$")
_POS_NAMES = {
    "n": "Noun",
    "v": "Verb",
    "adj": "Adjective",
    "adj.": "Adjective",
    "adv": "Adverb",
    "adv.": "Adverb",
}
_GCIDE_CITATION_RE = re.compile(r"^\[(?:1913 )?Webster[^\]]*\]$")
_GCIDE_INLINE_CITATION_RE = re.compile(r"\s*\[(?:1913 )?Webster[^\]]*\]")


def clean_wordnet(body: str) -> str:
    """Turn a raw WordNet article into tidy, readable paragraphs.

    Raw examples:
        n 1: a ridge of sand ... [syn: {dune}, {sand dune}]
    Cleaned:
        Noun 1: a ridge of sand ... (synonyms: dune, sand dune)
    """
    text = body.strip()
    text = text.replace("{", "").replace("}", "")

    def bracket_repl(match: re.Match[str]) -> str:
        raw_label = match.group(1).strip().lower()
        label = _WORDNET_LABELS.get(raw_label, raw_label)
        content = match.group(2).strip()
        return f"({label}: {content})" if content else ""

    text = _WORDNET_BRACKET_RE.sub(bracket_repl, text)

    senses: list[str] = []
    preamble: list[str] = []
    current_pos: str | None = None
    current_prefix = ""
    current_text = ""

    def flush() -> None:
        nonlocal current_prefix, current_text
        if current_prefix or current_text:
            joined = re.sub(r"\s+", " ", current_text).strip()
            if joined:
                senses.append(f"{current_prefix}{joined}".strip())
            current_prefix = ""
            current_text = ""

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        match = _WORDNET_SENSE_RE.match(raw_line)
        if match:
            flush()
            pos, number, rest = match.groups()
            if pos:
                current_pos = _POS_NAMES.get(pos, pos.title())
            pos_label = current_pos or ""
            current_prefix = f"{pos_label} {number}: " if pos_label else f"{number}: "
            current_text = rest
        elif current_prefix or senses:
            current_text = f"{current_text} {line}".strip()
        else:
            preamble.append(line)
    flush()

    paragraphs: list[str] = []
    if preamble:
        paragraphs.append(re.sub(r"\s+", " ", " ".join(preamble)).strip())
    paragraphs.extend(senses)
    if not paragraphs:
        paragraphs.append(re.sub(r"\s+", " ", text).strip())
    return "\n".join(p for p in paragraphs if p)


def clean_gcide(body: str) -> str:
    """Re-flow GCIDE's fixed-width text and remove noisy markers."""
    raw_lines = body.replace("{", "").replace("}", "").splitlines()
    paragraphs: list[str] = []
    current: list[str] = []

    def flush() -> None:
        if current:
            paragraph = re.sub(r"\s+", " ", " ".join(current)).strip()
            paragraph = _GCIDE_INLINE_CITATION_RE.sub("", paragraph).strip()
            if paragraph:
                paragraphs.append(paragraph)
            current.clear()

    for raw_line in raw_lines:
        line = raw_line.strip()
        if not line:
            flush()
            continue
        if _GCIDE_CITATION_RE.match(line):
            # Keep a paragraph boundary at citations, but drop the marker itself.
            flush()
            continue
        current.append(line)
    flush()
    return "\n\n".join(paragraphs)


def clean_definition(source: str, body: str) -> str:
    if source == SOURCE_WORDNET:
        return clean_wordnet(body)
    if source == SOURCE_GCIDE:
        return clean_gcide(body)
    return body.strip()


# ---------------------------------------------------------------------------
# Clipboard, database and lookup


def read_primary_selection() -> str:
    """Read the Wayland PRIMARY selection (what is highlighted in Evince)."""
    wl_paste = find_wl_paste()
    if wl_paste:
        try:
            proc = subprocess.run(
                [wl_paste, "-p", "-n"],
                capture_output=True,
                timeout=2,
                check=False,
            )
            if proc.returncode == 0:
                return proc.stdout.decode("utf-8", "replace").strip()
        except Exception:
            pass
    # X11 / XWayland fallbacks
    for command in (["xclip", "-o", "-selection", "primary"], ["xsel", "--primary", "--output"]):
        try:
            proc = subprocess.run(command, capture_output=True, timeout=2, check=False)
            if proc.returncode == 0:
                return proc.stdout.decode("utf-8", "replace").strip()
        except Exception:
            continue
    return ""


def connect(path: Path | None = None) -> sqlite3.Connection:
    from .paths import db_path

    target = path or db_path()
    if not target.exists():
        raise FileNotFoundError(f"Dictionary database not found: {target}")
    conn = sqlite3.connect(f"{target.resolve().as_uri()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def candidate_keys(token: str) -> list[str]:
    """Return the exact lookup key first, then simple inflection fallbacks."""
    base = normalize_text(token).casefold()
    keys: list[str] = []

    def add(key: str) -> None:
        key = key.strip().strip("'’-")
        if key and key not in keys:
            keys.append(key)

    add(base)
    if base.endswith("'s") or base.endswith("’s"):
        add(base[:-2])
    if base.endswith("s'"):
        add(base[:-1])
    # Plurals and third-person forms
    if base.endswith("ies") and len(base) > 4:
        add(base[:-3] + "y")
    if base.endswith("es") and len(base) > 3:
        add(base[:-1])
        add(base[:-2])
    if base.endswith("s") and not base.endswith("ss") and len(base) > 2:
        add(base[:-1])
    # Past tense
    if base.endswith("ied") and len(base) > 4:
        add(base[:-3] + "y")
    if base.endswith("ed") and len(base) > 3:
        stem = base[:-2]
        add(stem)
        add(stem + "e")
        if len(stem) >= 2 and stem[-1] == stem[-2]:
            add(stem[:-1])
    # Present participle
    if base.endswith("ing") and len(base) > 4:
        stem = base[:-3]
        add(stem)
        add(stem + "e")
        if len(stem) >= 2 and stem[-1] == stem[-2]:
            add(stem[:-1])
    # Adverbs and comparatives
    if base.endswith("ily") and len(base) > 4:
        add(base[:-3] + "y")
    if base.endswith("ly") and len(base) > 3:
        add(base[:-2])
    if base.endswith("ier") and len(base) > 4:
        add(base[:-3] + "y")
    if base.endswith("iest") and len(base) > 5:
        add(base[:-4] + "y")
    return keys


def fetch_entries(conn: sqlite3.Connection, key: str) -> tuple[str | None, list[Entry]]:
    rows = conn.execute(
        """SELECT e.word, e.source, b.body FROM entries e
           JOIN bodies b ON b.id = e.body_id
           WHERE e.word_key = ? AND e.source IN ('WordNet', 'GCIDE')
           ORDER BY e.pos, e.id""",
        (key,),
    ).fetchall()
    if not rows:
        return None, []

    grouped: dict[str, list[str]] = {}
    matched = rows[0]["word"]
    for row in rows:
        body = zlib.decompress(row["body"]).decode("utf-8", "replace")
        grouped.setdefault(row["source"], []).append(body)

    entries: list[Entry] = []
    for source in SOURCE_ORDER:
        for body in grouped.get(source, [])[:MAX_ENTRIES_PER_SOURCE]:
            cleaned = clean_definition(source, body)
            if cleaned:
                entries.append(Entry(source=source, text=cleaned))
    return matched, entries


def _preferred_words(conn: sqlite3.Connection) -> dict[str, str]:
    """Map casefolded word keys to a preferred display spelling."""
    db_file = ""
    row = conn.execute("PRAGMA database_list").fetchone()
    if row is not None:
        db_file = row["file"] or ""
    cache_key = db_file or "default"
    cached = _WORD_CACHE.get(cache_key)
    if cached is not None:
        return cached

    rows = conn.execute("SELECT DISTINCT word_key, word FROM entries").fetchall()
    preferred: dict[str, str] = {}
    for row in rows:
        key, word = row["word_key"], row["word"]
        current = preferred.get(key)
        if current is None or (word.islower() and not current.islower()):
            preferred[key] = word
    _WORD_CACHE[cache_key] = preferred
    return preferred


def closest_words(conn: sqlite3.Connection, token: str, limit: int = 6) -> list[str]:
    """Return a few friendly spelling suggestions for a word with no entry."""
    key = clean_token(token).casefold()
    if not key:
        return []
    preferred = _preferred_words(conn)
    if not preferred:
        return []

    # difflib's raw ratio favours longer words, so pull a wider pool and re-rank
    # it by similarity, length closeness and a shared prefix.
    pool = set(difflib.get_close_matches(key, preferred.keys(), n=120, cutoff=0.6))
    prefix = key[: max(1, min(len(key), 2))]
    for candidate in preferred:
        if candidate.startswith(prefix) and abs(len(candidate) - len(key)) <= 3:
            pool.add(candidate)

    matcher = difflib.SequenceMatcher()
    matcher.set_seq2(key)
    ranked: list[tuple[float, int, str]] = []
    for candidate in pool:
        matcher.set_seq1(candidate)
        score = matcher.ratio() - 0.05 * abs(len(candidate) - len(key))
        if candidate.startswith(key[:2]):
            score += 0.06
        if candidate.startswith(key):
            score += 0.06
        if candidate[0] != key[0]:
            score -= 0.05
        ranked.append((-score, len(candidate), candidate))
    ranked.sort()

    results: list[str] = []
    seen_display: set[str] = set()
    for _score, _length, candidate in ranked:
        display = preferred[candidate]
        if display.casefold() in seen_display:
            continue
        seen_display.add(display.casefold())
        results.append(display)
        if len(results) >= limit:
            break
    return results


def lookup_text(conn: sqlite3.Connection, text: str) -> tuple[list[str], list[Section]]:
    """Look up selected text and return (requested tokens, result sections)."""
    text = normalize_text(text).strip(PUNCT_EDGE)
    if not text:
        return [], []

    # First try the whole selection as a phrase (dictionaries contain phrases).
    phrase = clean_token(text)
    if phrase:
        matched, entries = fetch_entries(conn, phrase.casefold())
        if entries:
            token = text.strip(PUNCT_EDGE)
            return [token], [Section(token=token, matched=matched, entries=entries)]

    raw_tokens = text.split(" ")
    tokens = raw_tokens[:MAX_WORDS]
    sections: list[Section] = []
    seen: set[str] = set()

    for raw in tokens:
        token = clean_token(raw)
        if not token or token.casefold() in seen:
            continue
        seen.add(token.casefold())

        matched: str | None = None
        entries: list[Entry] = []
        for key in candidate_keys(token):
            matched, entries = fetch_entries(conn, key)
            if entries:
                break

        suggestions = [] if entries else closest_words(conn, token)
        sections.append(
            Section(
                token=token,
                matched=matched if entries else None,
                entries=entries,
                suggestions=suggestions,
            )
        )
    return tokens, sections


def console_report(tokens: list[str], sections: list[Section]) -> str:
    """Format lookup results as plain text for --print."""
    out: list[str] = []
    for section in sections:
        if section.entries:
            title = section.matched or section.token
            if title.casefold() != section.token.casefold():
                out.append(f"== {section.token} -> {title} ==")
            else:
                out.append(f"== {section.token} ==")
            for entry in section.entries:
                label = "WordNet" if entry.source == SOURCE_WORDNET else "GCIDE / Webster's 1913"
                out.append(f"[{label}]")
                out.append(entry.text)
                out.append("")
        else:
            message = f"No definition found for '{section.token}'."
            if section.suggestions:
                message += " Did you mean: " + ", ".join(section.suggestions)
            out.append(message)
            out.append("")
    if not out:
        out.append("No word selected.")
    return "\n".join(out).rstrip() + "\n"
