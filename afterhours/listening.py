"""Playback time accounting and local listening history."""

from collections import defaultdict
from datetime import datetime, timedelta
from time import monotonic, time

from .i18n import translate as tr


def local_hour(timestamp):
    local = datetime.fromtimestamp(timestamp)
    return int(timestamp - local.minute * 60 - local.second - local.microsecond / 1e6)


class Listening:
    def __init__(self, library):
        self.library = library
        self.last = None
        self.session = None
        self.play_counted = False
        self.elapsed = 0
        self.pending = defaultdict(lambda: [0.0, 0])
        self.last_flush = monotonic()

    def sample(self, track, session, playing, now=None, wall=None):
        now = monotonic() if now is None else now
        wall = time() if wall is None else wall
        if session != self.session:
            self.session = session
            self.play_counted = False
            self.elapsed = 0
            self.last = None
        if playing and self.last is not None:
            seconds = min(now - self.last, 1)
            if seconds > 0:
                bucket = self.pending[local_hour(wall), track.key]
                bucket[0] += seconds
                self.elapsed += seconds
                if self.elapsed >= 0.5 and not self.play_counted:
                    bucket[1] += 1
                    self.play_counted = True
        self.last = now if playing else None
        if now - self.last_flush >= 5:
            self.flush(now)

    def flush(self, now=None):
        if self.pending:
            self.library.add_listening((hour, key, seconds, plays)
                                       for (hour, key), (seconds, plays) in self.pending.items())
            self.pending.clear()
        self.last_flush = monotonic() if now is None else now


def summary(library, days=None):
    today = datetime.now().date()
    since = datetime.combine(today - timedelta(days=days - 1), datetime.min.time()).timestamp() if days else 0
    hours = [0.0] * 24
    by_track = defaultdict(lambda: [0.0, 0])
    active_days = set()
    for hour, track, seconds, plays in library.listening(since):
        local = datetime.fromtimestamp(hour)
        active_days.add(local.date())
        hours[local.hour] += seconds
        by_track[track][0] += seconds
        by_track[track][1] += plays
    return {
        "seconds": sum(hours),
        "plays": sum(plays for _, plays in by_track.values()),
        "tracks": len(by_track),
        "days": len(active_days),
        "hours": hours,
        "top": sorted(by_track.items(), key=lambda item: (-item[1][1], -item[1][0], item[0])),
    }


def elapsed_label(seconds):
    seconds = int(seconds)
    hours, leftover = divmod(seconds, 3600)
    minutes, leftover = divmod(leftover, 60)
    if hours:
        return tr('{hours} ч {minutes:02} мин').format(hours=hours, minutes=minutes)
    if minutes:
        return tr('{minutes} мин {seconds:02} с').format(minutes=minutes, seconds=leftover)
    return tr('{seconds} с').format(seconds=leftover)
