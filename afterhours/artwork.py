"""Validate, cache and prepare images for the desktop."""

import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

import gi

gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf, GLib

from .i18n import translate as tr


def store_image(directory, data, name=None):
    directory.mkdir(exist_ok=True, parents=True)
    target = directory / (name or hashlib.sha256(data).hexdigest() + ".png")
    with tempfile.NamedTemporaryFile(dir=directory, delete=False) as output:
        temporary = Path(output.name)
        try:
            output.write(data)
            output.flush()
            temporary.replace(target)
        finally:
            temporary.unlink(missing_ok=True)
    return str(target)


def import_image(directory, filename, size):
    filename = Path(filename).expanduser().resolve()
    if not filename.is_file() or filename.stat().st_size > 20 * 1024 * 1024:
        raise ValueError(tr("Выберите изображение размером до 20 МБ."))
    try:
        info, width, height = GdkPixbuf.Pixbuf.get_file_info(str(filename))
        if not info or not (0 < width * height <= 40_000_000):
            raise ValueError(tr("Не удалось прочитать изображение или оно слишком большое."))
        pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(filename), size, size, True)
        pixbuf = pixbuf.apply_embedded_orientation()
        _, data = pixbuf.save_to_bufferv("png", [], [])
    except GLib.Error as error:
        raise ValueError(tr("Не удалось открыть это изображение.")) from error
    return store_image(directory, data)


def import_cover(library, filename):
    return import_image(library.location / "covers", filename, 640)


def blur_background(filename, blur):
    if not filename or not blur:
        return ""
    source = Path(filename)
    name = f"{source.stem}-blur-{blur}.png"
    if (source.parent / name).is_file():
        return str(source.parent / name)
    try:
        data = subprocess.run(
            ["ffmpeg", "-v", "error", "-filter_threads", "1", "-i", filename, "-vf", f"gblur=sigma={blur}",
             "-frames:v", "1", "-c:v", "png", "-threads", "1", "-f", "image2pipe", "pipe:1"],
            capture_output=True, check=True, timeout=15,
        ).stdout
    except (OSError, subprocess.SubprocessError) as error:
        raise ValueError(tr("Не удалось размыть фоновое изображение.")) from error
    return store_image(source.parent, data, name)


def embedded_cover(directory, path):
    try:
        source = Path(path)
        stat = source.stat()
        key = hashlib.sha256(f"{path}:{stat.st_mtime_ns}:{stat.st_size}".encode()).hexdigest() + ".png"
        if (directory / key).is_file():
            return str(directory / key)
        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "v",
             "-show_entries", "stream=index:stream_disposition=attached_pic", "-of", "json", path],
            capture_output=True, check=True, timeout=5,
        )
        streams = json.loads(probe.stdout).get("streams", [])
        attached = next((stream["index"] for stream in streams
                         if stream.get("disposition", {}).get("attached_pic")), None)
        if attached is None:
            return ""
        data = subprocess.run(
            ["ffmpeg", "-v", "error", "-filter_threads", "1", "-i", path, "-map", f"0:{attached}",
             "-frames:v", "1", "-vf", "scale=384:384:force_original_aspect_ratio=decrease",
             "-c:v", "png", "-threads", "1", "-f", "image2pipe", "pipe:1"],
            capture_output=True, check=True, timeout=8,
        ).stdout
        if data:
            return store_image(directory, data, key)
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return ""
