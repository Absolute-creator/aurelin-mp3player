"""Common native GTK controls."""

from gi.repository import Gtk, Pango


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
