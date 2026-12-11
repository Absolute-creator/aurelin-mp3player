"""Desktop tools for playlists, artwork, themes and listening history."""

from math import sin

from .artwork import blur_background, import_cover, import_image
from .bar_preferences import Appearance, STYLES
from .library import ASSETS, DEFAULT_PLAYLIST_ICON, PLAYLIST_ICONS
from .desktop_widgets import box, button, label
from .listening import elapsed_label, summary
from . import themes
from .visualizer import BANDS, Visualizer

from gi.repository import Gdk, GdkPixbuf, GLib, Gtk


def dialog(window, title, size=440, save=True):
    modal = Gtk.Dialog(title=title, transient_for=window, modal=True, destroy_with_parent=True)
    modal.get_style_context().add_class("dialog-shell")
    modal.set_default_size(size, -1)
    if save:
        modal.add_button("Отмена", Gtk.ResponseType.CANCEL)
        modal.add_button("Сохранить", Gtk.ResponseType.OK)
        modal.set_default_response(Gtk.ResponseType.OK)
    else:
        modal.add_button("Закрыть", Gtk.ResponseType.CLOSE)
    body = box(True, 12)
    body.set_border_width(18)
    body.pack_start(label(title, "dialog-title"), False, False, 0)
    modal.get_content_area().pack_start(body, True, True, 0)
    return modal, body


def field(body, title, value="", placeholder=""):
    text = Gtk.Entry(text=value, placeholder_text=placeholder, activates_default=True)
    text.get_accessible().set_name(title)
    body.pack_start(label(title, "dialog-note"), False, False, 0)
    body.pack_start(text, False, False, 0)
    return text


def confirm_form(modal, body, save):
    error = label("", "notice")
    error.set_ellipsize(0)
    error.set_line_wrap(True)
    body.pack_start(error, False, False, 0)
    modal.show_all()
    try:
        while modal.run() == Gtk.ResponseType.OK:
            try:
                return save()
            except (OSError, ValueError) as problem:
                error.set_text(str(problem))
    finally:
        modal.destroy()
    return None


def name_playlist(window, playlist=None):
    names = window.library.playlists()
    modal, body = dialog(window, "Новый плейлист" if playlist is None else "Настроить плейлист")
    name = field(body, "Название", names.get(playlist, ""))
    model = Gtk.ListStore(str, str)
    picker = Gtk.ComboBox(model=model, id_column=0)
    icon_renderer = Gtk.CellRendererPixbuf()
    caption = Gtk.CellRendererText()
    picker.pack_start(icon_renderer, False)
    picker.add_attribute(icon_renderer, "icon-name", 0)
    picker.pack_start(caption, True)
    picker.add_attribute(caption, "text", 1)
    for icon, title in PLAYLIST_ICONS.items():
        model.append((icon, title))
    picker.set_active_id(window.library.playlist_icons().get(playlist, DEFAULT_PLAYLIST_ICON))
    picker.get_accessible().set_name("Иконка плейлиста")
    body.pack_start(label("Иконка", "dialog-note"), False, False, 0)
    body.pack_start(picker, False, False, 0)
    name.grab_focus()
    return confirm_form(modal, body, lambda: window.library.save_playlist(
        name.get_text(), playlist, picker.get_active_id()
    ))


def confirm_delete(window, name):
    prompt = Gtk.MessageDialog(
        transient_for=window, modal=True, message_type=Gtk.MessageType.QUESTION,
        buttons=Gtk.ButtonsType.CANCEL, text=f"Удалить плейлист «{name}»?",
    )
    prompt.format_secondary_text("Треки останутся в медиатеке.")
    prompt.add_button("Удалить", Gtk.ResponseType.ACCEPT)
    try:
        return prompt.run() == Gtk.ResponseType.ACCEPT
    finally:
        prompt.destroy()


def choose_playlist(window, track):
    playlists = window.library.playlists()
    if not playlists:
        return name_playlist(window)
    modal, body = dialog(window, "Добавить в плейлист")
    modal.add_button("Новый плейлист", Gtk.ResponseType.APPLY)
    body.pack_start(label(track.title, "dialog-note"), False, False, 0)
    choices = Gtk.ComboBoxText()
    for key, name in playlists.items():
        choices.append(str(key), name)
    choices.set_active(0)
    body.pack_start(choices, False, False, 0)
    modal.show_all()
    response = modal.run()
    selected = choices.get_active_id()
    modal.destroy()
    if response == Gtk.ResponseType.OK and selected is not None:
        return int(selected)
    if response == Gtk.ResponseType.APPLY:
        return name_playlist(window)
    return None


