"""Library artwork and the short, skippable launch greeting."""

from math import sin, pi

import cairo
from gi.repository import Gdk, GLib, Gtk

from .desktop_widgets import box, label
from .i18n import translate as tr
from .prism import mark


def theme_color(widget, name, fallback):
    found, color = widget.get_style_context().lookup_color(name)
    return (color.red, color.green, color.blue) if found else fallback


class LibraryBackdrop(Gtk.DrawingArea):
    def __init__(self):
        super().__init__()
        self.set_size_request(-1, 106)
        self.connect("draw", self.render)

    def render(self, _, cr):
        width, height = self.get_allocated_width(), self.get_allocated_height()
        accent = theme_color(self, "mint", (.85, .85, .85))
        tint = theme_color(self, "tint", (.58, .58, .58))
        left = 43
        glow = cairo.RadialGradient(left, height * .47, 10, left, height * .47, min(width, 256))
        glow.add_color_stop_rgba(0, *accent, .18)
        glow.add_color_stop_rgba(.55, *tint, .065)
        glow.add_color_stop_rgba(1, *tint, 0)
        cr.set_source(glow)
        cr.paint()

        trace = cairo.LinearGradient(left, 0, width, 0)
        trace.add_color_stop_rgba(0, *accent, .34)
        trace.add_color_stop_rgba(.35, *tint, .12)
        trace.add_color_stop_rgba(1, *tint, 0)
        cr.set_source(trace)
        cr.set_line_width(1)
        for offset in (0, 7):
            cr.move_to(left, height / 2)
            cr.curve_to(left + 54, height / 2, left + 69, height - 15 - offset, left + 156, height - 1 - offset)
            cr.line_to(width, height - 1 - offset)
            cr.stroke()
        return False


class Startup(Gtk.Revealer):
    hold_ms = 1150
    fade_ms = 260

    def __init__(self):
        super().__init__(transition_type=Gtk.RevealerTransitionType.CROSSFADE,
                         transition_duration=self.fade_ms)
        self.finished = False
        self.frame_id = None
        self.started = None
        self.progress = 0.
        stage = Gtk.EventBox()
        stage.get_style_context().add_class("startup")
        stage.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
        stage.set_tooltip_text(tr("Пропустить приветствие"))
        stage.connect("button-press-event", self.skip)
        self.add(stage)

        center = box(True, 9)
        center.set_halign(Gtk.Align.CENTER)
        center.set_valign(Gtk.Align.CENTER)
        stage.add(center)
        self.canvas = Gtk.DrawingArea()
        self.canvas.set_size_request(190, 156)
        self.canvas.connect("draw", self.render)
        center.pack_start(self.canvas, False, False, 0)
        self.copy = box(True, 9)
        self.copy.pack_start(label("Aurelin", "startup-title", .5), False, False, 0)
        self.copy.pack_start(label(tr("Добро пожаловать"), "startup-note", .5), False, False, 0)
        self.copy.set_opacity(0.)
        center.pack_start(self.copy, False, False, 0)

        self.connect("map", self.begin)
        self.connect("notify::child-revealed", self.finish_transition)
        self.set_reveal_child(True)

    def begin(self, *_):
        self.started = GLib.get_monotonic_time()
        self.frame_id = self.add_tick_callback(self.animate)

    def animate(self, *_):
        elapsed_ms = (GLib.get_monotonic_time() - self.started) / 1000
        self.progress = min(1., elapsed_ms / 850)
        self.copy.set_opacity(max(0., min(1., (self.progress - .2) / .56)))
        self.canvas.queue_draw()
        if elapsed_ms >= self.hold_ms:
            self.frame_id = None
            self.dismiss()
            return GLib.SOURCE_REMOVE
        return GLib.SOURCE_CONTINUE

    def render(self, canvas, cr):
        width, height = canvas.get_allocated_width(), canvas.get_allocated_height()
        progress = self.progress
        lift = 1 - (1 - progress) ** 3
        cr.translate(width / 2, height / 2 + 11 * (1 - lift))
        accent = theme_color(canvas, "mint", (.87, .87, .87))
        tint = theme_color(canvas, "tint", (.62, .62, .62))
        for index, direction in enumerate((-1, 1)):
            reach = (34 + 59 * lift) * direction
            cr.set_line_width(1 + .6 * sin(pi * progress))
            gradient = cairo.LinearGradient(0, 0, reach, 0)
            gradient.add_color_stop_rgba(0, *accent, .58 * lift)
            gradient.add_color_stop_rgba(1, *tint, 0)
            cr.set_source(gradient)
            cr.move_to(0, 14)
            cr.curve_to(reach * .38, 17, reach * .64, -21 + index * 6, reach, -37 + index * 13)
            cr.stroke()
        size = 100 + 35 * lift
        cr.translate(-size / 2, -size / 2)
        mark(cr, size, min(1., .16 + 1.15 * lift))
        return False

    def skip(self, *_):
        self.dismiss()
        return True

    def dismiss(self):
        if self.finished:
            return
        self.finished = True
        if self.frame_id is not None:
            self.remove_tick_callback(self.frame_id)
            self.frame_id = None
        if self.get_child_revealed():
            self.set_reveal_child(False)
        else:
            self.destroy()

    def finish_transition(self, *_):
        if self.finished and not self.get_child_revealed():
            self.destroy()
