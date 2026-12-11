"""A companion window anchored to the desktop work area during playback."""

from gi.repository import Gdk, GLib, Gtk

from .desktop_widgets import box, button, label, set_icon


class MiniPlayer(Gtk.Window):
    def __init__(self, owner, player, cover_widget, disable):
        super().__init__(application=owner.get_application(), title="Aurelin · Мини-плеер")
        self.owner = owner
        self.player = player
        self.cover_widget = cover_widget
        self.cached_track = None
        self.area = None
        self.playing = None
        self.motion = True
        self.timer = None
        self.set_decorated(False)
        self.set_resizable(False)
        self.set_type_hint(Gdk.WindowTypeHint.UTILITY)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_accept_focus(False)
        self.set_focus_on_map(False)
        self.set_keep_above(True)
        self.stick()
        visual = self.get_screen().get_rgba_visual()
        if visual:
            self.set_visual(visual)
        self.get_style_context().add_class("mini-player")

        card = box(True, 7, "mini-card")
        card.set_size_request(352, -1)
        self.add(card)
        row = box(spacing=10)
        card.pack_start(row, False, False, 0)
        self.artwork = box()
        row.pack_start(self.artwork, False, False, 0)
        labels = box(True, 3)
        labels.set_valign(Gtk.Align.CENTER)
        self.title = label("", "mini-title")
        self.artist = label("", "muted")
        labels.pack_start(self.title, False, False, 0)
        labels.pack_start(self.artist, False, False, 0)
        row.pack_start(labels, True, True, 0)

        wave = box(spacing=3, style="mini-wave")
        wave.set_valign(Gtk.Align.CENTER)
        self.levels = []
        for _ in range(7):
            level = Gtk.LevelBar.new_for_interval(0, 1)
            level.set_orientation(Gtk.Orientation.VERTICAL)
            level.set_inverted(True)
            level.set_size_request(4, 25)
            level.set_value(.13)
            wave.pack_start(level, False, False, 0)
            self.levels.append(level)
        row.pack_start(wave, False, False, 0)

        self.toggle = button("Пауза", self.player.toggle, "icon-button", "media-playback-pause-symbolic")
        dismiss = button("Скрыть мини-плеер", disable, "icon-button", "window-close-symbolic")
        for control in (self.toggle, dismiss):
            control.set_valign(Gtk.Align.CENTER)
            control.set_can_focus(False)
            row.pack_start(control, False, False, 0)

        self.progress = Gtk.ProgressBar()
        self.progress.get_accessible().set_name("Прогресс трека")
        card.pack_start(self.progress, False, False, 0)
        self.connect("delete-event", lambda *_: (disable(), True)[1])
        self.connect("map", self.start_animation)
        self.connect("unmap", self.stop_animation)

    def start_animation(self, *_):
        self.timer = GLib.timeout_add(40, self.animate)

    def stop_animation(self, *_):
        if self.timer is not None:
            GLib.source_remove(self.timer)
            self.timer = None

    def animate(self):
        spectrum = self.player.spectrum if self.motion and self.player.playing else ()
        for index, level in enumerate(self.levels):
            pair = spectrum[index * 2 + 1:index * 2 + 3]
            target = max(.13, max(pair, default=0.))
            current = level.get_value()
            level.set_value(current + (target - current) * (.58 if target > current else .24))
        return GLib.SOURCE_CONTINUE

    def update(self, track, artwork, position, duration, motion):
        self.motion = motion
        signature = (track, artwork)
        if signature != self.cached_track:
            self.cached_track = signature
            for child in self.artwork.get_children():
                self.artwork.remove(child)
            self.artwork.pack_start(self.cover_widget(track, 46, artwork), False, False, 0)
            self.artwork.show_all()
            self.title.set_text(track.title)
            self.title.set_tooltip_text(track.title)
            self.artist.set_text(track.artist)
            self.artist.set_tooltip_text(track.artist)
        if self.playing != self.player.playing:
            self.playing = self.player.playing
            set_icon(self.toggle, "media-playback-pause-symbolic" if self.playing else "media-playback-start-symbolic",
                     "Пауза" if self.playing else "Воспроизвести")
        self.progress.set_fraction(min(1., max(0., position / duration)) if duration else 0.)
        if not self.get_visible():
            self.show_all()
            self.area = None
        self.anchor()

    def anchor(self):
        display = self.get_display()
        parent = self.owner.get_window()
        monitor = display.get_monitor_at_window(parent) if parent else display.get_primary_monitor()
        if monitor is None:
            return
        work = monitor.get_workarea()
        width, height = self.get_size()
        area = (work.x, work.y, work.width, work.height, width, height)
        if area != self.area:
            self.area = area
            self.move(work.x + max(0, work.width - width - 18), work.y + max(0, work.height - height - 18))