def image_picker(parent, title):
    picker = Gtk.FileChooserNative.new(title, parent, Gtk.FileChooserAction.OPEN, "Выбрать", "Отмена")
    images = Gtk.FileFilter()
    images.set_name("Изображения")
    images.add_pixbuf_formats()
    picker.add_filter(images)
    response = picker.run()
    filename = picker.get_filename() if response == Gtk.ResponseType.ACCEPT else None
    picker.destroy()
    return filename


def edit_track(window, track):
    modal, body = dialog(window, "Редактировать трек")
    title = field(body, "Название", track.title, "Исходное название")
    cover_path = track.cover
    photo_label = label("Своя обложка" if cover_path else "Исходная обложка", "dialog-note")

    def choose_cover():
        nonlocal cover_path
        filename = image_picker(modal, "Выберите обложку")
        if filename:
            cover_path = filename
            photo_label.set_text(cover_path.rsplit("/", 1)[-1])

    def reset_cover():
        nonlocal cover_path
        cover_path = ""
        photo_label.set_text("Исходная обложка")

    body.pack_start(photo_label, False, False, 0)
    actions = box(spacing=8)
    actions.pack_start(button("Выбрать изображение", choose_cover), False, False, 0)
    actions.pack_start(button("Сбросить обложку", reset_cover), False, False, 0)
    body.pack_start(actions, False, False, 0)

    def save():
        cover = import_cover(window.library, cover_path) if cover_path and cover_path != track.cover else cover_path
        window.library.edit_track(track, title.get_text(), cover)
        return True

    return confirm_form(modal, body, save)


def show_settings(window):
    modal, body = dialog(window, "Настройки", 450, save=False)
    modal.add_button("Внешний вид мини-плеера", Gtk.ResponseType.APPLY)
    for caption, setting, default, apply in (
        ("Мини-плеер поверх окон", "mini_player", "on", window.apply_mini_player),
        ("Зафиксировать положение мини-плеера", "mini_locked", "on", window.apply_mini_lock),
        ("Анимации воспроизведения и переходов", "motion", "on", window.apply_motion),
    ):
        toggle = Gtk.CheckButton(label=caption, active=window.library.setting(setting, default) == "on")

        def changed(widget, key=setting, refresh=apply):
            window.library.save_setting(key, "on" if widget.get_active() else "off")
            refresh()

        toggle.connect("toggled", changed)
        body.pack_start(toggle, False, False, 0)
    hint = Gtk.Label(label="В разблокированном режиме перетащите плеер за обложку или название.",
                     xalign=0, wrap=True)
    hint.get_style_context().add_class("dialog-note")
    body.pack_start(hint, False, False, 0)
    reset = button("Вернуть в правый нижний угол", window.reset_mini_position)
    reset.set_halign(Gtk.Align.START)
    body.pack_start(reset, False, False, 0)
    modal.show_all()
    response = modal.run()
    modal.destroy()
    if response == Gtk.ResponseType.APPLY:
        bar_appearance(window)


def slider(body, title, current, minimum, maximum, unit):
    scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, minimum, maximum, 1)
    scale.set_value(current)
    scale.set_value_pos(Gtk.PositionType.RIGHT)
    scale.connect("format-value", lambda _, value: f"{value:.0f}{unit}")
    scale.get_accessible().set_name(title)
    line = box(spacing=10)
    caption = label(title)
    caption.set_size_request(158, -1)
    line.pack_start(caption, False, False, 0)
    line.pack_start(scale, True, True, 0)
    body.pack_start(line, False, False, 0)
    return scale


