"""Store a validated, downscaled copy of user-provided artwork."""

import hashlib
from pathlib import Path
import tempfile

import gi

gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf, GLib


def import_cover(library, filename):
    filename = Path(filename).expanduser().resolve()
    if not filename.is_file() or filename.stat().st_size > 20 * 1024 * 1024:
        raise ValueError("Выберите изображение размером до 20 МБ.")
    try:
        info, width, height = GdkPixbuf.Pixbuf.get_file_info(str(filename))
        if not info or not (0 < width * height <= 40_000_000):
            raise ValueError("Не удалось прочитать изображение или оно слишком большое.")
        pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(filename), 640, 640, True)
        pixbuf = pixbuf.apply_embedded_orientation()
        _, data = pixbuf.save_to_bufferv("png", [], [])
    except GLib.Error as error:
        raise ValueError("Не удалось открыть это изображение.") from error
    destination = library.location / "covers"
    destination.mkdir(exist_ok=True)
    name = hashlib.sha256(data).hexdigest() + ".png"
    target = destination / name
    with tempfile.NamedTemporaryFile(dir=destination, delete=False) as output:
        temporary = Path(output.name)
        try:
            output.write(data)
            output.flush()
            temporary.replace(target)
        finally:
            temporary.unlink(missing_ok=True)
    return str(target)
