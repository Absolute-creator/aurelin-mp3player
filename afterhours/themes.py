"""Palettes for the desktop and terminal."""

from dataclasses import dataclass
from pathlib import Path
import re

from .i18n import translate as tr

DEFAULT = "Aurelin"
BUILTINS = {
    DEFAULT: ("#111110", "#f7f6ef", "#ffdc38", "#d9b945"),
    "Ночное золото": ("#13100e", "#fff3dc", "#f7cd79", "#ba793d"),
    "Ночная": ("#0b0c14", "#f3f0fb", "#bdffd9", "#c4abff"),
    "GTA VI · Vice Sunset": ("#240f32", "#fff1f7", "#ffae6e", "#ff79bf"),
    "Новогодняя": ("#0b201d", "#fff7e6", "#f7d280", "#fd838b"),
    "Графит": ("#14161a", "#f1f3f5", "#b9d1db", "#828da4"),
    "Медный бархат": ("#211412", "#fff0e3", "#ffb78e", "#db784f"),
    "Изумрудный дым": ("#0d1d19", "#edf9f2", "#98f2bf", "#60bbae"),
    "Синяя глубина": ("#101a32", "#ebf2ff", "#83aaff", "#b6c8ff"),
    "Сиреневые сумерки": ("#21172b", "#fff0ff", "#e7aeff", "#a893e1"),
    "Тёмная вишня": ("#271219", "#fff0f2", "#ff95a8", "#db657e"),
    "Полярная ночь": ("#0c1e27", "#eafaff", "#8ce1e8", "#72b5c8"),
    "Белый фарфор": ("#fcfbf8", "#232221", "#5a3f92", "#735996"),
    "Белый песок": ("#fff7e8", "#30231a", "#874420", "#9d6034"),
    "Белое утро": ("#f4faff", "#1a2939", "#136685", "#407790"),
}
COLOR_NAMES = ("Фон", "Текст", "Акцент", "Дополнительный акцент")


@dataclass(frozen=True)
class Effects:
    background: str = ""
    blurred: str = ""
    blur: int = 0
    glass: int = 44

    @property
    def image(self):
        for path in (self.blurred if self.blur else "", self.background):
            if path and Path(path).is_file():
                return Path(path)
        return None


def effects_for(library, name):
    stored = library.theme_effects(name)
    return Effects(*stored) if stored else Effects()


def available(library):
    return BUILTINS | library.themes()


def display_name(name):
    return tr(name) if name in BUILTINS else name


def selection(library):
    name = library.setting("theme", DEFAULT)
    colors = available(library).get(name)
    return (name, colors) if colors else (DEFAULT, BUILTINS[DEFAULT])


def save(library, name, colors, effects=None):
    name = name.strip()
    if not name or len(name) > 40 or name.casefold() in {item.casefold() for item in BUILTINS}:
        raise ValueError(tr("Введите новое название темы длиной до 40 символов."))
    if len(colors) != len(COLOR_NAMES) or any(not re.fullmatch(r"#[0-9a-fA-F]{6}", color) for color in colors):
        raise ValueError(tr("Укажите четыре цвета в формате #RRGGBB."))
    options = (effects.background, effects.blurred, effects.blur, effects.glass) if effects else None
    library.save_theme(name, [color.lower() for color in colors], options)


def rgb(color):
    return tuple(int(color[index:index+2], 16) for index in (1, 3, 5))


def mix(first, second, weight):
    return "#" + "".join(f"{round(a + (b-a)*weight):02x}" for a, b in zip(rgb(first), rgb(second)))


def contrasting(color):
    def linear(channel):
        value = channel / 255
        return value / 12.92 if value <= .04045 else ((value + .055) / 1.055) ** 2.4

    luminance = sum(linear(channel) * weight for channel, weight in zip(rgb(color), (.2126, .7152, .0722)))
    return "#ffffff" if luminance < .179 else "#000000"


def css(colors, effects=Effects()):
    background, text, accent, tint = colors
    values = {
        "ink": background, "text": text, "mint": accent, "tint": tint,
        "surface": mix(background, text, .028), "sidebar": mix(background, tint, .035),
        "panel": mix(background, text, .07), "line": mix(background, tint, .20),
        "muted": mix(background, text, .68), "selected": mix(background, tint, .15),
        "hover": mix(background, tint, .10), "accent_ink": contrasting(accent),
        "accent_hover": mix(accent, text, .25),
        "wallpaper_light": mix(background, tint, .27), "wallpaper_dark": mix(background, tint, .05),
    }
    opacity = 1 - max(0, min(100, effects.glass)) * .007
    values |= {
        "glass_surface": f"alpha(@surface, {opacity:.3f})",
        "glass_sidebar": f"alpha(@sidebar, {min(1, opacity + .09):.3f})",
        "glass_bar": f"alpha(@ink, {min(1, opacity + .17):.3f})",
    }
    declarations = "\n".join(f"@define-color {key} {value};" for key, value in values.items())
    image = effects.image
    if image:
        wallpaper = (f'linear-gradient(alpha(@ink, 0.18), alpha(@ink, 0.18)), '
                     f'url("{image.as_uri()}")')
    else:
        wallpaper = "linear-gradient(145deg, @wallpaper_dark 0%, @wallpaper_light 52%, @ink 100%)"
    declarations += f"\nwindow.app {{ background-image: {wallpaper}; }}"
    return declarations
