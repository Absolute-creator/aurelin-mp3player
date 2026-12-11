"""Keyboard-driven terminal interface."""

from concurrent.futures import ThreadPoolExecutor
import curses
import locale
import os
import unicodedata

from .i18n import translate as tr
from . import themes
from .library import clock, filtered, scan


def cell_width(char):
    if unicodedata.combining(char):
        return 0
    return 2 if unicodedata.east_asian_width(char) in ("F", "W") else 1


def fit(value, width):
    used = 0
    result = []
    for char in value:
        if unicodedata.category(char).startswith("C"):
            char = " "
        size = cell_width(char)
        if used + size > width:
            break
        result.append(char)
        used += size
    return "".join(result)


def paint(screen, y, x, text, style=0, limit=None):
    rows, cols = screen.getmaxyx()
    if not (0 <= y < rows and 0 <= x < cols - 1):
        return
    width = cols - x - 1
    screen.addstr(y, x, fit(text, min(width, limit) if limit is not None else width), style)


def terminal_color(color):
    levels = (0, 95, 135, 175, 215, 255)
    red, green, blue = (min(range(6), key=lambda index: abs(component - levels[index]))
                        for component in themes.rgb(color))
    return 16 + 36 * red + 6 * green + blue


def palette(screen, colors):
    if not curses.has_colors():
        return (curses.A_BOLD, curses.A_DIM, curses.A_BOLD, curses.A_REVERSE, curses.A_BOLD)
    curses.start_color()
    curses.use_default_colors()
    if curses.COLORS >= 256:
        background, text, accent, tint = colors
        text_color, accent_color, tint_color = map(terminal_color, (text, accent, tint))
        selection = terminal_color(themes.mix(background, tint, .5))
        base = terminal_color(background)
        choice_text = terminal_color(themes.contrasting(themes.mix(background, tint, .5)))
        pairs = ((tint_color, base), (text_color, base), (accent_color, base),
                 (choice_text, selection), (accent_color, base))
        screen.bkgd(" ", curses.color_pair(2))
    else:
        pairs = ((curses.COLOR_YELLOW, -1), (curses.COLOR_WHITE, -1), (curses.COLOR_GREEN, -1),
                 (curses.COLOR_WHITE, curses.COLOR_BLUE), (curses.COLOR_YELLOW, -1))
    for index, (foreground, background) in enumerate(pairs, 1):
        curses.init_pair(index, foreground, background)
    return tuple(curses.color_pair(index) for index in range(1, 6))


