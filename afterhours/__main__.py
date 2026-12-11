import argparse
from pathlib import Path
import sys

from .i18n import set_language, translate as tr
from .library import Library, scan
from .listening import Listening


def main():
    parser = argparse.ArgumentParser(prog="aurelin", description=tr("Aurelin — локальный музыкальный плеер."))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--gui", action="store_true", help=tr("оконный интерфейс GTK"))
    mode.add_argument("--tui", action="store_true", help=tr("терминальный интерфейс"))
    parser.add_argument("paths", nargs="*", type=Path, help=tr("аудиофайлы или папки для импорта"))
    options = parser.parse_args()
    terminal = options.tui or (not options.gui and sys.stdin.isatty())
    if terminal and not (sys.stdin.isatty() and sys.stdout.isatty()):
        parser.error(tr("--tui требует интерактивный терминал"))
    library = Library()
    try:
        set_language(library.setting("language", "ru"))
        imported, failed = scan(options.paths, (track.path for track in library.all()))
        library.add(imported)
        for path in failed:
            print(tr('Не удалось прочитать аудиофайл: {path}').format(path=path), file=sys.stderr)
        from .player import Player

        initial_volume = float(library.setting("volume", 0.75))
        player = Player(volume=initial_volume, listening=Listening(library))
        player.prime(library.all())
        try:
            if terminal:
                from .terminal import run
            else:
                from .desktop import run
            run(library, player)
        finally:
            if abs(player.volume - initial_volume) > 1e-6:
                library.save_setting("volume", player.volume)
            player.close()
    except (ImportError, ValueError, RuntimeError) as error:
        print(f"Aurelin: {error}", file=sys.stderr)
        return 1
    finally:
        library.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
