"""The native GTK desktop interface."""

from concurrent.futures import ThreadPoolExecutor
import os

# XWayland supports anchoring an always-on-top companion on Ubuntu desktops.
if os.environ.get("DISPLAY"):
    os.environ.setdefault("GDK_BACKEND", "x11,wayland")

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk

from .i18n import LANGUAGES, set_language, translate as tr
from . import dialogs, themes
from .artwork import embedded_cover
from .bar_preferences import Appearance, save_position
from .branding import LibraryBackdrop, Startup
from .desktop_widgets import box, button, label, set_icon

from .library import ASSETS, DEFAULT_PLAYLIST_ICON, FORMATS, clock, scan
from .miniplayer import MiniPlayer

EQUALIZER = ("▂▅▇", "▅▇▃", "▇▃▅", "▃▆▂", "▅▂▆", "▂▇▅")


def active(widget, state):
    context = widget.get_style_context()
    (context.add_class if state else context.remove_class)("active")


def cover(track, size, embedded=""):
    widget = box(style="cover")
    if track:
        for path in (track.cover, embedded):
            if path:
                try:
                    photo = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, size, size, True)
                    widget.set_center_widget(Gtk.Image.new_from_pixbuf(photo))
                    break
                except GLib.Error:
                    pass
    if widget.get_center_widget() is None:
        icon = Gtk.Image.new_from_icon_name("audio-x-generic-symbolic", Gtk.IconSize.DIALOG)
        icon.set_pixel_size(max(18, size // 4))
        widget.set_center_widget(icon)
    widget.set_size_request(size, size)
    widget.set_valign(Gtk.Align.CENTER)
    return widget


def scroller(child):
    scroll = Gtk.ScrolledWindow()
    scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    scroll.add(child)
    return scroll


class Window(Gtk.ApplicationWindow):
    def __init__(self, app, library, player, css):
        super().__init__(application=app, title="Aurelin")
        self.set_default_size(1250, 800)
        self.set_icon_from_file(str(ASSETS / "icon.png"))
        self.set_size_request(725, 590)
        self.library = library
        self.language = library.setting("language", "ru")
        if self.language not in LANGUAGES:
            self.language = "ru"
        set_language(self.language)
        self.player = player
        self.tracks = library.all()
        self.likes = library.favorites()
        self.view = "all"
        self.css = css
        self.motion = False
        self.frame = 0
        self.playlists = library.playlists()
        self.mini_appearance = Appearance.load(library)
        self.apply_theme()
        self.visible = []
        self.rows = []
        self.nav = {}
        self.revision = -1
        self.displayed_track = None
        self.embedded_art = {}
        self.art_requests = set()
        self.mini_enabled = library.setting("mini_player", "on") == "on"
        self.mini_player = None
        self.queue_signature = None
        self.syncing = False
        self.dragging_seek = False
        self.closed = False
        self.before_mute = .75
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.importing = False

        self.get_style_context().add_class("app")
        self.apply_motion()
        header = Gtk.HeaderBar(show_close_button=True)
        header.set_custom_title(label("Aurelin", "window-title", 0.5))
        self.set_titlebar(header)

        self.overlay = Gtk.Overlay()
        self.startup = None
        self.add(self.overlay)
        self.build_layout()
        if self.motion:
            self.startup = Startup()
            self.startup.connect("destroy", self.welcome_finished)
            self.overlay.add_overlay(self.startup)

        self.connect("size-allocate", self.resized)
        self.connect("key-press-event", self.key_pressed)
        self.connect("destroy", self.destroyed)
        self.timeout_id = GLib.timeout_add(130, self.tick)

    def build_layout(self):
        self.nav.clear()
        self.displayed_track = self.queue_signature = None
        self.layout = box(True)
        self.overlay.add(self.layout)
        columns = box()
        self.layout.pack_start(columns, True, True, 0)
        columns.pack_start(self.sidebar(), False, False, 0)
        columns.pack_start(self.main_panel(), True, True, 0)
        self.details_scroll = scroller(self.details())
        self.details_scroll.set_size_request(226, -1)
        self.details_scroll.get_style_context().add_class("details-scroll")
        columns.pack_start(self.details_scroll, False, False, 0)
        self.layout.pack_start(self.transport(), False, False, 0)
        self.update_playlist_nav()
        self.layout.show_all()
        self.rebuild()
        self.refresh_playback()

    def welcome_finished(self, *_):
        self.startup = None

    def change_language(self, code):
        if code not in LANGUAGES or code == self.language:
            return
        query = self.search.get_text()
        self.language = code
        self.library.save_setting("language", code)
        set_language(code)
        if self.mini_player:
            self.mini_player.destroy()
            self.mini_player = None
        self.layout.destroy()
        self.build_layout()
        self.search.set_text(query)
        self.rebuild()

    def sidebar(self):
        panel = box(True, 0, "sidebar")
        panel.set_size_request(195, -1)
        brand = box(spacing=10, style="brand")
        mark = Gtk.Image.new_from_file(str(ASSETS / "mark.png"))
        brand.pack_start(mark, False, False, 0)
        name = box(True, 2)
        name.set_valign(Gtk.Align.CENTER)
        name.pack_start(label("Aurelin", "brand-name"), False, False, 0)
        brand.pack_start(name, True, True, 0)
        panel.pack_start(brand, False, False, 0)

        panel.pack_start(label(tr("МЕДИАТЕКА"), "nav-caption"), False, False, 0)
        for key, title, icon in (
            ("all", tr("Все треки"), "audio-x-generic-symbolic"),
            ("favorites", tr("Избранное"), "starred-symbolic"),
        ):
            item = Gtk.Button()
            item.get_style_context().add_class("nav")
            content = box(spacing=10)
            content.pack_start(Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.BUTTON), False, False, 0)
            content.pack_start(label(title), True, True, 0)
            item.add(content)
            item.connect("clicked", lambda _, destination=key: self.select_view(destination))
            panel.pack_start(item, False, False, 0)
            self.nav[key] = item

        heading = box(style="playlist-caption")
        heading.pack_start(label(tr("ПЛЕЙЛИСТЫ"), "nav-caption"), True, True, 0)
        heading.pack_end(button(tr("Новый плейлист"), self.new_playlist, "icon-button", "list-add-symbolic"),
                         False, False, 0)
        panel.pack_start(heading, False, False, 0)
        self.playlist_nav = box(True, style="playlist-nav")
        panel.pack_start(scroller(self.playlist_nav), True, True, 0)
        panel.pack_start(button(tr("Статистика"), lambda: dialogs.show_statistics(self), "folder"), False, False, 2)
        panel.pack_start(button(tr("Темы оформления"), lambda: dialogs.choose_theme(self), "folder"), False, False, 2)
        panel.pack_start(button(tr("Настройки"), lambda: dialogs.show_settings(self), "folder"), False, False, 2)
        add = button(tr("+  Добавить папку"), lambda: self.choose_files(True), "folder")
        panel.pack_start(add, False, False, 2)
        return panel

    def main_panel(self):
        panel = box(True, style="main")
        heading = Gtk.Overlay()
        heading.get_style_context().add_class("collection-heading")
        heading.add(LibraryBackdrop())
        toolbar = box(spacing=10, style="toolbar")
        mark = Gtk.Image.new_from_file(str(ASSETS / "mark.png"))
        toolbar.pack_start(mark, False, False, 0)
        titles = box(True, 4)
        titles.set_valign(Gtk.Align.CENTER)
        self.page_title = label(tr("Все треки"), "page-title")
        self.count = label("", "collection-count")
        titles.pack_start(self.page_title, False, False, 0)
        titles.pack_start(self.count, False, False, 0)
        toolbar.pack_start(titles, True, True, 0)
        self.search = Gtk.SearchEntry(placeholder_text=tr("Поиск"))
        self.search.set_width_chars(13)
        self.search.set_valign(Gtk.Align.CENTER)
        self.search.connect("search-changed", lambda *_: self.rebuild())
        toolbar.pack_start(self.search, False, False, 0)
        self.import_button = button(tr("+  Файлы"), self.choose_files, "secondary")
        self.import_button.set_valign(Gtk.Align.CENTER)
        toolbar.pack_start(self.import_button, False, False, 0)
        heading.add_overlay(toolbar)
        panel.pack_start(heading, False, False, 0)

        content = box(True, style="main-content")
        self.status = label("", "notice")
        self.status.set_no_show_all(True)
        content.pack_start(self.status, False, False, 0)
        self.playlist_actions = box(spacing=7, style="playlist-actions")
        self.playlist_actions.set_no_show_all(True)
        self.playlist_actions.pack_start(button(tr("▶  Слушать"), self.play_playlist, "accent"), False, False, 0)
        self.playlist_actions.pack_start(button(tr("Настроить"), self.configure_playlist, "secondary"), False, False, 0)
        self.playlist_actions.pack_start(button(tr("Удалить"), self.delete_playlist, "secondary"), False, False, 0)
        for child in self.playlist_actions.get_children():
            child.show_all()
        content.pack_start(self.playlist_actions, False, False, 0)

        listing = box(True, 0, "listing")
        self.table_head = box(spacing=10, style="table-head")
        self.table_head.pack_start(self.column(label("#", align=0.5), 26), False, False, 0)
        self.table_head.pack_start(label(tr("НАЗВАНИЕ")), True, True, 0)
        self.table_head.pack_end(self.column(label(tr("ВРЕМЯ"), align=1), 118), False, False, 0)
        listing.pack_start(self.table_head, False, False, 0)

        self.track_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self.track_list.get_style_context().add_class("tracks")
        self.track_list.connect("row-activated", self.activate_row)
        listing.pack_start(self.track_list, False, False, 0)
        self.empty = label("", "empty", 0.5)
        self.empty.set_no_show_all(True)
        listing.pack_start(self.empty, False, False, 0)
        self.welcome = self.empty_library()
        listing.pack_start(self.welcome, False, False, 0)
        content.pack_start(listing, False, False, 0)
        panel.pack_start(scroller(content), True, True, 0)
        return panel

    def empty_library(self):
        card = box(True, 12, "welcome")
        card.set_no_show_all(True)
        copy = box(True, 9)
        copy.set_valign(Gtk.Align.CENTER)
        copy.pack_start(label(tr("Ваша музыка"), "welcome-title", 0.5), False, False, 0)
        copy.pack_start(label(tr("Добавьте папку или аудиофайлы, чтобы начать слушать."), "welcome-note", 0.5),
                        False, False, 0)
        actions = box(spacing=8)
        actions.set_halign(Gtk.Align.CENTER)
        actions.pack_start(button(tr("Добавить папку"), lambda: self.choose_files(True), "accent"), False, False, 0)
        actions.pack_start(button(tr("Выбрать файлы"), self.choose_files, "secondary"), False, False, 0)
        copy.pack_start(actions, False, False, 8)
        card.pack_start(copy, True, True, 0)
        copy.show_all()
        return card

    def details(self):
        panel = box(True, 0, "details")
        panel.set_size_request(226, -1)
        heading = box(spacing=5)
        heading.pack_start(label(tr("Сейчас играет"), "section-title"), True, True, 0)
        self.equalizer = label("", "equalizer", 1)
        heading.pack_end(self.equalizer, False, False, 0)
        panel.pack_start(heading, False, False, 0)

        self.artwork = box(True, style="artwork")
        panel.pack_start(self.artwork, False, False, 0)
        self.now_title = label(tr("Выберите трек"), "now-title")
        self.now_artist = label("", "muted")
        panel.pack_start(self.now_title, False, False, 0)
        panel.pack_start(self.now_artist, False, False, 0)
        panel.pack_start(Gtk.Separator(), False, False, 0)
        queue_head = box()
        queue_head.pack_start(label(tr("Далее"), "section-title"), True, True, 0)
        self.queue_count = label("", "muted")
        queue_head.pack_end(self.queue_count, False, False, 0)
        panel.pack_start(queue_head, False, False, 0)
        self.queue_list = box(True, 6, "queue-list")
        panel.pack_start(self.queue_list, False, False, 0)
        return panel

    def column(self, widget, width):
        widget.set_size_request(width, -1)
        return widget

    def transport(self):
        panel = box(spacing=15, style="transport")
        left = box(spacing=11)
        left.set_size_request(208, -1)
        self.mini_art = box()
        left.pack_start(self.mini_art, False, False, 0)
        titles = box(True, 3)
        titles.set_valign(Gtk.Align.CENTER)
        self.mini_title = label(tr("Выберите трек"), "track-title")
        self.mini_artist = label("", "muted")
        titles.pack_start(self.mini_title, False, False, 0)
        titles.pack_start(self.mini_artist, False, False, 0)
        left.pack_start(titles, True, True, 0)
        self.like_now = button(tr("В избранное"), self.like_current, "icon-button", "non-starred-symbolic")
        left.pack_end(self.like_now, False, False, 0)
        panel.pack_start(left, False, False, 0)

        center = box(True, 7)
        controls = box(spacing=9)
        controls.set_halign(Gtk.Align.CENTER)
        self.shuffle_button = button(tr("Перемешать"), self.player.toggle_shuffle, "icon-button",
                                     "media-playlist-shuffle-symbolic")
        self.play_button = button(tr("Воспроизвести"), self.player.toggle, "play",
                                  "media-playback-start-symbolic")
        self.repeat_button = button(tr("Повтор выключен"), self.player.cycle_repeat, "icon-button",
                                    "media-playlist-repeat-symbolic")
        for control in (
            self.shuffle_button,
            button(tr("Предыдущий трек"), self.player.previous, "icon-button", "media-skip-backward-symbolic"),
            self.play_button,
            button(tr("Следующий трек"), self.player.next, "icon-button", "media-skip-forward-symbolic"),
            self.repeat_button,
        ):
            controls.pack_start(control, False, False, 0)
        center.pack_start(controls, False, False, 0)

        timing = box(spacing=10)
        self.elapsed = label("0:00", "time", 1)
        self.duration = label("0:00", "time")
        self.seek = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 1, 0.01)
        self.seek.set_draw_value(False)
        self.seek.set_tooltip_text(tr("Позиция воспроизведения"))
        self.seek.get_accessible().set_name(tr("Позиция воспроизведения"))
        self.seek.connect("button-press-event", self.begin_seek)
        self.seek.connect_after("button-release-event", self.finish_seek)
        self.seek.connect("value-changed", self.seek_changed)
        timing.pack_start(self.column(self.elapsed, 38), False, False, 0)
        timing.pack_start(self.seek, True, True, 0)
        timing.pack_start(self.column(self.duration, 38), False, False, 0)
        center.pack_start(timing, False, False, 0)
        panel.pack_start(center, True, True, 0)

        right = box(spacing=8)
        right.set_size_request(154, -1)
        self.volume_button = button(tr("Выключить звук"), self.mute, "icon-button", "audio-volume-high-symbolic")
        right.pack_start(self.volume_button, False, False, 0)
        self.volume = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        self.volume.set_draw_value(False)
        self.volume.get_accessible().set_name(tr("Громкость"))
        self.volume.set_value(round(self.player.volume * 100))
        self.volume.connect("value-changed", self.volume_changed)
        right.pack_start(self.volume, True, True, 0)
        panel.pack_start(right, False, False, 0)
        self.volume_changed(self.volume)
        return panel

    def apply_theme(self):
        name, palette = themes.selection(self.library)
        stylesheet = (ASSETS / "desktop.css").read_text()
        effect_css = themes.css(palette, themes.effects_for(self.library, name))
        self.css.load_from_data((effect_css + "\n" + stylesheet + self.mini_appearance.css()).encode())

    def apply_motion(self):
        enabled = Gtk.Settings.get_default().get_property("gtk-enable-animations")
        self.motion = enabled and self.library.setting("motion", "on") == "on"
        context = self.get_style_context()
        (context.remove_class if self.motion else context.add_class)("still")

    def update_playlist_nav(self):
        for item in self.playlist_nav.get_children():
            self.playlist_nav.remove(item)
        self.nav = {key: control for key, control in self.nav.items() if isinstance(key, str)}
        self.playlists = self.library.playlists()
        icons = self.library.playlist_icons()
        for key, name in self.playlists.items():
            nav = button("", lambda playlist=key: self.select_view(playlist), "nav")
            nav.remove(nav.get_child())
            content = box(spacing=10)
            icon = Gtk.Image.new_from_icon_name(icons.get(key, DEFAULT_PLAYLIST_ICON), Gtk.IconSize.BUTTON)
            content.pack_start(icon, False, False, 0)
            content.pack_start(label(name), True, True, 0)
            nav.add(content)
            nav.get_accessible().set_name(name)
            nav.set_tooltip_text(name)
            self.nav[key] = nav
            self.playlist_nav.pack_start(nav, False, False, 0)
        self.playlist_nav.show_all()

    def new_playlist(self):
        playlist = dialogs.name_playlist(self)
        if playlist is not None:
            self.update_playlist_nav()
            self.select_view(playlist)

    def configure_playlist(self):
        if dialogs.name_playlist(self, self.view) is not None:
            self.update_playlist_nav()
            self.rebuild()

    def delete_playlist(self):
        if dialogs.confirm_delete(self, self.playlists[self.view]):
            self.library.delete_playlist(self.view)
            self.update_playlist_nav()
            self.select_view("all")

    def play_playlist(self):
        if self.visible:
            self.player.play(self.visible[0], self.visible)
            self.refresh_playback()

    def track_menu(self, track):
        popup = Gtk.Menu()
        actions = [
            (tr("Редактировать трек"), lambda: self.edit_track(track)),
            (tr("Добавить в плейлист…"), lambda: self.add_to_playlist(track)),
        ]
        if isinstance(self.view, int):
            actions.append((tr("Убрать из плейлиста"), lambda: self.remove_from_playlist(track)))
        for caption, action in actions:
            item = Gtk.MenuItem(label=caption)
            item.connect("activate", lambda _, callback=action: callback())
            popup.append(item)
        popup.show_all()
        control = Gtk.MenuButton(label="⋯", popup=popup)
        control.get_style_context().add_class("favorite")
        control.get_accessible().set_name(tr("Действия с треком"))
        return control

    def add_to_playlist(self, track):
        playlist = dialogs.choose_playlist(self, track)
        if playlist is not None:
            added = self.library.add_to_playlist(playlist, track)
            self.update_playlist_nav()
            self.rebuild()
            self.set_status(tr("Трек добавлен в плейлист.") if added else tr("Трек уже есть в плейлисте."))

    def remove_from_playlist(self, track):
        self.library.remove_from_playlist(self.view, track)
        self.rebuild()

    def edit_track(self, track):
        if dialogs.edit_track(self, track):
            self.tracks = self.library.all()
            updated = next(item for item in self.tracks if item.key == track.key)
            self.player.update_track(updated)
            self.rebuild()
            self.refresh_playback()

    def select_view(self, view):
        self.view = view
        self.search.set_text("")
        self.rebuild()

    def rebuild(self):
        query = self.search.get_text().strip()
        names = {"all": tr("Все треки"), "favorites": tr("Избранное")} | self.playlists
        title = tr("Результаты поиска") if query else names.get(self.view, tr("Все треки"))
        self.page_title.set_text(title)
        self.playlist_actions.set_visible(isinstance(self.view, int))
        for key, nav in self.nav.items():
            active(nav, key == self.view)
        self.visible = self.library.browse(self.tracks, self.likes, self.view, query)
        self.count.set_text(tr('{count} в списке').format(count=len(self.visible)))
        self.table_head.set_visible(bool(self.visible))
        self.empty.set_text(
            tr("Ничего не найдено") if query else
            tr("Нажмите звёздочку рядом с треком, чтобы добавить его сюда.") if self.view == "favorites" else
            tr("Добавьте треки через меню ⋯ в медиатеке.") if isinstance(self.view, int) else
            tr("Добавьте аудиофайлы или папку с музыкой.")
        )
        new_library = self.view == "all" and not query and not self.tracks
        self.welcome.set_visible(new_library)
        self.empty.set_visible(not self.visible and not new_library)
        for row in self.track_list.get_children():
            self.track_list.remove(row)
        self.rows = []
        for index, track in enumerate(self.visible, start=1):
            row = self.track_row(track, index)
            self.track_list.add(row)
        self.track_list.show_all()
        self.highlight_rows()

    def track_row(self, track, index):
        row = Gtk.ListBoxRow()
        row.track = track
        row.index = index
        line = box(spacing=10, style="track")
        row.number = label(str(index).zfill(2), "track-index", 0.5)
        line.pack_start(self.column(row.number, 26), False, False, 0)
        line.pack_start(cover(track, 34), False, False, 0)
        names = box(True, 2)
        names.set_valign(Gtk.Align.CENTER)
        names.pack_start(label(track.title, "track-title"), False, False, 0)
        names.pack_start(label(track.display_artist, "muted"), False, False, 0)
        line.pack_start(names, True, True, 0)
        liked = track.path in self.likes
        star = button(tr("Убрать из избранного") if liked else tr("В избранное"),
                      lambda: self.like(track), "favorite", "starred-symbolic" if liked else "non-starred-symbolic")
        active(star, liked)
        line.pack_start(star, False, False, 0)
        line.pack_start(self.track_menu(track), False, False, 0)
        line.pack_start(self.column(label(clock(track.duration) if track.duration else "–", "time", 1), 42),
                        False, False, 0)
        row.add(line)
        self.rows.append(row)
        return row

    def activate_row(self, _, row):
        if row.track == self.player.current and self.player.loaded:
            self.player.toggle()
        else:
            self.player.play(row.track, self.visible)
        self.refresh_playback()

    def highlight_rows(self):
        for row in self.rows:
            selected = row.track == self.player.current
            active(row, selected)
            row.number.set_text("♫" if selected and self.player.playing else str(row.index).zfill(2))

    def refresh_playback(self):
        track = self.player.current
        artwork = self.embedded_art.get(track.key, "") if track else ""
        if self.player.loaded and track and not track.cover:
            self.request_artwork(track)
        signature = (track, artwork)
        if signature != self.displayed_track or not self.mini_art.get_children():
            self.displayed_track = signature
            for host, size in ((self.artwork, 188), (self.mini_art, 46)):
                for child in host.get_children():
                    host.remove(child)
                host.pack_start(cover(track, size, artwork), True, True, 0)
                host.show_all()
            for title in (self.now_title, self.mini_title):
                title.set_text(track.title if track else tr("Выберите трек"))
                title.set_tooltip_text(track.title if track else None)
            for artist in (self.now_artist, self.mini_artist):
                artist.set_text(track.display_artist if track else "")
        self.refresh_like()
        set_icon(self.play_button, "media-playback-pause-symbolic" if self.player.playing else
                 "media-playback-start-symbolic", tr("Пауза") if self.player.playing else tr("Воспроизвести"))
        active(self.shuffle_button, self.player.shuffle)
        repeat = self.player.repeat
        set_icon(self.repeat_button, "media-playlist-repeat-song-symbolic" if repeat == "one" else
                 "media-playlist-repeat-symbolic",
                 {"off": tr("Повтор выключен"), "all": tr("Повтор очереди"), "one": tr("Повтор трека")}[repeat])
        active(self.repeat_button, repeat != "off")
        self.play_button.set_sensitive(track is not None)
        self.highlight_rows()
        upcoming = self.player.upcoming
        signature = tuple(upcoming)
        if signature != self.queue_signature:
            self.queue_signature = signature
            self.queue_count.set_text(str(len(upcoming)))
            for child in self.queue_list.get_children():
                self.queue_list.remove(child)
            for item in upcoming[:5]:
                row = box(spacing=8, style="queue-row")
                row.pack_start(cover(item, 31), False, False, 0)
                names = box(True, 2)
                names.set_valign(Gtk.Align.CENTER)
                names.pack_start(label(item.title, "queue-title"), False, False, 0)
                names.pack_start(label(item.display_artist, "muted"), False, False, 0)
                row.pack_start(names, True, True, 0)
                self.queue_list.pack_start(row, False, False, 0)
            if len(upcoming) > 5:
                self.queue_list.pack_start(label(tr('Ещё в очереди: {count}').format(count=len(upcoming) - 5), "muted"), False, False, 0)
            if not upcoming:
                self.queue_list.pack_start(label(tr("Очередь пуста"), "muted"), False, False, 0)
            self.queue_list.show_all()
        self.revision = self.player.revision

    def like(self, track):
        self.library.toggle_favorite(track.path)
        self.likes = self.library.favorites()
        self.rebuild()
        self.refresh_like()

    def like_current(self):
        if self.player.current:
            self.like(self.player.current)

    def refresh_like(self):
        track = self.player.current
        liked = bool(track and track.path in self.likes)
        self.like_now.set_sensitive(track is not None)
        set_icon(self.like_now, "starred-symbolic" if liked else "non-starred-symbolic",
                 tr("Убрать из избранного") if liked else tr("В избранное"))
        active(self.like_now, liked)

    def begin_seek(self, *_):
        self.dragging_seek = True

    def finish_seek(self, *_):
        self.dragging_seek = False
        self.player.seek(self.seek.get_value())

    def seek_changed(self, scale):
        if not self.syncing and not self.dragging_seek:
            self.player.seek(scale.get_value())
        if self.dragging_seek:
            self.elapsed.set_text(clock(scale.get_value()))

    def volume_changed(self, scale):
        volume = scale.get_value()
        self.player.set_volume(volume / 100)
        icon = "muted" if volume == 0 else "low" if volume < 35 else "medium" if volume < 70 else "high"
        set_icon(self.volume_button, f"audio-volume-{icon}-symbolic",
                 tr("Включить звук") if volume == 0 else tr("Выключить звук"))

    def mute(self):
        if self.player.volume:
            self.before_mute = self.player.volume
            self.volume.set_value(0)
        else:
            self.volume.set_value(self.before_mute * 100)

    def request_artwork(self, track):
        if track.key in self.art_requests or track.key in self.embedded_art:
            return
        self.art_requests.add(track.key)
        task = self.executor.submit(embedded_cover, self.library.location / "embedded-art", track.path)
        task.add_done_callback(lambda future: GLib.idle_add(self.finish_artwork, track.key, future))

    def finish_artwork(self, key, task):
        if not self.closed:
            self.art_requests.discard(key)
            self.embedded_art[key] = task.result()
            if self.player.current and self.player.current.key == key:
                self.refresh_playback()
        return GLib.SOURCE_REMOVE

    def apply_mini_player(self):
        self.mini_enabled = self.library.setting("mini_player", "on") == "on"
        if not self.mini_enabled and self.mini_player:
            self.mini_player.hide()

    def apply_mini_appearance(self, appearance):
        appearance.save(self.library)
        self.mini_appearance = appearance
        self.apply_theme()
        if self.mini_player:
            self.mini_player.apply_appearance(appearance)

    def apply_mini_lock(self):
        if self.mini_player:
            self.mini_player.apply_lock()

    def reset_mini_position(self):
        save_position(self.library, None)
        if self.mini_player:
            self.mini_player.reset_position()

    def dismiss_mini_player(self):
        self.library.save_setting("mini_player", "off")
        self.apply_mini_player()

    def update_mini_player(self, position, duration):
        track = self.player.current
        if self.mini_enabled and self.player.loaded and track:
            if self.mini_player is None:
                self.mini_player = MiniPlayer(self, self.player, cover, self.dismiss_mini_player)
            self.mini_player.update(track, self.embedded_art.get(track.key, ""), position, duration, self.motion)
        elif self.mini_player:
            self.mini_player.hide()

    def tick(self):
        self.player.poll()
        self.frame = (self.frame + 1) % len(EQUALIZER)
        self.equalizer.set_text(EQUALIZER[self.frame] if self.motion and self.player.playing else "")
        if self.player.revision != self.revision:
            self.refresh_playback()
            if self.player.error:
                self.set_status(self.player.error)
        duration = self.player.duration()
        position = self.player.position()
        self.seek.set_sensitive(self.player.loaded and duration > 0)
        if not self.dragging_seek:
            self.syncing = True
            if self.seek.get_adjustment().get_upper() != max(1, duration):
                self.seek.set_range(0, max(1, duration))
            self.seek.set_value(min(position, duration))
            self.elapsed.set_text(clock(position))
            self.syncing = False
        self.duration.set_text(clock(duration))
        self.update_mini_player(position, duration)
        return GLib.SOURCE_CONTINUE

    def set_status(self, message):
        self.status.set_text(message)
        self.status.set_tooltip_text(message)
        self.status.set_visible(bool(message))

    def choose_files(self, folder=False):
        if self.importing:
            return
        action = Gtk.FileChooserAction.SELECT_FOLDER if folder else Gtk.FileChooserAction.OPEN
        dialog = Gtk.FileChooserNative.new(tr("Выберите папку") if folder else tr("Выберите аудиофайлы"),
                                           self, action, tr("Добавить"), tr("Отмена"))
        dialog.set_select_multiple(True)
        if not folder:
            audio = Gtk.FileFilter()
            audio.set_name(tr("Аудиофайлы"))
            for extension in sorted(FORMATS):
                audio.add_pattern("*" + extension)
                audio.add_pattern("*" + extension.upper())
            dialog.add_filter(audio)
        response = dialog.run()
        paths = dialog.get_filenames()
        dialog.destroy()
        if response == Gtk.ResponseType.ACCEPT and paths:
            self.importing = True
            self.set_status(tr("Читаем аудиофайлы…"))
            job = self.executor.submit(scan, paths, [track.path for track in self.tracks])
            job.add_done_callback(lambda future: GLib.idle_add(self.finish_import, future))

    def finish_import(self, job):
        if self.closed:
            return GLib.SOURCE_REMOVE
        self.importing = False
        try:
            tracks, failed = job.result()
        except OSError as error:
            self.set_status(tr('Не удалось прочитать папку · {error}').format(error=error))
            return GLib.SOURCE_REMOVE
        self.library.add(tracks)
        self.tracks = self.library.all()
        self.player.prime(self.tracks)
        if tracks:
            self.select_view("all")
        message = tr('Добавлено треков: {count}').format(count=len(tracks)) if tracks else tr("Новых аудиофайлов нет")
        if failed:
            message += tr(' · Ошибок чтения: {count}').format(count=len(failed))
        self.set_status(message)
        return GLib.SOURCE_REMOVE

    def resized(self, _, allocation):
        self.details_scroll.set_visible(allocation.width >= 1015)

    def key_pressed(self, _, event):
        if self.startup:
            if event.keyval == Gdk.KEY_Escape:
                self.startup.dismiss()
            return True
        control = event.state & Gdk.ModifierType.CONTROL_MASK
        if control and event.keyval == Gdk.KEY_f:
            self.search.grab_focus()
            return True
        if control and event.keyval == Gdk.KEY_o:
            self.choose_files()
            return True
        if event.keyval == Gdk.KEY_space and not isinstance(self.get_focus(), (Gtk.Entry, Gtk.Button, Gtk.Scale)):
            self.player.toggle()
            return True
        return False

    def destroyed(self, *_):
        self.closed = True
        if self.mini_player:
            self.mini_player.destroy()
        GLib.source_remove(self.timeout_id)
        self.executor.shutdown(wait=False, cancel_futures=True)


def run(library, player):
    if not Gtk.init_check()[0]:
        raise RuntimeError(tr("Графическая сессия недоступна. Запустите aurelin --tui в терминале."))
    player.enable_spectrum()
    GLib.set_application_name("Aurelin")
    app = Gtk.Application(application_id="io.github.festw099.Aurelin", flags=Gio.ApplicationFlags.NON_UNIQUE)

    def activate_window(application):
        window = application.get_active_window()
        if window is None:
            css = Gtk.CssProvider()
            Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), css,
                                                      Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
            window = Window(application, library, player, css)
            window.show_all()
            window.rebuild()
        window.present()

    app.connect("activate", activate_window)
    app.run([])
