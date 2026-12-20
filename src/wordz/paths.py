"""Application identity and filesystem paths."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

APP_ID = "io.github.wordz.Wordz"
APP_NAME = "Wordz"
APP_SUMMARY = "Look up highlighted words in any app, offline"
APP_VERSION = "0.1.0"

SHORTCUT_BINDING = "<Control><Alt>w"
SHORTCUT_LABEL = "Ctrl+Alt+W"


def data_dir() -> Path:
    """Return the directory that holds the database and raw dictionary sources."""
    override = os.environ.get("WORDZ_DATA_DIR")
    if override:
        return Path(override).expanduser()
    xdg_data_home = os.environ.get("XDG_DATA_HOME")
    base = Path(xdg_data_home).expanduser() if xdg_data_home else Path.home() / ".local" / "share"
    return base / "wordz"


def db_path() -> Path:
    return data_dir() / "dictionary.sqlite"


def sources_dir() -> Path:
    return data_dir() / "sources"


def find_wl_paste() -> str | None:
    """Locate wl-paste even when ~/.local/bin is not in PATH (common with shortcuts)."""
    candidates = [
        shutil.which("wl-paste"),
        str(Path.home() / ".local" / "bin" / "wl-paste"),
        "/usr/bin/wl-paste",
        "/usr/local/bin/wl-paste",
    ]
    for candidate in candidates:
        if candidate and os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    return None