class Terminal:
    def __init__(self, screen, library, player):
        self.screen = screen
        self.library = library
        self.player = player
        self.tracks = library.all()
        self.likes = library.favorites()
        self.view = "all"
        self.query = ""
        self.selected = 0
        self.offset = 0
        self.status = ""
        self.prompt = ""
        self.buffer = ""
        self.job = None
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.apply_theme()

    def apply_theme(self):
        _, colors = themes.selection(self.library)
        self.violet, self.muted, self.mint, self.selection, self.warning = palette(self.screen, colors)

    def next_theme(self):
        names = list(themes.available(self.library))
        current, _ = themes.selection(self.library)
        selected = names[(names.index(current) + 1) % len(names)]
        self.library.save_setting("theme", selected)
        self.apply_theme()
        self.status = tr('Тема · {name}').format(name=themes.display_name(selected))

    def loop(self):
        try:
            curses.curs_set(0)
        except curses.error:
            pass
        self.screen.timeout(130)
        try:
            while True:
                previous_error = self.player.error
                self.player.poll()
                if self.player.error and self.player.error != previous_error:
                    self.screen.clearok(True)
                self.complete_import()
                self.visible = filtered(self.tracks, self.likes, self.view, self.query)
                self.selected = max(0, min(self.selected, len(self.visible) - 1))
                self.draw()
                try:
                    key = self.screen.get_wch()
                except curses.error:
                    continue
                if self.prompt:
                    self.edit(key)
                elif key in ("q", "Q", "\x1b"):
                    return
                else:
                    self.handle(key)
        finally:
            self.executor.shutdown(wait=False, cancel_futures=True)

    def draw(self):
        s, p = self.screen, self.player
        rows, cols = s.getmaxyx()
        s.erase()
        if rows < 14 or cols < 39:
            paint(s, 1, 1, tr("Aurelin · увеличьте окно"), self.violet)
            s.refresh()
            return

        paint(s, 1, 2, "▂ ▄ ▇ ▃   A U R E L I N", self.violet | curses.A_BOLD)
        views = (("all", tr("1 Все треки")), ("favorites", tr("2 Избранное")))
        x = 2
        for key, name in views:
            paint(s, 3, x, name, self.mint | curses.A_BOLD if key == self.view else self.muted)
            x += len(name) + 3
        if self.query:
            paint(s, 4, 2, tr('Поиск: {query}').format(query=self.query), self.violet)

        queue_width = 28 if cols >= 95 else 0
        table = cols - 4 - queue_width
        show_artist = table >= 53
        artist_x = 2 + table * 2 // 3
        time_x = 2 + table - 5
        paint(s, 5, 2, tr("  #   НАЗВАНИЕ"), self.muted)
        if show_artist:
            paint(s, 5, artist_x, tr("АРТИСТ"), self.muted)
        paint(s, 5, time_x, tr("ВРЕМЯ"), self.muted)
        paint(s, 6, 2, "─" * table, self.violet)
        capacity = max(1, rows - 13)
        self.offset = max(0, min(self.offset, self.selected))
        self.offset = max(self.offset, self.selected - capacity + 1)
        for i, track in enumerate(self.visible[self.offset:self.offset + capacity], self.offset):
            y = 7 + i - self.offset
            highlight = i == self.selected
            attr = self.selection if highlight else self.mint if track == p.current else curses.A_NORMAL
            indicator = "♫" if track == p.current and p.playing else "›" if highlight else " "
            like = "★" if track.path in self.likes else " "
            if highlight:
                paint(s, y, 2, " " * table, attr)
            paint(s, y, 2, f" {indicator} {i + 1:02d} {like} {track.title}", attr,
                  (artist_x if show_artist else time_x) - 4)
            if show_artist:
                paint(s, y, artist_x, track.display_artist, attr if highlight else self.muted, time_x - artist_x - 2)
            paint(s, y, time_x, clock(track.duration) if track.duration else "–", attr)
        if not self.visible:
            paint(s, 7, 4, tr("Нет треков. / поиск · a импорт"), self.muted)
        if queue_width:
            x = cols - queue_width + 1
            paint(s, 5, x, tr('ДАЛЕЕ  ·  {count}').format(count=len(p.upcoming)), self.violet | curses.A_BOLD)
            for i, track in enumerate(p.upcoming[:capacity]):
                paint(s, i + 7, x, f"{i + 1:02d}  {track.title}", self.muted)

        paint(s, rows - 6, 2, "─" * (cols - 4), self.violet)
        track = p.current
        caption = f"{track.title}  ·  {track.display_artist}" if track else tr("Выберите трек")
        paint(s, rows - 5, 2, f"{'▶' if p.playing else 'Ⅱ'}  {caption}", self.mint | curses.A_BOLD)
        elapsed, duration = p.position(), p.duration()
        meter = max(6, min(48, cols - 37))
        filled = round(meter * min(elapsed / duration, 1)) if duration else 0
        paint(s, rows - 4, 2, clock(elapsed).rjust(5), self.muted)
        paint(s, rows - 4, 8, "━" * filled, self.mint)
        paint(s, rows - 4, 8 + filled, "─" * (meter - filled), self.muted)
        paint(s, rows - 4, 9 + meter, f"{clock(duration)}   vol {p.volume:.0%}", self.muted)
        flags = f"{'   Shuffle' if p.shuffle else ''}{'   Repeat ' + ('1' if p.repeat == 'one' else '↻') if p.repeat != 'off' else ''}"
        paint(s, rows - 4, 30 + meter, flags, self.mint)
        if self.prompt:
            prompt = ("/  " if self.prompt == "search" else tr("Путь к файлу или папке: ")) + self.buffer
            paint(s, rows - 3, 2, prompt + "▏", self.violet)
        else:
            paint(s, rows - 3, 2, p.error or self.status, self.warning)
        paint(s, rows - 2, 2, tr("↑↓ выбор · Enter играть · Space пауза · ←→ перемотать · n/p трек · +/- звук"),
              self.muted)
        paint(s, rows - 1, 2, tr("/ поиск · a импорт · f избранное · s микс · r повтор · t тема · q выход"), self.muted)
        s.refresh()

    def edit(self, key):
        if key == "\x1b":
            self.prompt = ""
        elif key in ("\n", "\r", curses.KEY_ENTER):
            if self.prompt == "search":
                self.query = self.buffer
                self.selected = self.offset = 0
            elif self.buffer.strip() and self.job is None:
                path = self.buffer.strip()
                if not os.path.exists(os.path.expanduser(path)):
                    self.status = tr("Файл или папка не найдены.")
                else:
                    self.status = tr("Читаем аудиофайлы…")
                    self.job = self.executor.submit(scan, [path], [track.path for track in self.tracks])
            self.prompt = ""
        elif key in (curses.KEY_BACKSPACE, "\x7f", "\b"):
            self.buffer = self.buffer[:-1]
        elif isinstance(key, str) and key.isprintable():
            self.buffer += key

    def complete_import(self):
        if self.job is None or not self.job.done():
            return
        try:
            tracks, failed = self.job.result()
            self.library.add(tracks)
            self.tracks = self.library.all()
            self.player.prime(self.tracks)
            if tracks:
                self.view, self.query, self.selected, self.offset = "all", "", 0, 0
            self.status = tr("Добавлено: {count} · ошибок чтения: {failed}").format(
                count=len(tracks), failed=len(failed)
            )
        except OSError as error:
            self.status = str(error)
        finally:
            self.job = None

    def handle(self, key):
        p = self.player
        if key in (curses.KEY_UP, "k"):
            self.selected -= 1
        elif key in (curses.KEY_DOWN, "j"):
            self.selected += 1
        elif key in ("\n", "\r", curses.KEY_ENTER) and self.visible:
            p.play(self.visible[self.selected], self.visible)
        elif key == " ":
            p.toggle()
        elif key == "n":
            p.next()
        elif key == "p":
            p.previous()
        elif key == curses.KEY_LEFT:
            p.seek(p.position() - 5)
        elif key == curses.KEY_RIGHT:
            p.seek(p.position() + 5)
        elif key in ("+", "="):
            p.set_volume(p.volume + .05)
        elif key == "-":
            p.set_volume(p.volume - .05)
        elif key == "t":
            self.next_theme()
        elif key == "s":
            p.toggle_shuffle()
        elif key == "r":
            p.cycle_repeat()
        elif key == "f" and self.visible:
            self.library.toggle_favorite(self.visible[self.selected].path)
            self.likes = self.library.favorites()
        elif key in ("1", "2"):
            self.view = {"1": "all", "2": "favorites"}[key]
            self.selected = self.offset = 0
            self.query = ""
        elif key == "/":
            self.prompt, self.buffer = "search", self.query
        elif key == "a":
            if self.job is None:
                self.prompt, self.buffer = "import", ""


def run(library, player):
    locale.setlocale(locale.LC_ALL, "")
    curses.wrapper(lambda screen: Terminal(screen, library, player).loop())
