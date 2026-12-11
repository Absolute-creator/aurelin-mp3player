"""GStreamer playback and queue control for both interfaces."""

import random

import gi

gi.require_version("Gst", "1.0")
from gi.repository import Gst

from .i18n import translate as tr


class Player:
    def __init__(self, track=None, volume=0.75, audio_sink=None, listening=None):
        Gst.init(None)
        self.pipeline = Gst.ElementFactory.make("playbin", "aurelin-player")
        if self.pipeline is None:
            raise RuntimeError(tr("Установите gstreamer1.0-plugins-base."))
        self.pipeline.set_property("flags", 2)  # Audio only, including for files with cover art.
        self.auto_sink = None
        if audio_sink is None:
            self.auto_sink = Gst.ElementFactory.make("autoaudiosink")
            if self.auto_sink is None:
                raise RuntimeError(tr("Установите gstreamer1.0-plugins-good для вывода звука."))
            audio_sink = self.auto_sink
        self.pipeline.set_property("audio-sink", audio_sink)
        self.bus = self.pipeline.get_bus()
        self.current = track
        self.queue = [track] if track else []
        self.remaining = []
        self.history = []
        self.loaded = False
        self.playing = False
        self.error = ""
        self.shuffle = False
        self.repeat = "off"
        self.volume = 0
        self.revision = 0
        self.session = 0
        self.listening = listening
        self.spectrum = ()
        self.set_volume(volume)

    def enable_spectrum(self):
        meter = Gst.ElementFactory.make("spectrum")
        if meter is not None:
            meter.set_property("bands", 36)
            meter.set_property("interval", 65 * Gst.MSECOND)
            meter.set_property("threshold", -75)
            self.pipeline.set_property("audio-filter", meter)

    @property
    def upcoming(self):
        return list(self.remaining)

    def prime(self, tracks):
        if not self.current and tracks:
            self.current = tracks[0]
            self.queue = list(tracks)
            self._prepare_remaining()
            self.revision += 1

    def update_track(self, track):
        if self.current and self.current.key == track.key:
            self.current = track
        for items in (self.queue, self.remaining, self.history):
            for index, item in enumerate(items):
                if item.key == track.key:
                    items[index] = track
        self.revision += 1

    def _prepare_remaining(self):
        if self.shuffle:
            self.remaining = [track for track in self.queue if track != self.current]
            random.shuffle(self.remaining)
        else:
            index = self.queue.index(self.current)
            self.remaining = self.queue[index + 1:]

    def _stop(self):
        self._sample_listening()
        self.pipeline.set_state(Gst.State.NULL)
        self.loaded = self.playing = False
        self.spectrum = ()
        self._sample_listening()

    def _start(self, track):
        self._stop()
        self.current = track
        self.error = ""
        self.session += 1
        self.pipeline.set_property("uri", track.uri)
        self.loaded = self.playing = True
        self.revision += 1
        self.pipeline.set_state(Gst.State.PLAYING)

    def play(self, track, tracks):
        self.current = track
        self.queue = list(tracks)
        self.history.clear()
        self._prepare_remaining()
        self._start(track)

    def toggle(self):
        if not self.current:
            return
        if not self.loaded:
            self._start(self.current)
            return
        self._sample_listening()
        self.playing = not self.playing
        if not self.playing:
            self._sample_listening()
        self.pipeline.set_state(Gst.State.PLAYING if self.playing else Gst.State.PAUSED)
        self.revision += 1

    def next(self, automatic=False):
        if self.current is None:
            return
        if automatic and self.repeat == "one":
            self._start(self.current)
            return
        if not self.remaining and self.repeat == "all" and self.queue:
            self.remaining = list(self.queue)
            if self.shuffle:
                self.remaining.remove(self.current)
                random.shuffle(self.remaining)
                if not self.remaining:
                    self.remaining = [self.current]
        if self.remaining:
            self.history.append(self.current)
            self._start(self.remaining.pop(0))
        elif automatic:
            self._stop()
            self.revision += 1

    def previous(self):
        if self.position() > 3 and self.seek(0):
            return
        if self.history:
            self.remaining.insert(0, self.current)
            self._start(self.history.pop())
        elif self.current in self.queue:
            index = self.queue.index(self.current)
            if not self.shuffle and index > 0:
                self.remaining.insert(0, self.current)
                self._start(self.queue[index - 1])
            else:
                self.seek(0)

    def toggle_shuffle(self):
        self.shuffle = not self.shuffle
        if self.current:
            self._prepare_remaining()
        self.revision += 1

    def cycle_repeat(self):
        self.repeat = {"off": "all", "all": "one", "one": "off"}[self.repeat]
        self.revision += 1

    def position(self):
        if self.loaded:
            ok, value = self.pipeline.query_position(Gst.Format.TIME)
            if ok:
                return max(0, value / Gst.SECOND)
        return 0

    def duration(self):
        if self.loaded:
            ok, value = self.pipeline.query_duration(Gst.Format.TIME)
            if ok and value > 0:
                return value / Gst.SECOND
        return self.current.duration if self.current else 0

    def seek(self, seconds):
        duration = self.duration()
        if self.loaded and duration > 0:
            target = int(max(0, min(seconds, max(0, duration - 0.05))) * Gst.SECOND)
            return self.pipeline.seek_simple(Gst.Format.TIME, Gst.SeekFlags.FLUSH | Gst.SeekFlags.ACCURATE, target)
        return False

    def set_volume(self, value):
        self.volume = max(0, min(1, value))
        self.pipeline.set_property("volume", self.volume)

    def poll(self):
        mask = Gst.MessageType.ERROR | Gst.MessageType.EOS | Gst.MessageType.ELEMENT
        message = self.bus.pop_filtered(mask)
        while message is not None and message.type == Gst.MessageType.ELEMENT:
            info = message.get_structure()
            if info is not None and info.get_name() == "spectrum" and self.playing:
                # GstValueList is not directly marshalled by PyGObject.
                found, values = info.get_list("magnitude")
                if found:
                    self.spectrum = tuple(
                        max(0., min(1., (values.get_nth(index) + 73) / 58))
                        for index in range(values.n_values)
                    )
            message = self.bus.pop_filtered(mask)
        if message is None:
            if self._using_dummy_sink():
                self.error = tr("GStreamer не нашёл устройство вывода звука.")
                self._stop()
                self.revision += 1
            else:
                self._sample_listening()
            return
        if message.type == Gst.MessageType.EOS:
            self.next(automatic=True)
        else:
            error, _ = message.parse_error()
            self.error = tr('Ошибка воспроизведения · {error}').format(error=error.message)
            self._stop()
            self.revision += 1

    def _using_dummy_sink(self):
        if not (self.loaded and self.auto_sink):
            return False
        _, state, _ = self.pipeline.get_state(0)
        if state < Gst.State.PAUSED:
            return False
        sink = self.auto_sink.get_child_by_index(0)
        return sink is not None and sink.get_factory().get_name() == "fakesink"

    def _sample_listening(self):
        if self.listening and self.current:
            playing = self.playing and self.pipeline.get_state(0)[1] == Gst.State.PLAYING
            if playing:
                playing = not self._using_dummy_sink()
            self.listening.sample(self.current, self.session, playing)

    def close(self):
        self._stop()
        if self.listening:
            self.listening.flush()
