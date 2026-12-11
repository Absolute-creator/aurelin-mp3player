"""The native GTK desktop interface."""

from concurrent.futures import ThreadPoolExecutor

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk, Pango

from .library import ASSETS, FORMATS, clock, filtered, scan


def box(vertical=False, spacing=0, style=""):
    widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL if vertical else Gtk.Orientation.HORIZONTAL,
                     spacing=spacing)
    if style:
        widget.get_style_context().add_class(style)
    return widget


def label(text="", style="", align=0):
    widget = Gtk.Label(label=text, xalign=align)
    widget.set_ellipsize(Pango.EllipsizeMode.END)
    if style:
        widget.get_style_context().add_class(style)
    return widget


def button(text, action, style="", icon=None):
    widget = Gtk.Button(label=text) if icon is None else Gtk.Button()
    if icon:
        set_icon(widget, icon, text)
    widget.connect("clicked", lambda *_: action())
    if style:
        widget.get_style_context().add_class(style)
    return widget


def set_icon(widget, icon, description):
    widget.set_image(Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.BUTTON))
    widget.set_tooltip_text(description)
    widget.get_accessible().set_name(description)


def active(widget, state):
    context = widget.get_style_context()
    (context.add_class if state else context.remove_class)("active")


def cover(track, size):
    widget = box(style="cover")
    if track and track.demo:
        widget.get_style_context().add_class(f"cover-{track.demo}")
    else:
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
    def __init__(self, app, library, player):
        super().__init__(application=app, title="After Hours")
        self.set_default_size(1250, 800)
        self.set_icon_from_file(str(ASSETS / "icon.png"))
        self.set_size_request(725, 590)
        self.library = library
        self.player = player
        self.tracks = library.all()
        self.likes = library.favorites()
        self.view = "all"
        self.visible = []
        self.rows = []
        self.nav = {}
        self.revision = -1
        self.displayed_track = None
        self.queue_signature = None
        self.syncing = False
        self.dragging_seek = False
        self.closed = False
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.importing = False

        self.get_style_context().add_class("app")
        header = Gtk.HeaderBar(show_close_button=True)
        header.set_custom_title(label("After Hours", "window-title", 0.5))
        self.set_titlebar(header)

        root = box(True)
        self.add(root)
        columns = box()
        root.pack_start(columns, True, True, 0)
        columns.pack_start(self.sidebar(), False, False, 0)
        columns.pack_start(self.main_panel(), True, True, 0)
        self.details_scroll = scroller(self.details())
        self.details_scroll.set_size_request(226, -1)
        self.details_scroll.get_style_context().add_class("details-scroll")
        columns.pack_start(self.details_scroll, False, False, 0)
        root.pack_start(self.transport(), False, False, 0)

        self.connect("size-allocate", self.resized)
        self.connect("key-press-event", self.key_pressed)
        self.connect("destroy", self.destroyed)
        self.timeout_id = GLib.timeout_add(130, self.tick)
        self.rebuild()
        self.refresh_playback()

    def sidebar(self):
        panel = box(True, 0, "sidebar")
        panel.set_size_request(195, -1)
        brand = box(spacing=10, style="brand")
        mark = Gtk.Image.new_from_file(str(ASSETS / "mark.png"))
        brand.pack_start(mark, False, False, 0)
        name = box(True, 2)
        name.set_valign(Gtk.Align.CENTER)
        name.pack_start(label("After Hours", "brand-name"), False, False, 0)
        name.pack_start(label("Музыкальный плеер", "brand-note"), False, False, 0)
        brand.pack_start(name, True, True, 0)
        panel.pack_start(brand, False, False, 0)

        panel.pack_start(label("МЕДИАТЕКА", "nav-caption"), False, False, 0)
        for key, title, icon in (
            ("all", "Все треки", "audio-x-generic-symbolic"),
            ("favorites", "Избранное", "starred-symbolic"),
            ("demo", "Night Drive", "media-optical-symbolic"),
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

        add = button("+  Добавить папку", lambda: self.choose_files(True), "folder")
        panel.pack_end(add, False, False, 0)
        return panel

    def main_panel(self):
        panel = box(True, style="main")
        toolbar = box(spacing=12, style="toolbar")
        self.page_title = label("Все треки", "page-title")
        toolbar.pack_start(self.page_title, True, True, 0)
        self.search = Gtk.SearchEntry(placeholder_text="Поиск музыки")
        self.search.set_width_chars(17)
        self.search.connect("search-changed", lambda *_: self.rebuild())
        toolbar.pack_start(self.search, False, False, 0)
        self.import_button = button("+  Файлы", self.choose_files, "secondary")
        toolbar.pack_start(self.import_button, False, False, 0)
        panel.pack_start(toolbar, False, False, 0)

        content = box(True, style="main-content")
        content.pack_start(self.hero(), False, False, 0)
        self.status = label("", "notice")
        self.status.set_no_show_all(True)
        content.pack_start(self.status, False, False, 0)

        listing = box(True, 0, "listing")
        title_line = box(style="listing-title")
        self.list_title = label("Треки", "section-title")
        title_line.pack_start(self.list_title, True, True, 0)
        self.count = label("", "muted", 1)
        title_line.pack_end(self.count, False, False, 0)
        listing.pack_start(title_line, False, False, 0)

        self.table_head = box(spacing=10, style="table-head")
        self.table_head.pack_start(self.column(label("#", align=0.5), 26), False, False, 0)
        self.table_head.pack_start(label("НАЗВАНИЕ"), True, True, 0)
        self.table_head.pack_end(self.column(label("ВРЕМЯ", align=1), 81), False, False, 0)
        listing.pack_start(self.table_head, False, False, 0)

        self.track_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self.track_list.get_style_context().add_class("tracks")
        self.track_list.connect("row-activated", self.activate_row)
        listing.pack_start(self.track_list, False, False, 0)
        self.empty = label("", "empty", 0.5)
        self.empty.set_no_show_all(True)
        listing.pack_start(self.empty, False, False, 0)
        content.pack_start(listing, False, False, 0)
        panel.pack_start(scroller(content), True, True, 0)
        return panel

    def hero(self):
        self.banner = box(True, style="hero")
        self.banner.set_no_show_all(True)
        self.banner.set_size_request(-1, 237)
        details = box(True, 6, "hero-copy")
        details.set_valign(Gtk.Align.CENTER)
        details.pack_start(label("ДЕМО-ПЛЕЙЛИСТ", "eyebrow"), False, False, 0)
        details.pack_start(label("Night Drive", "hero-title"), False, False, 0)
        details.pack_start(label("Электронные зарисовки\nдля позднего вечера.", "hero-note"), False, False, 0)
        actions = box(spacing=8, style="hero-actions")
        actions.pack_start(button("▶    Слушать микс", self.play_demo, "accent"), False, False, 0)
        details.pack_start(actions, False, False, 0)
        self.banner.pack_start(details, True, True, 0)
        details.show_all()
        return self.banner

    def details(self):
        panel = box(True, 0, "details")
        panel.set_size_request(226, -1)
        panel.pack_start(label("Сейчас играет", "section-title"), False, False, 0)

        self.artwork = box(True, style="artwork")
        panel.pack_start(self.artwork, False, False, 0)
        self.now_title = label("Выберите трек", "now-title")
        self.now_artist = label("", "muted")
        panel.pack_start(self.now_title, False, False, 0)
        panel.pack_start(self.now_artist, False, False, 0)
        panel.pack_start(Gtk.Separator(), False, False, 0)
        queue_head = box()
        queue_head.pack_start(label("Далее", "section-title"), True, True, 0)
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
        self.mini_title = label("Выберите трек", "track-title")
        self.mini_artist = label("", "muted")
        titles.pack_start(self.mini_title, False, False, 0)
        titles.pack_start(self.mini_artist, False, False, 0)
        left.pack_start(titles, True, True, 0)
        self.like_now = button("В избранное", self.like_current, "icon-button", "non-starred-symbolic")
        left.pack_end(self.like_now, False, False, 0)
        panel.pack_start(left, False, False, 0)

        center = box(True, 7)
        controls = box(spacing=9)
        controls.set_halign(Gtk.Align.CENTER)
        self.shuffle_button = button("Перемешать", self.player.toggle_shuffle, "icon-button",
                                     "media-playlist-shuffle-symbolic")
        self.play_button = button("Воспроизвести", self.player.toggle, "play",
                                  "media-playback-start-symbolic")
        self.repeat_button = button("Повтор выключен", self.player.cycle_repeat, "icon-button",
                                    "media-playlist-repeat-symbolic")
        for control in (
            self.shuffle_button,
            button("Предыдущий трек", self.player.previous, "icon-button", "media-skip-backward-symbolic"),
            self.play_button,
            button("Следующий трек", self.player.next, "icon-button", "media-skip-forward-symbolic"),
            self.repeat_button,
        ):
            controls.pack_start(control, False, False, 0)
        center.pack_start(controls, False, False, 0)

        timing = box(spacing=10)
        self.elapsed = label("0:00", "time", 1)
        self.duration = label("0:00", "time")
        self.seek = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 1, 0.01)
        self.seek.set_draw_value(False)
        self.seek.set_tooltip_text("Позиция воспроизведения")
        self.seek.get_accessible().set_name("Позиция воспроизведения")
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
        self.volume_button = button("Выключить звук", self.mute, "icon-button", "audio-volume-high-symbolic")
        right.pack_start(self.volume_button, False, False, 0)
        self.volume = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        self.volume.set_draw_value(False)
        self.volume.get_accessible().set_name("Громкость")
        self.volume.set_value(round(self.player.volume * 100))
        self.volume.connect("value-changed", self.volume_changed)
        right.pack_start(self.volume, True, True, 0)
        panel.pack_start(right, False, False, 0)
        self.before_mute = .75
        self.volume_changed(self.volume)
        return panel

    def select_view(self, view):
        self.view = view
        self.search.set_text("")
        self.rebuild()

    def rebuild(self):
        query = self.search.get_text().strip()
        names = {"all": "Все треки", "favorites": "Избранное", "demo": "Night Drive"}
        self.page_title.set_text(names[self.view])
        for key, nav in self.nav.items():
            active(nav, key == self.view)
        self.banner.show_all()
        self.banner.set_visible(self.view != "favorites" and not query and any(t.demo for t in self.tracks))
        self.visible = filtered(self.tracks, self.likes, self.view, query)
        self.list_title.set_text("Результаты поиска" if query else "Треки")
        self.count.set_text(f"{len(self.visible)} в списке")
        self.table_head.set_visible(bool(self.visible))
        self.empty.set_text(
            "Ничего не найдено" if query else
            "Нажмите звёздочку рядом с треком, чтобы добавить его сюда." if self.view == "favorites" else
            "Добавьте аудиофайлы или папку с музыкой."
        )
        self.empty.set_visible(not self.visible)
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
        names.pack_start(label(track.artist, "muted"), False, False, 0)
        line.pack_start(names, True, True, 0)
        liked = track.path in self.likes
        star = button("Убрать из избранного" if liked else "В избранное",
                      lambda: self.like(track), "favorite", "starred-symbolic" if liked else "non-starred-symbolic")
        active(star, liked)
        line.pack_start(star, False, False, 0)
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

    def play_demo(self):
        tracks = filtered(self.tracks, self.likes, "demo")
        if tracks:
            self.player.play(tracks[0], tracks)
            self.refresh_playback()

    def highlight_rows(self):
        for row in self.rows:
            selected = row.track == self.player.current
            active(row, selected)
            row.number.set_text("♫" if selected and self.player.playing else str(row.index).zfill(2))

    def refresh_playback(self):
        track = self.player.current
        if track != self.displayed_track or not self.mini_art.get_children():
            self.displayed_track = track
            for host, size in ((self.artwork, 188), (self.mini_art, 46)):
                for child in host.get_children():
                    host.remove(child)
                host.pack_start(cover(track, size), True, True, 0)
                host.show_all()
            for title in (self.now_title, self.mini_title):
                title.set_text(track.title if track else "Выберите трек")
                title.set_tooltip_text(track.title if track else None)
            for artist in (self.now_artist, self.mini_artist):
                artist.set_text(track.artist if track else "")
        self.refresh_like()
        set_icon(self.play_button, "media-playback-pause-symbolic" if self.player.playing else
                 "media-playback-start-symbolic", "Пауза" if self.player.playing else "Воспроизвести")
        active(self.shuffle_button, self.player.shuffle)
        repeat = self.player.repeat
        set_icon(self.repeat_button, "media-playlist-repeat-song-symbolic" if repeat == "one" else
                 "media-playlist-repeat-symbolic",
                 {"off": "Повтор выключен", "all": "Повтор очереди", "one": "Повтор трека"}[repeat])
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
                names.pack_start(label(item.artist, "muted"), False, False, 0)
                row.pack_start(names, True, True, 0)
                self.queue_list.pack_start(row, False, False, 0)
            if len(upcoming) > 5:
                self.queue_list.pack_start(label(f"Ещё в очереди: {len(upcoming) - 5}", "muted"), False, False, 0)
            if not upcoming:
                self.queue_list.pack_start(label("Очередь пуста", "muted"), False, False, 0)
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
                 "Убрать из избранного" if liked else "В избранное")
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
                 "Включить звук" if volume == 0 else "Выключить звук")

    def mute(self):
        if self.player.volume:
            self.before_mute = self.player.volume
            self.volume.set_value(0)
        else:
            self.volume.set_value(self.before_mute * 100)

    def tick(self):
        self.player.poll()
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
        return GLib.SOURCE_CONTINUE

    def set_status(self, message):
        self.status.set_text(message)
        self.status.set_tooltip_text(message)
        self.status.set_visible(bool(message))

    def choose_files(self, folder=False):
        if self.importing:
            return
        action = Gtk.FileChooserAction.SELECT_FOLDER if folder else Gtk.FileChooserAction.OPEN
        dialog = Gtk.FileChooserNative.new("Выберите папку" if folder else "Выберите аудиофайлы",
                                           self, action, "Добавить", "Отмена")
        dialog.set_select_multiple(True)
        if not folder:
            audio = Gtk.FileFilter()
            audio.set_name("Аудиофайлы")
            for extension in sorted(FORMATS):
                audio.add_pattern("*" + extension)
                audio.add_pattern("*" + extension.upper())
            dialog.add_filter(audio)
        response = dialog.run()
        paths = dialog.get_filenames()
        dialog.destroy()
        if response == Gtk.ResponseType.ACCEPT and paths:
            self.importing = True
            self.set_status("Читаем аудиофайлы…")
            job = self.executor.submit(scan, paths, [track.path for track in self.tracks])
            job.add_done_callback(lambda future: GLib.idle_add(self.finish_import, future))

    def finish_import(self, job):
        if self.closed:
            return GLib.SOURCE_REMOVE
        self.importing = False
        try:
            tracks, failed = job.result()
        except OSError as error:
            self.set_status(f"Не удалось прочитать папку · {error}")
            return GLib.SOURCE_REMOVE
        self.library.add(tracks)
        self.tracks = self.library.all()
        self.player.prime(self.tracks)
        if tracks:
            self.select_view("all")
        message = f"Добавлено треков: {len(tracks)}" if tracks else "Новых аудиофайлов нет"
        if failed:
            message += f" · Ошибок чтения: {len(failed)}"
        self.set_status(message)
        return GLib.SOURCE_REMOVE

    def resized(self, _, allocation):
        self.details_scroll.set_visible(allocation.width >= 1015)

    def key_pressed(self, _, event):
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
        GLib.source_remove(self.timeout_id)
        self.executor.shutdown(wait=False, cancel_futures=True)


def run(library, player):
    if not Gtk.init_check()[0]:
        raise RuntimeError("Графическая сессия недоступна. Запустите after-hours --tui в терминале.")
    GLib.set_application_name("After Hours")
    app = Gtk.Application(application_id="io.github.festw099.AfterHours", flags=Gio.ApplicationFlags.NON_UNIQUE)

    def activate_window(application):
        window = application.get_active_window()
        if window is None:
            css = Gtk.CssProvider()
            css.load_from_path(str(ASSETS / "desktop.css"))
            Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), css,
                                                      Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
            window = Window(application, library, player)
            window.show_all()
            window.rebuild()
        window.present()

    app.connect("activate", activate_window)
    app.run([])
