#!/usr/bin/env bash
# Fetch the raw dictd-format sources for WordNet and GCIDE into DEST.
# No root privileges are needed: system files are used when present, otherwise
# the dict-gcide and dict-wn .deb packages are downloaded with apt-get and
# extracted into a temporary directory.
set -euo pipefail

DEST="${1:-}"
if [ -z "$DEST" ]; then
    echo "Usage: $0 <destination-dir>" >&2
    exit 2
fi

GCIDE_DIR="$DEST/gcide"
WN_DIR="$DEST/wordnet"

if [ -f "$GCIDE_DIR/gcide.index" ] && [ -f "$GCIDE_DIR/gcide.dict.dz" ] \
    && [ -f "$WN_DIR/wn.index" ] && [ -f "$WN_DIR/wn.dict.dz" ]; then
    echo "Dictionary sources already present in $DEST"
    exit 0
fi

mkdir -p "$DEST"

# 1. Use system-installed dictionaries when available.
if [ -f /usr/share/dictd/gcide.index ] && [ -f /usr/share/dictd/gcide.dict.dz ] \
    && [ -f /usr/share/dictd/wn.index ] && [ -f /usr/share/dictd/wn.dict.dz ]; then
    mkdir -p "$GCIDE_DIR" "$WN_DIR"
    cp /usr/share/dictd/gcide.index /usr/share/dictd/gcide.dict.dz "$GCIDE_DIR/"
    cp /usr/share/dictd/wn.index /usr/share/dictd/wn.dict.dz "$WN_DIR/"
    echo "Copied dictionary sources from /usr/share/dictd"
    exit 0
fi

# 2. Download the distribution packages without installing them system-wide.
if command -v apt-get >/dev/null 2>&1 && command -v dpkg-deb >/dev/null 2>&1; then
    TMP="$(mktemp -d)"
    trap 'rm -rf "$TMP"' EXIT
    echo "Downloading dict-gcide and dict-wn packages ..."
    if ! (cd "$TMP" && apt-get download dict-gcide dict-wn); then
        echo "Error: could not download dict-gcide / dict-wn." >&2
        echo "Install them with 'sudo apt install dict-gcide dict-wn' and run the installer again." >&2
        exit 1
    fi
    mkdir -p "$TMP/gcide" "$TMP/wn"
    dpkg-deb -x "$TMP"/dict-gcide_*.deb "$TMP/gcide"
    dpkg-deb -x "$TMP"/dict-wn_*.deb "$TMP/wn"
    mkdir -p "$GCIDE_DIR" "$WN_DIR"
    cp "$TMP/gcide/usr/share/dictd/gcide.index" "$TMP/gcide/usr/share/dictd/gcide.dict.dz" "$GCIDE_DIR/"
    cp "$TMP/wn/usr/share/dictd/wn.index" "$TMP/wn/usr/share/dictd/wn.dict.dz" "$WN_DIR/"
    echo "Dictionary sources ready in $DEST"
    exit 0
fi

echo "Error: no dictionary sources found and neither apt-get nor dpkg-deb is available." >&2
echo "Install the GCIDE and WordNet dictionaries in dictd format, or copy" >&2
echo "gcide.index/gcide.dict.dz and wn.index/wn.dict.dz into $GCIDE_DIR and $WN_DIR." >&2
exit 1
