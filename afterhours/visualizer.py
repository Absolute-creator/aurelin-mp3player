"""Small Cairo visualizers, driven by the playback spectrum."""

from math import cos, exp, pi, sin, tau

import cairo
import gi

gi.require_foreign("cairo")
from gi.repository import Gtk

from .bar_preferences import STYLES
from .i18n import translate as tr

WIDTH, HEIGHT = 88, 44
CENTER = (44, 22)
BANDS = ((0, 1), (1, 3), (3, 5), (5, 9), (9, 15), (15, 23), (23, 36))


def color(cr, rgba, alpha=1):
    cr.set_source_rgba(*rgba[:3], rgba[3] * alpha)


def circle(cr, x, y, radius):
    cr.new_sub_path()
    cr.arc(x, y, radius, 0, tau)


def rounded(cr, x, y, width, height, radius):
    radius = min(width / 2, height / 2, radius)
    cr.new_sub_path()
    for cx, cy, angle in (
        (x + width - radius, y + radius, -pi / 2), (x + width - radius, y + height - radius, 0),
        (x + radius, y + height - radius, pi / 2), (x + radius, y + radius, pi),
    ):
        cr.arc(cx, cy, radius, angle, angle + pi / 2)
    cr.close_path()


def line(cr, points):
    cr.move_to(*points[0])
    for point in points[1:]:
        cr.line_to(*point)
    cr.stroke()


def spectrum(cr, bands, phase, accents):
    for index, value in enumerate(bands):
        x = 10 + index * 10
        color(cr, accents[1], .23)
        rounded(cr, x, 6, 6, 32, 3)
        cr.fill()
        height = 4 + value * 28
        color(cr, accents[0], .67 + value * .33)
        rounded(cr, x, 38 - height, 6, height, 3)
        cr.fill()


def vinyl(cr, bands, phase, accents):
    x, y = 41, 22
    circle(cr, x, y, 20)
    cr.set_source_rgb(.075, .074, .08)
    cr.fill_preserve()
    color(cr, accents[1], .64)
    cr.stroke()
    for radius in (9, 12, 14, 17):
        color(cr, accents[2], .31)
        circle(cr, x, y, radius)
        cr.stroke()
    color(cr, accents[0])
    circle(cr, x, y, 6)
    cr.fill()
    cr.set_source_rgb(.08, .08, .08)
    circle(cr, x, y, 1.4)
    cr.fill()
    for offset, length in ((0, .74), (pi, .45)):
        color(cr, accents[0], .5 + bands[0] * .4)
        cr.arc(x, y, 16, phase + offset, phase + offset + length)
        cr.stroke()
    color(cr, accents[2], .92)
    line(cr, [(70, 5), (70, 23), (60, 33)])


def wave(cr, bands, phase, accents):
    for offset in (0, 1):
        points = []
        for x in range(6, 83, 2):
            t = (x - 6) / 76
            envelope = sin(pi * t)
            amplitude = 3 + 15 * bands[min(6, int(t * 7))]
            y = 22 + envelope * amplitude * sin(t * 15 + phase * 1.8 + offset * 1.9)
            points.append((x, y))
        color(cr, accents[offset], 1 if offset == 0 else .5)
        cr.set_line_width(1.7)
        line(cr, points)


def aurora(cr, bands, phase, accents):
    for offset in (1, 0):
        cr.move_to(5, 39)
        for x in range(5, 84):
            t = (x - 5) / 78
            reach = exp(-((t - .5) * 2.8) ** 2)
            y = 35 - reach * (10 + 12 * bands[offset] + 8 * sin(phase + t * 7 - offset))
            cr.line_to(x, y)
        cr.line_to(83, 39)
        cr.close_path()
        fade = cairo.LinearGradient(0, 9, 0, 39)
        fade.add_color_stop_rgba(0, *accents[offset][:3], .94)
        fade.add_color_stop_rgba(1, *accents[offset][:3], .07)
        cr.set_source(fade)
        cr.fill()


def orbit(cr, bands, phase, accents):
    for index in range(3):
        cr.save()
        cr.translate(*CENTER)
        cr.rotate((index - 1) * pi / 3)
        cr.scale(1, .52)
        color(cr, accents[index % 2], .39)
        circle(cr, 0, 0, 22)
        cr.stroke()
        angle = phase * (1 + index * .36) + index * 2
        x, y = 22 * cos(angle), 22 * sin(angle)
        color(cr, accents[index % 2])
        circle(cr, x, y, 2.6 + bands[index] * 2)
        cr.fill()
        cr.restore()
    color(cr, accents[0])
    circle(cr, *CENTER, 3.2)
    cr.fill()


