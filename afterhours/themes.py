"""Palettes for the desktop and terminal."""

import re

NIGHT = "Ночная"
BUILTINS = {
    NIGHT: ("#0b0c14", "#f3f0fb", "#bdffd9", "#c4abff"),
    "GTA VI · Vice Sunset": ("#240f32", "#fff1f7", "#ffae6e", "#ff79bf"),
    "Новогодняя": ("#0b201d", "#fff7e6", "#f7d280", "#fd838b"),
}
COLOR_NAMES = ("Фон", "Текст", "Акцент", "Дополнительный акцент")


def available(library):
    return BUILTINS | library.themes()


def selection(library):
    name = library.setting("theme", NIGHT)
    colors = available(library).get(name)
    return (name, colors) if colors else (NIGHT, BUILTINS[NIGHT])


def save(library, name, colors):
    name = name.strip()
    if not name or len(name) > 40 or name.casefold() in {item.casefold() for item in BUILTINS}:
        raise ValueError("Введите новое название темы длиной до 40 символов.")
    if len(colors) != len(COLOR_NAMES) or any(not re.fullmatch(r"#[0-9a-fA-F]{6}", color) for color in colors):
        raise ValueError("Укажите четыре цвета в формате #RRGGBB.")
    library.save_theme(name, [color.lower() for color in colors])
    library.save_setting("theme", name)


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


def css(colors):
    background, text, accent, tint = colors
    values = {
        "ink": background, "text": text, "mint": accent, "tint": tint,
        "surface": mix(background, text, .028), "sidebar": mix(background, tint, .035),
        "panel": mix(background, text, .07), "line": mix(background, tint, .20),
        "muted": mix(background, text, .68), "selected": mix(background, tint, .15),
        "hover": mix(background, tint, .10), "accent_ink": contrasting(accent),
        "accent_hover": mix(accent, text, .25),
    }
    return "\n".join(f"@define-color {key} {value};" for key, value in values.items())
