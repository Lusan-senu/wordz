#!/usr/bin/env bash
# Install Wordz for the current user (no root required).
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APP_ID="io.github.wordz.Wordz"
APP_NAME="Wordz"
DEVELOPER_ID="${APP_ID%.*}"
BINDING="<Control><Alt>w"
SHORTCUT_PATH="/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/custom-wordz/"

DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
APP_DIR="$DATA_HOME/wordz"
APP_SRC="$APP_DIR/src"
BIN_DIR="$HOME/.local/bin"
LAUNCHER="$BIN_DIR/wordz"
ICON_DIR="$DATA_HOME/icons/hicolor/scalable/apps"
APPS_DIR="$DATA_HOME/applications"
METAINFO_DIR="$DATA_HOME/metainfo"

REBUILD=0
REGISTER_SHORTCUT=1

usage() {
    cat <<'EOF'
Usage: scripts/install.sh [options]

Options:
  --rebuild         Rebuild the dictionary database from the source files.
  --no-shortcut     Do not register the GNOME keyboard shortcut (Ctrl+Alt+W).
  -h, --help        Show this help.

The installer copies the app into ~/.local/share/wordz, downloads the
GCIDE and WordNet dictionaries if needed, builds the local database, installs
the launcher, desktop entry and icon, and registers the shortcut when GSettings
is available.
EOF
}

for arg in "$@"; do
    case "$arg" in
        --rebuild) REBUILD=1 ;;
        --no-shortcut) REGISTER_SHORTCUT=0 ;;
        -h|--help) usage; exit 0 ;;
        *) echo "Unknown option: $arg" >&2; usage >&2; exit 2 ;;
    esac
done

for tool in python3 gsettings cp mkdir; do
    if ! command -v "$tool" >/dev/null 2>&1; then
        echo "Error: required tool '$tool' was not found." >&2
        exit 1
    fi
done

PYTHON_BIN="$(command -v python3)"

if ! "$PYTHON_BIN" - <<'PY'
import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Gtk, Adw  # noqa: F401
PY
then
    echo "Error: GTK4 and libadwaita Python bindings are required." >&2
    echo "On Debian/Ubuntu/Zorin: sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1" >&2
    exit 1
fi

echo "Installing $APP_NAME into $APP_DIR ..."
mkdir -p "$APP_DIR" "$APP_SRC" "$BIN_DIR" "$ICON_DIR" "$APPS_DIR" "$METAINFO_DIR"
rm -rf "$APP_SRC/wordz"
cp -a "$REPO_DIR/src/wordz" "$APP_SRC/"
find "$APP_SRC" -type d -name __pycache__ -prune -exec rm -rf {} +

# Dictionary sources and database.
SOURCES="$APP_DIR/sources"
if [ ! -f "$SOURCES/gcide/gcide.index" ] || [ ! -f "$SOURCES/gcide/gcide.dict.dz" ] \
    || [ ! -f "$SOURCES/wordnet/wn.index" ] || [ ! -f "$SOURCES/wordnet/wn.dict.dz" ]; then
    bash "$REPO_DIR/scripts/fetch-dictionaries.sh" "$SOURCES"
fi

NEED_BUILD=$REBUILD
if [ "$NEED_BUILD" = 0 ]; then
    if [ ! -f "$APP_DIR/dictionary.sqlite" ]; then
        NEED_BUILD=1
    elif [ "$REPO_DIR/src/wordz/build_db.py" -nt "$APP_DIR/dictionary.sqlite" ]; then
        NEED_BUILD=1
    fi
fi
if [ "$NEED_BUILD" = 1 ]; then
    echo "Building dictionary database ..."
    PYTHONPATH="$APP_SRC" "$PYTHON_BIN" -m wordz.build_db --data-dir "$APP_DIR"
else
    echo "Using existing dictionary database: $APP_DIR/dictionary.sqlite"
fi

