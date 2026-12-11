"""The local music catalog, shared by both interfaces."""

from dataclasses import dataclass
import json
import math
import os
from pathlib import Path
import sqlite3
import subprocess

ASSETS = Path(__file__).resolve().parent / "assets"
FORMATS = {".aac", ".aiff", ".alac", ".flac", ".m4a", ".mp3", ".oga", ".ogg", ".opus", ".wav", ".wma"}

DEMO = (
    ("01-blue-hour.ogg", "Blue Hour", "Velvet Circuit"),
    ("02-neon-coast.ogg", "Neon Coast", "Paper Satellites"),
    ("03-soft-static.ogg", "Soft Static", "Velvet Circuit"),
    ("04-mile-marker.ogg", "Mile Marker", "Noctilux"),
    ("05-quiet-orbit.ogg", "Quiet Orbit", "Paper Satellites"),
    ("06-first-light.ogg", "First Light", "Noctilux"),
)


@dataclass(frozen=True)
class Track:
    path: str
    title: str
    artist: str
    album: str
    duration: float
    demo: int = 0

    @property
    def uri(self):
        return Path(self.path).as_uri()


def clock(seconds):
    seconds = max(0, int(seconds))
    minutes, seconds = divmod(seconds, 60)
    return f"{minutes}:{seconds:02d}"


def candidates(paths):
    found = set()
    for path in paths:
        path = Path(path).expanduser()
        entries = path.rglob("*") if path.is_dir() else (path,)
        for entry in entries:
            if entry.suffix.lower() in FORMATS and entry.is_file():
                found.add(str(entry.resolve()))
    return sorted(found, key=str.casefold)


def inspect_track(path):
    result = subprocess.run(
        [
            "ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries",
            "stream=codec_type:format=duration:format_tags=title,artist,album:stream_tags=title,artist,album",
            "-of", "json", path,
        ],
        capture_output=True, check=True, text=True, encoding="utf-8", errors="replace", timeout=10,
    )
    info = json.loads(result.stdout)
    if not info.get("streams"):
        raise ValueError("No audio stream")
    media = info.get("format", {})
    tags = {key.lower(): " ".join(value.split())
            for group in (info["streams"][0], media)
            for key, value in group.get("tags", {}).items()}
    try:
        duration = float(media.get("duration", 0))
    except (ValueError, TypeError):
        duration = 0
    return Track(
        path, tags.get("title") or Path(path).stem, tags.get("artist") or "Неизвестный артист",
        tags.get("album") or "", duration if math.isfinite(duration) and duration > 0 else 0,
    )


def scan(paths, known_paths=()):
    tracks, failed = [], []
    known = set(known_paths)
    for path in candidates(paths):
        if path in known:
            continue
        try:
            tracks.append(inspect_track(path))
        except (OSError, ValueError, subprocess.SubprocessError):
            failed.append(path)
    return tracks, failed


class Library:
    def __init__(self):
        home = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
        location = home / "afterhours"
        location.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(location / "library.sqlite3")
        with self.db:
            self.db.executescript("""
                CREATE TABLE IF NOT EXISTS tracks (
                    path TEXT PRIMARY KEY, title TEXT NOT NULL, artist TEXT NOT NULL,
                    album TEXT NOT NULL, duration REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS likes (path TEXT PRIMARY KEY);
                CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            """)

    def all(self):
        demos = [
            Track(str(ASSETS / "demo" / name), title, artist, "After Hours", 32, index)
            for index, (name, title, artist) in enumerate(DEMO, start=1)
            if (ASSETS / "demo" / name).is_file()
        ]
        return [Track(*record) for record in self.db.execute(
            "SELECT path, title, artist, album, duration FROM tracks ORDER BY rowid DESC"
        )] + demos

    def add(self, tracks):
        with self.db:
            self.db.executemany(
                "INSERT OR IGNORE INTO tracks VALUES (?, ?, ?, ?, ?)",
                ((t.path, t.title, t.artist, t.album, t.duration) for t in reversed(tracks)),
            )

    def favorites(self):
        return {path for (path,) in self.db.execute("SELECT path FROM likes")}

    def toggle_favorite(self, path):
        with self.db:
            deleted = self.db.execute("DELETE FROM likes WHERE path = ?", (path,)).rowcount
            if not deleted:
                self.db.execute("INSERT INTO likes VALUES (?)", (path,))

    def setting(self, key, default):
        row = self.db.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row[0] if row else default

    def save_setting(self, key, value):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO settings VALUES (?, ?)", (key, str(value)))

    def close(self):
        self.db.close()


def filtered(tracks, favorites, view, query=""):
    words = query.casefold().split()
    return [
        track for track in tracks
        if (view != "favorites" or track.path in favorites)
        and (view != "demo" or track.demo)
        and all(word in f"{track.title} {track.artist} {track.album}".casefold() for word in words)
    ]
