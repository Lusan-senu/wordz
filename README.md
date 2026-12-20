# Wordz

**A tiny offline dictionary popup for Linux desktops.**  
Highlight a word in a document, press **`Ctrl+Alt+W`**, and read its definition without leaving the page.

![Wordz popup](docs/screenshot.png)

Wordz sits beside your document viewer: it does not replace it and does not need an internet connection. It includes two dictionary sources:

- **WordNet 3.0** — short, modern definitions shown first.
- **GCIDE / Webster's 1913** — fuller, older detail, tucked under *More detail · GCIDE*.

## Features

- Offline popup lookup from two dictionary sources (~350,000 entries, ~61 MB local database).
- Clean native GTK 4 / libadwaita interface that follows your system light or dark theme.
- Compact window that fits short entries and scrolls long ones; expanding *More detail* grows the popup to fit.
- Search field in the popup: correct a typo or look up another word without closing it.
- Handles inflections (`houses` → `house`, `running` → `run`, `studies` → `study`) and short phrases.
- Friendly "Did you mean" suggestions when a word is not found.
- Works with any app that sets the Wayland/X11 **primary selection** (Document Viewer/Evince, browsers, text editors, …).
- Small command-line interface for scripting.
- User-level install; no root password needed.

## Requirements

- Linux with Python 3.10+
- GTK 4 and libadwaita 1 with Python bindings (`python3-gi`, `gir1.2-gtk-4.0`, `gir1.2-adw-1`)
- GNOME for automatic shortcut registration (tested on **Zorin OS 18.2, GNOME 46, Wayland**)
- `wl-clipboard` (`wl-paste`) to read the Wayland primary selection. The installer fetches it into `~/.local/bin` if it is missing.

On Debian/Ubuntu/Zorin the GTK Python bindings can be installed with:

```bash
sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1
```

X11 works as well, and other desktops can bind a shortcut to the launcher manually.

## Install

```bash
git clone https://github.com/Lusan-senu/wordz.git
cd wordz
./scripts/install.sh
```

The installer:

1. Copies the app to `~/.local/share/wordz/`.
2. Uses system `dict-gcide` / `dict-wn` files if present; otherwise downloads those packages with `apt-get download` (no root required) and extracts them.
3. Builds the offline database `~/.local/share/wordz/dictionary.sqlite`.
4. Installs the launcher `~/.local/bin/wordz`, a desktop entry, the app icon and AppStream metadata.
5. Registers the GNOME custom shortcut **Look up word** (`Ctrl+Alt+W`).

Installer options:

```bash
./scripts/install.sh --rebuild      # rebuild the dictionary database
./scripts/install.sh --no-shortcut  # do not touch keyboard shortcuts
```

If the download fails, install the source dictionaries with `sudo apt install dict-gcide dict-wn` and run the installer again.

## Usage

1. In Evince (Document Viewer) or any other app, **double-click a word** or drag-select it.
2. Press **`Ctrl+Alt+W`**.
3. Read the definition. Press **`Esc`** or the close button to dismiss the popup.
4. Click **More detail · GCIDE** for the longer Webster's 1913 entry.

Inside the popup:

- Type in the search field to search as you type; press **Enter** to search immediately.
- Press **`Ctrl+L`** or **`Ctrl+F`** to jump to the search field.
- Click a suggestion pill when a word is not found.

To change the shortcut, open **Settings → Keyboard → View and Customise Shortcuts → Custom Shortcuts** and edit **Look up word**. On non-GNOME desktops, bind any key to `~/.local/bin/wordz`; it reads the current primary selection itself.

> Evince has no built-in right-click dictionary action, so Wordz provides the popup as a companion app rather than modifying Evince.

### Command line

```bash
wordz                 # popup for the currently highlighted text
wordz dune            # popup for a specific word
wordz --print dune    # print the definition to the terminal
echo "melange" | wordz --print
wordz --check         # show database path and statistics
wordz --version
```

Example output:

```text
$ wordz --print melange
== melange ==
[WordNet]
Noun 1: a motley assortment of things (synonyms: odds and ends, oddments, melange, ...)
```

## How it works

- **Sources:** `dict-wn` (WordNet 3.0) and `dict-gcide` (GCIDE 0.48.5) are stored in dictd format (`.index` + `.dict.dz`).
- **Database:** `wordz.build_db` decompresses the dictzip files once and writes a compact SQLite database. Repeated GCIDE articles are stored only once, and bodies are zlib-compressed.
- **Lookup:** exact headword first, then simple inflection fallbacks, then spelling suggestions. Definitions are tidied on display: WordNet senses become `Noun 1: …`, `Verb 1: …`, synonyms/antonyms become readable labels; GCIDE's fixed-width text is re-flowed into paragraphs and citation tags are removed.
- **Wayland shortcut:** Wayland does not let an app register global hotkeys, so the installer registers a normal GNOME custom shortcut. The shortcut runs `~/.local/bin/wordz`, which reads the highlighted text using `wl-paste -p` and opens the popup. No background daemon is needed.

## Uninstall

```bash
./scripts/uninstall.sh                # remove app, database, desktop files and shortcut
./scripts/uninstall.sh --keep-data    # keep ~/.local/share/wordz (database and sources)
```

`wl-paste`/`wl-copy` in `~/.local/bin` are left in place because other tools may use them.

## Development

```bash
# run from source
PYTHONPATH=src python3 -m wordz --print dune
PYTHONPATH=src python3 -m wordz dune

# run the test suite
PYTHONPATH=src python3 -m unittest discover -s tests -v

# rebuild the database from downloaded sources
PYTHONPATH=src python3 -m wordz.build_db --data-dir ~/.local/share/wordz
```

Project layout:

```text
src/wordz/
  cli.py        argument parsing and entry point
  database.py   lookups, inflections, formatting, suggestions
  build_db.py   dictd → SQLite builder
  ui.py         GTK 4 / libadwaita popup
  paths.py      app identity and XDG paths
data/           desktop entry template, AppStream metadata, icon
scripts/        install.sh, uninstall.sh, fetch-dictionaries.sh
tests/          unit tests (formatting + lookups)
docs/           screenshot
```

To test the GUI through XWayland temporarily:

```bash
GDK_BACKEND=x11 PYTHONPATH=src python3 -m wordz dune
```

## Dictionary data and licenses

Wordz's own code is released under the [MIT License](LICENSE).

The dictionary data is **not bundled** in this repository:

- **WordNet 3.0** — © Princeton University, [Princeton WordNet License](https://wordnet.princeton.edu/license-and-commercial-use).
- **GCIDE** (Collaborative International Dictionary of English) — distributed under the GNU General Public License; packaged as `dict-gcide`.

The installer downloads the distribution packages and converts them into a local database. The dictionaries remain under their own licenses. GCIDE is based on Webster's 1913 and includes older spellings and meanings; WordNet provides the concise modern senses.

## Limitations

- English dictionaries only.
- Integration with Evince is through highlighted text + a shortcut, not a context-menu entry.
- Automatic shortcut registration is GNOME-specific; other desktops need a manual shortcut.
- Tested on Zorin OS 18.2 (Ubuntu 24.04 base) with GNOME 46 on Wayland and with XWayland.