# Ensure wl-paste is available for reading the Wayland PRIMARY selection.
if ! command -v wl-paste >/dev/null 2>&1 && [ ! -x "$BIN_DIR/wl-paste" ]; then
    if command -v apt-get >/dev/null 2>&1 && command -v dpkg-deb >/dev/null 2>&1; then
        echo "Installing wl-clipboard helper into $BIN_DIR ..."
        TMP_WL="$(mktemp -d)"
        if (cd "$TMP_WL" && apt-get download wl-clipboard >/dev/null 2>&1) \
            && dpkg-deb -x "$TMP_WL"/wl-clipboard_*.deb "$TMP_WL/root" \
            && [ -x "$TMP_WL/root/usr/bin/wl-paste" ]; then
            install -m 755 "$TMP_WL/root/usr/bin/wl-paste" "$TMP_WL/root/usr/bin/wl-copy" "$BIN_DIR/"
        else
            echo "Warning: wl-paste is missing. Install 'wl-clipboard' so the shortcut can read highlighted text." >&2
        fi
        rm -rf "$TMP_WL"
    else
        echo "Warning: wl-paste is missing. Install 'wl-clipboard' so the shortcut can read highlighted text." >&2
    fi
fi

# Launcher.
cat > "$LAUNCHER" <<EOF
#!/bin/sh
export PYTHONPATH="$APP_SRC\${PYTHONPATH:+:\$PYTHONPATH}"
exec "$PYTHON_BIN" -m wordz "\$@"
EOF
chmod 755 "$LAUNCHER"

# Icon, desktop entry and AppStream metadata.
cp "$REPO_DIR/data/icons/hicolor/scalable/apps/$APP_ID.svg" "$ICON_DIR/$APP_ID.svg"
sed -e "s|@EXEC@|$LAUNCHER|g" -e "s|@APP_ID@|$APP_ID|g" \
    "$REPO_DIR/data/wordz.desktop.in" > "$APPS_DIR/$APP_ID.desktop"
chmod 644 "$APPS_DIR/$APP_ID.desktop"
if [ -f "$REPO_DIR/data/wordz.metainfo.xml" ]; then
    sed -e "s|@APP_ID@|$APP_ID|g" -e "s|@DEVELOPER_ID@|$DEVELOPER_ID|g" \
        "$REPO_DIR/data/wordz.metainfo.xml" > "$METAINFO_DIR/$APP_ID.metainfo.xml"
    chmod 644 "$METAINFO_DIR/$APP_ID.metainfo.xml"
fi
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$APPS_DIR" >/dev/null 2>&1 || true
fi

# GNOME custom shortcut (registered through GSettings, no root needed).
if [ "$REGISTER_SHORTCUT" = 1 ] && command -v gsettings >/dev/null 2>&1 \
    && gsettings list-schemas 2>/dev/null | grep -qx 'org.gnome.settings-daemon.plugins.media-keys'; then
    "$PYTHON_BIN" - "$SHORTCUT_PATH" "$LAUNCHER" "$BINDING" <<'PY'
import ast
import subprocess
import sys

path, command, binding = sys.argv[1:4]
schema = "org.gnome.settings-daemon.plugins.media-keys"

def gs(*args):
    return subprocess.run(["gsettings", *args], capture_output=True, text=True, check=True).stdout.strip()

raw = gs("get", schema, "custom-keybindings")
if raw.startswith("@"):
    raw = raw.split(" ", 1)[1] if " " in raw else "[]"
try:
    paths = ast.literal_eval(raw)
except Exception:
    paths = []
if not isinstance(paths, list):
    paths = []
if path not in paths:
    paths.append(path)
    gs("set", schema, "custom-keybindings", str(paths))

sub = f"{schema}.custom-keybinding:{path}"
gs("set", sub, "name", "Look up word")
gs("set", sub, "command", command)
gs("set", sub, "binding", binding)
PY
    echo "Registered GNOME shortcut: Ctrl+Alt+W (Settings -> Keyboard -> Custom Shortcuts)"
fi

echo
echo "$APP_NAME installed."
echo "  Highlight a word in any app and press Ctrl+Alt+W"
echo "  Or open \"Wordz\" from the app grid, or run: $LAUNCHER"