def bar_appearance(window):
    current = window.mini_appearance
    modal, body = dialog(window, "Внешний вид мини-плеера", 634)
    picker = Gtk.ComboBoxText()
    for key, title in STYLES.items():
        picker.append(key, title)
    picker.set_active_id(current.style)
    picker.get_accessible().set_name("Визуализация")
    line = box(spacing=10)
    caption = label("Визуализация")
    caption.set_size_request(158, -1)
    line.pack_start(caption, False, False, 0)
    line.pack_start(picker, True, True, 0)
    body.pack_start(line, False, False, 0)

    width = slider(body, "Ширина", current.width, 320, 540, " px")
    cover_size = slider(body, "Размер обложки", current.cover, 32, 72, " px")
    radius = slider(body, "Скругление", current.radius, 0, 32, " px")
    opacity = slider(body, "Непрозрачность фона", current.opacity, 55, 100, "%")
    progress = Gtk.CheckButton(label="Показывать прогресс трека", active=current.progress)
    body.pack_start(progress, False, False, 0)

    preview_surface = box(True, style="bar-preview-surface")
    preview = box(True, 7, "mini-card")
    preview.set_halign(Gtk.Align.CENTER)
    preview_surface.pack_start(preview, False, False, 0)
    preview_row = box(spacing=7)
    preview.pack_start(preview_row, True, True, 0)
    asset = GdkPixbuf.Pixbuf.new_from_file(str(ASSETS / "icon.png"))
    art = Gtk.Image()
    last_size = None
    preview_row.pack_start(art, False, False, 0)
    names = box(True, 3)
    names.set_valign(Gtk.Align.CENTER)
    names.pack_start(label("Aurelin", "mini-title"), False, False, 0)
    names.pack_start(label("Предпросмотр", "muted"), False, False, 0)
    preview_row.pack_start(names, True, True, 0)
    visualization = Visualizer(current.style)
    visualization.set_valign(Gtk.Align.CENTER)
    preview_row.pack_start(visualization, False, False, 0)
    sample_progress = Gtk.ProgressBar(fraction=.44)
    sample_progress.set_no_show_all(True)
    preview.pack_start(sample_progress, False, False, 0)
    body.pack_start(preview_surface, False, False, 0)
    provider = Gtk.CssProvider()
    preview.get_style_context().add_provider(provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)

    def preferences():
        return Appearance(
            style=picker.get_active_id(), width=round(width.get_value()), cover=round(cover_size.get_value()),
            radius=round(radius.get_value()), opacity=round(opacity.get_value()), progress=progress.get_active(),
        )

    def refresh_preview(*_):
        nonlocal last_size
        choice = preferences()
        preview.set_size_request(choice.width, -1)
        if last_size != choice.cover:
            last_size = choice.cover
            art.set_from_pixbuf(asset.scale_simple(last_size, last_size, GdkPixbuf.InterpType.BILINEAR))
        visualization.set_size_request(72 if choice.width < 380 else 88, max(34, choice.cover - 4))
        visualization.set_style(choice.style)
        sample_progress.set_visible(choice.progress)
        provider.load_from_data(choice.css().encode())

    def animate_preview():
        t = visualization.phase
        samples = []
        for index, (first, last) in enumerate(BANDS):
            samples.extend([.46 + .36 * sin(t * 2.5 + index)] * (last - first))
        visualization.advance(samples, window.motion)
        return GLib.SOURCE_CONTINUE

    for widget, signal in ((picker, "changed"), (width, "value-changed"),
                           (cover_size, "value-changed"), (radius, "value-changed"),
                           (opacity, "value-changed"), (progress, "toggled")):
        widget.connect(signal, refresh_preview)
    refresh_preview()
    timer = GLib.timeout_add(33, animate_preview)
    try:
        confirm_form(modal, body, lambda: window.apply_mini_appearance(preferences()))
    finally:
        GLib.source_remove(timer)


def choose_theme(window):
    modal, body = dialog(window, "Темы оформления", 470, save=False)
    modal.add_button("Своя тема", Gtk.ResponseType.APPLY)
    name, _ = themes.selection(window.library)
    choices = Gtk.ComboBoxText()
    for item in themes.available(window.library):
        choices.append(item, item)
    choices.set_active_id(name)

    def apply(widget):
        window.library.save_setting("theme", widget.get_active_id())
        window.apply_theme()

    choices.connect("changed", apply)
    body.pack_start(choices, False, False, 0)
    modal.show_all()
    response = modal.run()
    modal.destroy()
    if response == Gtk.ResponseType.APPLY:
        custom_theme(window)