def cassette(cr, bands, phase, accents):
    color(cr, accents[1], .18)
    rounded(cr, 10, 4, 68, 36, 6)
    cr.fill_preserve()
    color(cr, accents[1], .8)
    cr.stroke()
    for index, x in enumerate((28, 60)):
        color(cr, accents[2], .52)
        circle(cr, x, 20, 8)
        cr.stroke()
        cr.save()
        cr.translate(x, 20)
        cr.rotate(phase * (1 if index == 0 else 1.25))
        color(cr, accents[0])
        for angle in (0, tau / 3, 2 * tau / 3):
            line(cr, [(0, 0), (5 * cos(angle), 5 * sin(angle))])
        cr.restore()
    color(cr, accents[0], .45)
    line(cr, [(29, 34), (33, 30), (55, 30), (59, 34), (29, 34)])


def gauge(cr, bands, phase, accents):
    x, y, radius = 44, 36, 28
    start, stop = 1.12 * pi, 1.88 * pi
    color(cr, accents[1], .42)
    cr.arc(x, y, radius, start, stop)
    cr.stroke()
    for index in range(11):
        angle = start + (stop - start) * index / 10
        reach = radius - (5 if index % 2 == 0 else 3)
        color(cr, accents[0] if index > 7 else accents[2], .8)
        line(cr, [(x + reach * cos(angle), y + reach * sin(angle)),
                  (x + radius * cos(angle), y + radius * sin(angle))])
    angle = start + (stop - start) * max(bands)
    color(cr, accents[0])
    cr.set_line_width(2)
    line(cr, [(x, y), (x + 23 * cos(angle), y + 23 * sin(angle))])
    circle(cr, x, y, 2.4)
    cr.fill()


def matrix(cr, bands, phase, accents):
    for index, value in enumerate(bands):
        count = round(value * 5)
        for row in range(6):
            lit = row <= count
            color(cr, accents[0] if row < 3 else accents[1], .90 if lit else .16)
            rounded(cr, 15 + 9 * index, 34 - 5 * row, 5, 3, .7)
            cr.fill()


def prism(cr, bands, phase, accents):
    for index in range(3):
        cr.save()
        cr.translate(*CENTER)
        cr.rotate(phase * (.65 + index * .11) + index * .7)
        radius = 9 + index * 4 + bands[index] * 3
        points = [(radius * cos(2 * pi * step / 3), radius * sin(2 * pi * step / 3)) for step in range(3)]
        color(cr, accents[index % 2], 1 - index * .23)
        line(cr, points + points[:1])
        cr.restore()


def echo(cr, bands, phase, accents):
    for index in range(4):
        progress = (phase / tau + index * .25) % 1
        color(cr, accents[index % 2], (1 - progress) * .79)
        cr.set_line_width(1 + bands[index])
        circle(cr, *CENTER, 3 + progress * 18)
        cr.stroke()
    color(cr, accents[0])
    circle(cr, *CENTER, 2.3 + bands[0] * 2.5)
    cr.fill()


DRAWERS = {
    "vinyl": vinyl, "spectrum": spectrum, "wave": wave, "aurora": aurora, "orbit": orbit,
    "cassette": cassette, "gauge": gauge, "matrix": matrix, "prism": prism, "echo": echo,
}


class Visualizer(Gtk.DrawingArea):
    def __init__(self, style="vinyl"):
        super().__init__()
        self.bands = [0.] * len(BANDS)
        self.phase = 0.
        self.set_style(style)
        self.connect("draw", self.render)

    def set_style(self, style):
        self.style = style
        self.get_accessible().set_name(tr(STYLES[style]))
        self.queue_draw()

    def advance(self, spectrum_values, moving):
        for index, (first, last) in enumerate(BANDS):
            target = max(spectrum_values[first:last], default=0.) if moving else 0.
            current = self.bands[index]
            self.bands[index] += (target - current) * (.59 if target > current else .24)
        if moving:
            self.phase += .075 + .09 * max(self.bands)
        if moving or max(self.bands) > .005:
            self.queue_draw()

    def render(self, _, cr):
        scale = min(self.get_allocated_width() / WIDTH, self.get_allocated_height() / HEIGHT)
        cr.translate((self.get_allocated_width() - WIDTH * scale) / 2,
                     (self.get_allocated_height() - HEIGHT * scale) / 2)
        cr.scale(scale, scale)
        cr.set_line_width(1.25)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)
        context = self.get_style_context()
        accents = []
        for name in ("mint", "tint", "muted"):
            found, value = context.lookup_color(name)
            if not found:
                value = context.get_color(context.get_state())
            accents.append((value.red, value.green, value.blue, value.alpha))
        DRAWERS[self.style](cr, self.bands, self.phase, accents)
        return False
