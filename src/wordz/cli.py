"""Command line entry point for Wordz."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from . import __version__
from .database import (
    connect,
    console_report,
    lookup_text,
    read_primary_selection,
)
from .paths import APP_NAME, db_path


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="wordz",
        description=(
            "Offline dictionary popup. With no arguments, looks up the currently "
            "highlighted text (PRIMARY selection) and shows a popup window."
        ),
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    parser.add_argument(
        "word",
        nargs="*",
        help="word or phrase to look up (default: currently highlighted text)",
    )
    parser.add_argument(
        "-p",
        "--print",
        dest="print_mode",
        action="store_true",
        help="print the definitions to standard output instead of opening a window",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="check the dictionary database and print statistics",
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=None,
        help="override the application data directory",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.data_dir is not None:
        os.environ["WORDZ_DATA_DIR"] = str(args.data_dir.expanduser())

    if args.check:
        path = db_path()
        if not path.exists():
            print(f"Database not found: {path}", file=sys.stderr)
            print("Run scripts/install.sh or build it with: python3 -m wordz.build_db", file=sys.stderr)
            return 1
        conn = connect(path)
        print(f"database: {path}")
        for row in conn.execute("SELECT key, value FROM meta ORDER BY key"):
            print(f"{row['key']}: {row['value']}")
        print("size: %.1f MB" % (path.stat().st_size / (1024 * 1024)))
        return 0

    text = " ".join(args.word).strip() if args.word else read_primary_selection()

    try:
        conn = connect()
    except FileNotFoundError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        print("Run scripts/install.sh, or build the database with:", file=sys.stderr)
        print("  PYTHONPATH=src python3 -m wordz.build_db", file=sys.stderr)
        return 1

    if args.print_mode:
        tokens, sections = lookup_text(conn, text)
        sys.stdout.write(console_report(tokens, sections))
        return 0

    try:
        from .ui import run_gui
    except ImportError as exc:
        print(f"Error: GTK4 / libadwaita Python bindings are required ({exc}).", file=sys.stderr)
        print("Install them with: sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1", file=sys.stderr)
        return 1

    return run_gui(text, conn)


if __name__ == "__main__":
    raise SystemExit(main())