def custom_theme(window):
    current, colors = themes.selection(window.library)
    modal, body = dialog(window, "Своя тема")
    name = field(body, "Название", "" if current in themes.BUILTINS else current, "Например, Лунный свет")
    inputs = []
    for caption, color in zip(themes.COLOR_NAMES, colors):
        line = box(spacing=10)
        value = Gdk.RGBA()
        value.parse(color)
        picker = Gtk.ColorButton(rgba=value)
        picker.set_title(caption)
        picker.get_accessible().set_name(caption)
        inputs.append(picker)
        line.pack_start(label(caption), True, True, 0)
        line.pack_end(picker, False, False, 0)
        body.pack_start(line, False, False, 0)

    options = themes.effects_for(window.library, current)
    filename = options.background
    backdrop = label("Фоновое изображение выбрано" if filename else "Фон из цветов темы", "dialog-note")

    def choose_background():
        nonlocal filename
        selected = image_picker(modal, "Выберите фоновое изображение")
        if selected:
            filename = selected
            backdrop.set_text(filename.rsplit("/", 1)[-1])

    def clear_background():
        nonlocal filename
        filename = ""
        backdrop.set_text("Фон из цветов темы")

    body.pack_start(backdrop, False, False, 0)
    background_actions = box(spacing=8)
    background_actions.pack_start(button("Выбрать изображение", choose_background), False, False, 0)
    background_actions.pack_start(button("Сбросить фон", clear_background), False, False, 0)
    body.pack_start(background_actions, False, False, 0)

    blur = slider(body, "Размытие фона", options.blur, 0, 30, " px")
    glass = slider(body, "Стеклянность", options.glass, 0, 100, "%")

    def save():
        colors = []
        for picker in inputs:
            color = picker.get_rgba()
            colors.append("#" + "".join(f"{round(channel*255):02x}"
                                        for channel in (color.red, color.green, color.blue)))
        background = filename
        if filename and filename != options.background:
            background = import_image(window.library.location / "backgrounds", filename, 1600)
        amount = round(blur.get_value())
        blurred = blur_background(background, amount)
        effects = themes.Effects(background, blurred, amount, round(glass.get_value()))
        themes.save(window.library, name.get_text(), colors, effects)
        window.apply_theme()

    confirm_form(modal, body, save)


def show_statistics(window):
    modal, body = dialog(window, "Статистика прослушивания", 620, save=False)
    period = Gtk.ComboBoxText()
    for key, title in (("all", "За всё время"), ("7", "Последние 7 дней"), ("30", "Последние 30 дней")):
        period.append(key, title)
    period.set_active_id("all")
    period.set_halign(Gtk.Align.START)
    body.pack_start(period, False, False, 0)
    results = box(True, 13)
    body.pack_start(results, False, False, 0)

    def fill(*_):
        if window.player.listening:
            window.player.listening.flush()
        for child in results.get_children():
            results.remove(child)
        key = period.get_active_id()
        data = summary(window.library, None if key == "all" else int(key))
        cards = box(spacing=8)
        cards.set_homogeneous(True)
        for value, name in ((elapsed_label(data["seconds"]), "Время"), (str(data["plays"]), "Запуски"),
                            (str(data["tracks"]), "Треки"), (str(data["days"]), "Активные дни")):
            card = box(True, 5, "card")
            card.pack_start(label(value, "stat-value"), False, False, 0)
            card.pack_start(label(name, "dialog-note"), False, False, 0)
            cards.pack_start(card, True, True, 0)
        results.pack_start(cards, False, False, 0)
        results.pack_start(label("По часам суток", "section-title"), False, False, 0)
        chart = box(spacing=4)
        chart.set_homogeneous(True)
        top = max(max(data["hours"]), 1)
        for hour, seconds in enumerate(data["hours"]):
            bar = Gtk.LevelBar.new_for_interval(0, top)
            bar.set_orientation(Gtk.Orientation.VERTICAL)
            bar.set_inverted(True)
            bar.set_value(seconds)
            bar.set_size_request(10, 70)
            bar.set_tooltip_text(f"{hour:02d}:00 · {elapsed_label(seconds)}")
            bar.get_accessible().set_name(f"{hour:02d}:00 · {elapsed_label(seconds)}")
            chart.pack_start(bar, True, True, 0)
        results.pack_start(chart, False, False, 0)
        ticks = box()
        ticks.set_homogeneous(True)
        for text in ("00:00", "04:00", "08:00", "12:00", "16:00", "20:00"):
            ticks.pack_start(label(text, "dialog-note"), True, True, 0)
        results.pack_start(ticks, False, False, 0)
        results.pack_start(label("Чаще всего", "section-title"), False, False, 0)
        names = {track.key: track.title for track in window.library.all()}
        for track, (seconds, plays) in data["top"][:5]:
            row = box(spacing=8)
            row.pack_start(label(names.get(track, track.rsplit("/", 1)[-1])), True, True, 0)
            row.pack_end(label(f"{plays} запусков · {elapsed_label(seconds)}", "dialog-note"), False, False, 0)
            results.pack_start(row, False, False, 0)
        if not data["top"]:
            results.pack_start(label("Здесь появятся треки после прослушивания.", "dialog-note"), False, False, 0)
        results.show_all()

    fill()
    period.connect("changed", fill)
    modal.show_all()
    modal.run()
    modal.destroy()
