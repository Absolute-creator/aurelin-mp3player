"""The local music catalog, shared by both interfaces."""

from dataclasses import dataclass, replace
import json
import math
import os
from pathlib import Path
import sqlite3
import subprocess

from .i18n import translate as tr

ASSETS = Path(__file__).resolve().parent / "assets"
FORMATS = {".aac", ".aiff", ".alac", ".flac", ".m4a", ".mp3", ".oga", ".ogg", ".opus", ".wav", ".wma"}

PLAYLIST_ICONS = {
    "audio-x-generic-symbolic": "Нота",
    "starred-symbolic": "Звезда",
    "weather-clear-night-symbolic": "Луна",
    "weather-clear-symbolic": "Солнце",
    "emblem-favorite-symbolic": "Сердце",
    "media-optical-symbolic": "Пластинка",
    "emblem-photos-symbolic": "Пейзаж",
    "folder-music-symbolic": "Папка",
}
DEFAULT_PLAYLIST_ICON = next(iter(PLAYLIST_ICONS))


@dataclass(frozen=True)
class Track:
    path: str
    title: str
    artist: str
    album: str
    duration: float
    cover: str = ""

    @property
    def key(self):
        return self.path

    @property
    def display_artist(self):
        if not self.artist or self.artist == "Неизвестный артист":
            return tr("Неизвестный артист")
        return self.artist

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
        path, tags.get("title") or Path(path).stem, tags.get("artist") or "",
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
        self.location = location
        location.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(location / "library.sqlite3")
        self.db.execute("PRAGMA foreign_keys = ON")
        with self.db:
            self.db.executescript("""
                CREATE TABLE IF NOT EXISTS tracks (
                    path TEXT PRIMARY KEY, title TEXT NOT NULL, artist TEXT NOT NULL,
                    album TEXT NOT NULL, duration REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS likes (path TEXT PRIMARY KEY);
                CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS playlists (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE
                );
                CREATE TABLE IF NOT EXISTS playlist_icons (
                    playlist INTEGER PRIMARY KEY REFERENCES playlists(id) ON DELETE CASCADE,
                    icon TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS playlist_tracks (
                    playlist INTEGER REFERENCES playlists(id) ON DELETE CASCADE,
                    track TEXT NOT NULL,
                    UNIQUE(playlist, track)
                );
                CREATE TABLE IF NOT EXISTS track_edits (
                    track TEXT PRIMARY KEY, title TEXT NOT NULL, cover TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS themes (
                    name TEXT PRIMARY KEY, palette TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS theme_effects (
                    name TEXT PRIMARY KEY REFERENCES themes(name) ON DELETE CASCADE,
                    background TEXT NOT NULL, blurred TEXT NOT NULL,
                    blur INTEGER NOT NULL, glass INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS listening (
                    hour INTEGER NOT NULL, track TEXT NOT NULL,
                    seconds REAL NOT NULL, plays INTEGER NOT NULL,
                    PRIMARY KEY(hour, track)
                );
            """)

    def all(self):
        tracks = [Track(*record) for record in self.db.execute(
            "SELECT path, title, artist, album, duration FROM tracks ORDER BY rowid DESC"
        )]
        edits = {key: (title, cover) for key, title, cover in self.db.execute(
            "SELECT track, title, cover FROM track_edits"
        )}
        return [replace(track, title=edits[track.key][0] or track.title, cover=edits[track.key][1])
                if track.key in edits else track for track in tracks]

    def edit_track(self, track, title, cover):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO track_edits VALUES (?, ?, ?)",
                            (track.key, title.strip(), cover))

    def playlists(self):
        return dict(self.db.execute("SELECT id, name FROM playlists ORDER BY id"))

    def playlist_icons(self):
        return dict(self.db.execute("SELECT playlist, icon FROM playlist_icons"))

    def save_playlist(self, name, playlist=None, icon=None):
        name = name.strip()
        if not name or len(name) > 60:
            raise ValueError(tr("Введите название длиной от 1 до 60 символов."))
        try:
            with self.db:
                if playlist is None:
                    playlist = self.db.execute("INSERT INTO playlists(name) VALUES (?)", (name,)).lastrowid
                else:
                    self.db.execute("UPDATE playlists SET name = ? WHERE id = ?", (name, playlist))
                if icon in PLAYLIST_ICONS:
                    self.db.execute("INSERT OR REPLACE INTO playlist_icons VALUES (?, ?)", (playlist, icon))
        except sqlite3.IntegrityError as error:
            raise ValueError(tr("Плейлист с таким названием уже есть.")) from error
        return playlist

    def delete_playlist(self, playlist):
        with self.db:
            self.db.execute("DELETE FROM playlists WHERE id = ?", (playlist,))

    def playlist_keys(self, playlist):
        return [key for (key,) in self.db.execute(
            "SELECT track FROM playlist_tracks WHERE playlist = ? ORDER BY rowid", (playlist,)
        )]

    def add_to_playlist(self, playlist, track):
        with self.db:
            return bool(self.db.execute(
                "INSERT OR IGNORE INTO playlist_tracks(playlist, track) "
                "SELECT id, ? FROM playlists WHERE id = ?", (track.key, playlist)
            ).rowcount)

    def remove_from_playlist(self, playlist, track):
        with self.db:
            self.db.execute("DELETE FROM playlist_tracks WHERE playlist = ? AND track = ?",
                            (playlist, track.key))

    def browse(self, tracks, favorites, view, query=""):
        if isinstance(view, int):
            by_key = {track.key: track for track in tracks}
            tracks = [by_key[key] for key in self.playlist_keys(view) if key in by_key]
        return filtered(tracks, favorites, view, query)

    def themes(self):
        return {name: json.loads(colors) for name, colors in self.db.execute(
            "SELECT name, palette FROM themes ORDER BY name"
        )}

    def theme_effects(self, name):
        return self.db.execute(
            "SELECT background, blurred, blur, glass FROM theme_effects WHERE name = ?", (name,)
        ).fetchone()

    def save_theme(self, name, colors, effects=None):
        with self.db:
            self.db.execute(
                "INSERT INTO themes VALUES (?, ?) ON CONFLICT(name) DO UPDATE SET palette = excluded.palette",
                (name, json.dumps(colors)),
            )
            if effects is not None:
                self.db.execute("INSERT OR REPLACE INTO theme_effects VALUES (?, ?, ?, ?, ?)", (name, *effects))
            self.db.execute("INSERT OR REPLACE INTO settings VALUES ('theme', ?)", (name,))

    def add_listening(self, entries):
        with self.db:
            self.db.executemany("""
                INSERT INTO listening VALUES (?, ?, ?, ?)
                ON CONFLICT(hour, track) DO UPDATE SET
                    seconds = seconds + excluded.seconds, plays = plays + excluded.plays
            """, entries)

    def listening(self, period_start):
        return self.db.execute(
            "SELECT hour, track, seconds, plays FROM listening "
            "WHERE hour >= ? AND track NOT LIKE 'demo:%' ORDER BY hour",
            (period_start,),
        )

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
        and all(word in f"{track.title} {track.display_artist} {track.album}".casefold() for word in words)
    ]
