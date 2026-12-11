"""The monochrome Aurelin mark, shared by the icon and the welcome animation."""

import cairo


def mark(cr, size, reveal=1.0):
    cr.save()
    cr.scale(size / 100, size / 100)

    # A quiet, neutral tile keeps the same mark readable in dark and light themes.
    path = [(24, 4), (76, 4), (96, 24), (96, 76), (76, 96), (24, 96), (4, 76), (4, 24)]
    cr.move_to(*path[0])
    cr.line_to(*path[1])
    cr.curve_to(87, 4, 96, 13, *path[2])
    cr.line_to(*path[3])
    cr.curve_to(96, 87, 87, 96, *path[4])
    cr.line_to(*path[5])
    cr.curve_to(13, 96, 4, 87, *path[6])
    cr.line_to(*path[7])
    cr.curve_to(4, 13, 13, 4, *path[0])
    cr.close_path()
    cr.set_source_rgb(.075, .075, .075)
    cr.fill_preserve()
    cr.set_source_rgb(.25, .25, .25)
    cr.set_line_width(.9)
    cr.stroke()

    cr.set_line_cap(cairo.LINE_CAP_ROUND)
    cr.set_line_join(cairo.LINE_JOIN_ROUND)

    def lines(points, width, gray, alpha, fill=None):
        cr.move_to(*points[0])
        for point in points[1:]:
            cr.line_to(*point)
        if fill is not None:
            cr.close_path()
            cr.set_source_rgba(fill, fill, fill, alpha)
            cr.fill_preserve()
        cr.set_source_rgba(gray, gray, gray, alpha)
        cr.set_line_width(width)
        cr.stroke()

    # Two faces are offset to read as a solid prism at launcher scale.
    lines(((44, 26), (58, 21), (83, 64), (69, 71)), 3.6, .86, reveal, .25)
    lines(((44, 26), (19, 71), (69, 71), (44, 26)), 4.3, .98, reveal, .10)
    cr.restore()
