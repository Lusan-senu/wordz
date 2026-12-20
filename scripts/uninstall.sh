#!/usr/bin/env bash
# Remove a per-user installation of Wordz.
set -euo pipefail

APP_ID="io.github.wordz.Wordz"
SHORTCUT_PATH="/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/custom-wordz/"
DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
APP_DIR="$DATA_HOME/wordz"
BIN_DIR="$HOME/.local/bin"

KEEP_DATA=0
for arg in "$@"; do
    case "$arg" in
        --keep-data) KEEP_DATA=1 ;;
        -h|--help)
            echo "Usage: scripts/uninstall.sh [--keep-data]"
            echo "  --keep-data   Keep $APP_DIR (dictionary database and sources)."
            exit 0
            ;;
        *) echo "Unknown option: $arg" >&2; exit 2 ;;
    esac
done

rm -f "$BIN_DIR/wordz"
rm -f "$DATA_HOME/applications/$APP_ID.desktop"
rm -f "$DATA_HOME/icons/hicolor/scalable/apps/$APP_ID.svg"
rm -f "$DATA_HOME/metainfo/$APP_ID.metainfo.xml"
if [ "$KEEP_DATA" = 0 ]; then
    rm -rf "$APP_DIR"
fi

if command -v gsettings >/dev/null 2>&1 \
    && gsettings list-schemas 2>/dev/null | grep -qx 'org.gnome.settings-daemon.plugins.media-keys'; then
    python3 - "$SHORTCUT_PATH" <<'PY' || true
import ast
import subprocess
import sys

path = sys.argv[1]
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
if isinstance(paths, list) and path in paths:
    paths = [p for p in paths if p != path]
    gs("set", schema, "custom-keybindings", str(paths))
sub = f"{schema}.custom-keybinding:{path}"
for key in ("name", "command", "binding"):
    subprocess.run(["gsettings", "reset", sub, key], capture_output=True, text=True, check=False)
PY
fi

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$DATA_HOME/applications" >/dev/null 2>&1 || true
fi

echo "Wordz uninstalled."
echo "Note: wl-paste/wl-copy in $BIN_DIR were left in place because other tools may use them."
