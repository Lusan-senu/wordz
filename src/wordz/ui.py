"""GTK4 / libadwaita dictionary popup window."""

from __future__ import annotations

import sys

from .database import (
    SOURCE_GCIDE,
    SOURCE_WORDNET,
    Section,
    lookup_text,
    normalize_text,
)
from .paths import APP_ID, APP_NAME, SHORTCUT_LABEL

CSS = """
.definition {
    font-size: 1.02rem;
}
.word-title {
    font-size: 1.9rem;
    font-weight: 800;
}
.section-title {
    font-size: 1.3rem;
    font-weight: 700;
}
.source-tag {
    font-size: 0.72rem;
    font-weight: 700;
    letter-spacing: 0.07em;
    opacity: 0.55;
}
.caption {
    font-size: 0.88rem;
    opacity: 0.62;
}
.empty-icon {
    opacity: 0.45;
}
.empty-title {
    font-size: 1.25rem;
    font-weight: 700;
}
.empty-desc {
    font-size: 0.95rem;
    opacity: 0.65;
}
.expander-title {
    font-weight: 600;
    opacity: 0.85;
}
.suggestion-label {
    font-size: 0.74rem;
    font-weight: 700;
    letter-spacing: 0.07em;
    opacity: 0.5;
}
"""


class WordzWindow:
    """Builds and updates the main popup window."""

    def __init__(self, app, conn, initial_text: str = ""):
        import gi

        gi.require_version("Gtk", "4.0")
        gi.require_version("Adw", "1")
        from gi.repository import Adw, Gdk, GLib, Gtk, Pango

        self.Adw = Adw
        self.Gdk = Gdk
        self.GLib = GLib
        self.Gtk = Gtk
        self.Pango = Pango

        self.conn = conn
        self._debounce_id = 0
        self._updating_entry = False

        self.window = Adw.ApplicationWindow(application=app)
        self.window.set_title(APP_NAME)
        self.window.set_default_size(520, 360)
        self.window.set_size_request(380, 240)

        self.toolbar = Adw.ToolbarView()
        self.window.set_content(self.toolbar)

        header = Adw.HeaderBar()
        header.set_decoration_layout(":close")
        app_icon = Gtk.Image.new_from_icon_name("accessories-dictionary-symbolic")
        app_icon.set_pixel_size(18)
        app_icon.set_opacity(0.75)
        app_icon.set_margin_start(6)
        header.pack_start(app_icon)
        self.search = Gtk.SearchEntry()
        self.search.set_placeholder_text("Look up a word…")
        self.search.set_size_request(320, -1)
        self.search.set_max_width_chars(28)
        self.search.set_hexpand(True)
        self.search.connect("search-changed", self._on_search_changed)
        self.search.connect("activate", self._on_search_activate)
        header.set_title_widget(self.search)
        self.toolbar.add_top_bar(header)

        key_controller = Gtk.EventControllerKey()
        key_controller.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        key_controller.connect("key-pressed", self._on_key_pressed)
        self.window.add_controller(key_controller)

        initial = initial_text.strip()
        self._set_entry_text(initial)
        self.show_text(initial)
        if not initial:
            GLib.idle_add(self._focus_search)

    # ------------------------------------------------------------------ helpers

    def _set_entry_text(self, text: str) -> None:
        self._updating_entry = True
        self.search.set_text(text)
        self._updating_entry = False

    def _focus_search(self) -> bool:
        self.search.grab_focus()
        self.search.select_region(0, -1)
        return False

    def _set_content(self, widget, fit_widget=None) -> None:
        self.toolbar.set_content(widget)
        self._fit_window(fit_widget or widget)

    def _fit_window(self, widget) -> None:
        """Keep short entries compact and cap tall ones with a scroll area."""
        _minimum, natural, _min_baseline, _natural_baseline = widget.measure(
            self.Gtk.Orientation.VERTICAL, 472
        )
        height = max(260, min(640, natural + 64))
        self.window.set_default_size(520, height)

    def _on_key_pressed(self, _controller, keyval, _keycode, state) -> bool:
        Gdk = self.Gdk
        if keyval == Gdk.KEY_Escape:
            self.window.close()
            return True
        modifiers = state & self.Gtk.accelerator_get_default_mod_mask()
        ctrl = bool(modifiers & Gdk.ModifierType.CONTROL_MASK)
        if ctrl and keyval in (Gdk.KEY_l, Gdk.KEY_f):
            self._focus_search()
            return True
        return False

    def _on_search_changed(self, _entry) -> None:
        if self._updating_entry:
            return
        if self._debounce_id:
            self.GLib.source_remove(self._debounce_id)
        self._debounce_id = self.GLib.timeout_add(140, self._run_debounced_search)

    def _run_debounced_search(self) -> bool:
        self._debounce_id = 0
        self.show_text(self.search.get_text())
        return False

    def _on_search_activate(self, entry) -> None:
        if self._debounce_id:
            self.GLib.source_remove(self._debounce_id)
            self._debounce_id = 0
        self.show_text(entry.get_text())

    def _on_suggestion_clicked(self, _button, word: str) -> None:
        if self._debounce_id:
            self.GLib.source_remove(self._debounce_id)
            self._debounce_id = 0
        self._set_entry_text(word)
        self.show_text(word)

    # ------------------------------------------------------------------ content

    def _make_definition(self, text: str):
        Gtk = self.Gtk
        label = Gtk.Label()
        label.set_text(text)
        label.set_selectable(True)
        label.set_wrap(True)
        label.set_wrap_mode(self.Pango.WrapMode.WORD_CHAR)
        label.set_xalign(0.0)
        label.set_hexpand(True)
        label.add_css_class("definition")
        return label

    def _make_source_tag(self, text: str):
        label = self.Gtk.Label(label=text)
        label.set_halign(self.Gtk.Align.START)
        label.add_css_class("source-tag")
        return label

    def _append_section_content(self, container, section: Section, on_layout_change=None) -> None:
        Gtk = self.Gtk
        wordnet = section.by_source(SOURCE_WORDNET)
        gcide = section.by_source(SOURCE_GCIDE)

        if wordnet:
            container.append(self._make_source_tag("WORDNET"))
            for entry in wordnet:
                container.append(self._make_definition(entry.text))

        if gcide:
            if wordnet:
                expander = Gtk.Expander()
                expander.set_margin_top(6)
                title = Gtk.Label(label="More detail · GCIDE")
                title.add_css_class("expander-title")
                expander.set_label_widget(title)
                inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
                inner.set_margin_top(12)
                for entry in gcide:
                    inner.append(self._make_definition(entry.text))
                expander.set_child(inner)
                if on_layout_change is not None:
                    expander.connect("notify::expanded", lambda _expander, _pspec: on_layout_change())
                container.append(expander)
            else:
                container.append(self._make_source_tag("GCIDE · WEBSTER'S 1913"))
                for entry in gcide:
                    container.append(self._make_definition(entry.text))

    def _make_heading(self, text: str, css_class: str):
        label = self.Gtk.Label()
        label.set_text(text)
        label.set_wrap(True)
        label.set_wrap_mode(self.Pango.WrapMode.WORD_CHAR)
        label.set_xalign(0.0)
        label.add_css_class(css_class)
        return label

    def _build_results(self, found: list[Section], missing: list[Section]):
        Gtk = self.Gtk

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_hexpand(True)
        scrolled.set_vexpand(True)
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        outer.set_margin_top(20)
        outer.set_margin_bottom(28)
        outer.set_margin_start(24)
        outer.set_margin_end(24)

        def relayout() -> None:
            self._fit_window(outer)

        if len(found) == 1:
            section = found[0]
            matched = section.matched or section.token
            outer.append(self._make_heading(matched, "word-title"))
            if matched.casefold() != section.token.casefold():
                caption = Gtk.Label(label=f"from “{section.token}”")
                caption.set_halign(Gtk.Align.START)
                caption.add_css_class("caption")
                caption.set_margin_top(2)
                outer.append(caption)
            content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
            content.set_margin_top(16)
            self._append_section_content(content, section, relayout)
            outer.append(content)
        else:
            for index, section in enumerate(found):
                if index:
                    separator = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
                    separator.set_margin_top(18)
                    separator.set_margin_bottom(18)
                    outer.append(separator)
                matched = section.matched or section.token
                outer.append(self._make_heading(matched, "section-title"))
                if matched.casefold() != section.token.casefold():
                    caption = Gtk.Label(label=f"from “{section.token}”")
                    caption.set_halign(Gtk.Align.START)
                    caption.add_css_class("caption")
                    caption.set_margin_top(2)
                    outer.append(caption)
                content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
                content.set_margin_top(10)
                self._append_section_content(content, section, relayout)
                outer.append(content)

        if missing:
            separator = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
            separator.set_margin_top(18)
            separator.set_margin_bottom(14)
            outer.append(separator)
            names = ", ".join(f"“{section.token}”" for section in missing)
            note = Gtk.Label(label=f"No entry for {names}.")
            note.set_halign(Gtk.Align.START)
            note.add_css_class("caption")
            outer.append(note)

        scrolled.set_child(outer)
        return scrolled, outer

    def _build_message(
        self,
        icon_name: str,
        title: str,
        description: str,
        suggestions: list[str] | None = None,
    ):
        Gtk = self.Gtk

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.set_halign(Gtk.Align.CENTER)
        box.set_valign(Gtk.Align.CENTER)
        box.set_hexpand(True)
        box.set_vexpand(True)
        box.set_margin_top(24)
        box.set_margin_bottom(24)
        box.set_margin_start(24)
        box.set_margin_end(24)

        icon = Gtk.Image.new_from_icon_name(icon_name)
        icon.set_pixel_size(56)
        icon.add_css_class("empty-icon")
        box.append(icon)

        title_label = Gtk.Label(label=title)
        title_label.add_css_class("empty-title")
        title_label.set_justify(Gtk.Justification.CENTER)
        title_label.set_wrap(True)
        title_label.set_wrap_mode(self.Pango.WrapMode.WORD_CHAR)
        box.append(title_label)

        desc_label = Gtk.Label(label=description)
        desc_label.add_css_class("empty-desc")
        desc_label.set_justify(Gtk.Justification.CENTER)
        desc_label.set_wrap(True)
        desc_label.set_wrap_mode(self.Pango.WrapMode.WORD_CHAR)
        desc_label.set_max_width_chars(42)
        box.append(desc_label)

        if suggestions:
            suggestion_label = Gtk.Label(label="DID YOU MEAN")
            suggestion_label.add_css_class("suggestion-label")
            suggestion_label.set_margin_top(8)
            box.append(suggestion_label)

            flow = Gtk.FlowBox()
            flow.set_selection_mode(Gtk.SelectionMode.NONE)
            flow.set_max_children_per_line(3)
            flow.set_min_children_per_line(3)
            flow.set_homogeneous(False)
            flow.set_row_spacing(6)
            flow.set_column_spacing(6)
            flow.set_halign(Gtk.Align.CENTER)
            flow.set_valign(Gtk.Align.CENTER)
            for word in suggestions:
                button = Gtk.Button(label=word)
                button.add_css_class("pill")
                button.add_css_class("suggestion")
                button.connect("clicked", self._on_suggestion_clicked, word)
                flow.append(button)
            box.append(flow)

        return box

    # -------------------------------------------------------------------- states

    def show_text(self, text: str) -> None:
        text = normalize_text(text)
        tokens, sections = lookup_text(self.conn, text)
        found = [section for section in sections if section.has_results]
        missing = [section for section in sections if not section.has_results]

        if not text or not tokens:
            self.window.set_title(APP_NAME)
            self._set_content(
                self._build_message(
                    "accessories-dictionary-symbolic",
                    "Look up a word",
                    f"Type a word above, or select one in any app and press {SHORTCUT_LABEL}.",
                )
            )
            return

        if not found:
            first = missing[0] if missing else Section(token=text)
            self.window.set_title(f"“{first.token}” — {APP_NAME}")
            self._set_content(
                self._build_message(
                    "system-search-symbolic",
                    f"No definition for “{first.token}”",
                    "Check the spelling, or try a different word.",
                    first.suggestions,
                )
            )
            return

        display = found[0].matched or found[0].token
        self.window.set_title(f"{display} — {APP_NAME}")
        scrolled, outer = self._build_results(found, missing)
        self._set_content(scrolled, outer)


def run_gui(initial_text: str, conn) -> int:
    import gi

    gi.require_version("Gtk", "4.0")
    gi.require_version("Adw", "1")
    from gi.repository import Adw, Gdk, Gio, GLib, Gtk

    Adw.init()
    GLib.set_prgname(APP_ID)
    GLib.set_application_name(APP_NAME)
    Gtk.Window.set_default_icon_name(APP_ID)

    class WordzApplication(Adw.Application):
        def __init__(self):
            super().__init__(
                application_id=APP_ID,
                flags=Gio.ApplicationFlags.NON_UNIQUE,
            )
            self._css_loaded = False

        def do_activate(self):
            if not self._css_loaded:
                provider = Gtk.CssProvider()
                provider.load_from_data(CSS.encode("utf-8"))
                display = Gdk.Display.get_default()
                Gtk.StyleContext.add_provider_for_display(
                    display,
                    provider,
                    Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
                )
                self._css_loaded = True

            window = WordzWindow(self, conn, initial_text)
            window.window.present()

    app = WordzApplication()
    return app.run([sys.argv[0]])
