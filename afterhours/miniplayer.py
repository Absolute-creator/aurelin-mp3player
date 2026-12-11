"""Always-on-top playback bar with optional manual placement."""

from gi.repository import Gdk, GLib, Gtk

from .i18n import translate as tr
from .bar_preferences import load_position, save_position
from .desktop_widgets import box, button, label, set_icon
from .visualizer import Visualizer


class MiniPlayer(Gtk.Window):
    def __init__(self, owner, player, cover_widget, disable):
        super().__init__(application=owner.get_application(), title=tr("Aurelin · Мини-плеер"))
        self.owner = owner
        self.player = player
        self.cover_widget = cover_widget
        self.cached_track = None
        self.area = None
        self.playing = None
        self.motion = True
        self.timer = None
        self.drag = None
        self.drag_target = None
        self.position = load_position(owner.library)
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

        self.card = box(True, 7, "mini-card")
        self.add(self.card)
        row = box(spacing=4)
        self.card.pack_start(row, False, False, 0)
        handle = Gtk.EventBox(visible_window=False, above_child=True)
        handle.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK |
                          Gdk.EventMask.POINTER_MOTION_MASK)
        handle.connect("button-press-event", self.begin_drag)
        handle.connect("motion-notify-event", self.move_drag)
        handle.connect("button-release-event", self.end_drag)
        handle.connect("grab-broken-event", self.end_drag)
        self.handle = handle
        content = box(spacing=7)
        handle.add(content)
        row.pack_start(handle, True, True, 0)
        self.artwork = box()
        content.pack_start(self.artwork, False, False, 0)
        labels = box(True, 3)
        labels.set_valign(Gtk.Align.CENTER)
        self.title = label("", "mini-title")
        self.artist = label("", "muted")
        labels.pack_start(self.title, False, False, 0)
        labels.pack_start(self.artist, False, False, 0)
        content.pack_start(labels, True, True, 0)

        self.visualizer = Visualizer()
        self.visualizer.set_valign(Gtk.Align.CENTER)
        content.pack_start(self.visualizer, False, False, 0)

        self.toggle = button(tr("Пауза"), self.player.toggle, "icon-button", "media-playback-pause-symbolic")
        self.lock = button(tr("Зафиксировать"), self.toggle_locked, "icon-button", "changes-allow-symbolic")
        dismiss = button(tr("Скрыть мини-плеер"), disable, "icon-button", "window-close-symbolic")
        for control in (self.toggle, self.lock, dismiss):
            control.set_valign(Gtk.Align.CENTER)
            control.set_can_focus(False)
            row.pack_start(control, False, False, 0)

        self.progress = Gtk.ProgressBar()
        self.progress.set_no_show_all(True)
        self.progress.get_accessible().set_name(tr("Прогресс трека"))
        self.card.pack_start(self.progress, False, False, 0)
        self.connect("delete-event", lambda *_: (disable(), True)[1])
        self.connect("map", self.start_animation)
        self.connect("unmap", self.stop_animation)
        self.apply_appearance(owner.mini_appearance)
        self.apply_lock()

    def apply_appearance(self, appearance):
        self.appearance = appearance
        self.card.set_size_request(appearance.width, -1)
        self.visualizer.set_size_request(72 if appearance.width < 380 else 88, max(34, appearance.cover - 4))
        self.visualizer.set_style(appearance.style)
        self.progress.set_visible(appearance.progress)
        self.area = None
        if self.get_visible():
            self.resize(1, 1)

    def toggle_locked(self):
        self.owner.library.save_setting("mini_locked", "off" if self.locked else "on")
        self.apply_lock()

    def apply_lock(self):
        self.locked = self.owner.library.setting("mini_locked", "on") == "on"
        if self.locked:
            set_icon(self.lock, "changes-prevent-symbolic", tr("Разблокировать перемещение"))
            self.handle.set_tooltip_text(tr("Положение зафиксировано"))
        else:
            set_icon(self.lock, "changes-allow-symbolic", tr("Зафиксировать положение"))
            self.handle.set_tooltip_text(tr("Перетащите мини-плеер за эту область"))

    def begin_drag(self, _, event):
        if self.locked or event.button != 1 or self.drag is not None:
            return False
        if self.get_display().__gtype__.name == "GdkX11Display":
            x, y = self.get_position()
            self.drag = (x, y, event.x_root, event.y_root)
        else:
            self.begin_move_drag(1, int(event.x_root), int(event.y_root), event.time)
        return True

    def move_drag(self, _, event):
        if self.drag is None:
            return False
        x, y, pointer_x, pointer_y = self.drag
        self.drag_target = (x + round(event.x_root - pointer_x), y + round(event.y_root - pointer_y))
        self.move(*self.drag_target)
        return True

    def end_drag(self, *_):
        if self.drag is None:
            return False
        if self.drag_target is not None:
            self.position = self.drag_target
            save_position(self.owner.library, self.position)
        self.drag = self.drag_target = None
        self.area = None
        return True

    def reset_position(self):
        self.position = None
        self.area = None
        if self.get_visible():
            self.anchor()

    def start_animation(self, *_):
        self.timer = GLib.timeout_add(33, self.animate)

    def stop_animation(self, *_):
        if self.timer is not None:
            GLib.source_remove(self.timer)
            self.timer = None
        self.end_drag()

    def animate(self):
        self.visualizer.advance(self.player.spectrum, self.motion and self.player.playing)
        return GLib.SOURCE_CONTINUE

    def update(self, track, artwork, position, duration, motion):
        self.motion = motion
        signature = (track, artwork, self.appearance.cover)
        if signature != self.cached_track:
            self.cached_track = signature
            for child in self.artwork.get_children():
                self.artwork.remove(child)
            widget = self.cover_widget(track, self.appearance.cover, artwork)
            self.artwork.pack_start(widget, False, False, 0)
            self.artwork.show_all()
            self.title.set_text(track.title)
            self.title.set_tooltip_text(track.title)
            self.artist.set_text(track.display_artist)
            self.artist.set_tooltip_text(track.display_artist)
        if self.playing != self.player.playing:
            self.playing = self.player.playing
            set_icon(self.toggle, "media-playback-pause-symbolic" if self.playing else "media-playback-start-symbolic",
                     tr("Пауза") if self.playing else tr("Воспроизвести"))
        self.progress.set_fraction(min(1., max(0., position / duration)) if duration else 0.)
        if not self.get_visible():
            self.show_all()
            self.area = None
        self.anchor()

    def anchor(self):
        if self.drag is not None:
            return
        display = self.get_display()
        parent = self.owner.get_window()
        width, height = self.get_size()
        if self.position is not None:
            x, y = self.position
            monitor = display.get_monitor_at_point(x + width // 2, y + height // 2)
        else:
            monitor = display.get_monitor_at_window(parent) if parent else display.get_primary_monitor()
        if monitor is None:
            return
        work = monitor.get_workarea()
        area = (work.x, work.y, work.width, work.height, width, height, self.position)
        if area == self.area:
            return
        self.area = area
        right = work.x + max(0, work.width - width)
        bottom = work.y + max(0, work.height - height)
        if self.position is None:
            x, y = right - 18, bottom - 18
        self.move(max(work.x, min(x, right)), max(work.y, min(y, bottom)))
