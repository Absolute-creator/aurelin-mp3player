"""Saved preferences for the floating playback bar."""

from dataclasses import asdict, dataclass
import json

STYLES = {
    "vinyl": "Винил",
    "spectrum": "Спектр",
    "wave": "Звуковая волна",
    "aurora": "Северное сияние",
    "orbit": "Орбиты",
    "cassette": "Кассета",
    "gauge": "Стрелочный индикатор",
    "matrix": "Пиксельный ритм",
    "prism": "Призма",
    "echo": "Круги эха",
}


@dataclass(frozen=True)
class Appearance:
    style: str = "vinyl"
    width: int = 384
    cover: int = 48
    radius: int = 16
    opacity: int = 96
    progress: bool = True

    @classmethod
    def load(cls, library):
        defaults = cls()
        try:
            values = json.loads(library.setting("mini_appearance", "{}"))
        except (ValueError, TypeError):
            return defaults
        if not isinstance(values, dict):
            return defaults

        def bounded(key, low, high):
            value = values.get(key)
            return max(low, min(high, value)) if type(value) is int else getattr(defaults, key)

        style = values.get("style")
        progress = values.get("progress")
        return cls(style if isinstance(style, str) and style in STYLES else defaults.style,
                   bounded("width", 320, 540), bounded("cover", 32, 72),
                   bounded("radius", 0, 32), bounded("opacity", 55, 100),
                   progress if isinstance(progress, bool) else defaults.progress)

    def save(self, library):
        library.save_setting("mini_appearance", json.dumps(asdict(self)))

    def css(self):
        opacity = self.opacity / 100
        return f"""
.mini-card {{
    border-radius: {self.radius}px;
    background-image: linear-gradient(120deg, alpha(@selected, {opacity}),
        alpha(@panel, {opacity}) 72%, alpha(@ink, {opacity}));
}}
"""


def load_position(library):
    try:
        position = json.loads(library.setting("mini_position", "null"))
    except (ValueError, TypeError):
        return None
    if isinstance(position, list) and len(position) == 2 and all(type(value) is int for value in position):
        return tuple(position)
    return None


def save_position(library, position):
    library.save_setting("mini_position", json.dumps(position))
