"""The sound of the remote: a crisp click for buttons, a muted one for the touch surface.

The clicks are made here, not recorded, by imitating what makes the sound in a
real button: small impacts that ring its plastic shell. The audio device is opened as the pointer arrives, so a click is
heard at once, and closed again when the remote is left alone.
"""
import array
import logging
import math
import random
import threading

from gi.repository import GLib

try:
    import miniaudio
except ImportError:
    miniaudio = None

log = logging.getLogger("aeremote")
RATE = 48000
IDLE_SECONDS = 15


def _finish(samples, level):
    peak = max(map(abs, samples))
    return array.array("h", (int(32767 * level * s / peak) for s in samples))


def _tap(level, pitch=1.0):
    """The touch surface: a flat, dull tap. Two faint tones under soft noise, kept dark."""
    chance = random.Random(7)
    samples, smooth = [], 0.0
    for i in range(int(RATE * 0.045)):
        t = i / RATE
        value = sum(share * math.sin(math.tau * hz * pitch * t) * math.exp(-t * 1000 / fade)
                    for hz, share, fade in ((430, 0.35, 2.2), (560, 0.25, 1.8)))
        value += 0.9 * chance.uniform(-1, 1) * math.exp(-t * 1000 / 2.4)
        smooth += (value - smooth) * 0.06
        samples.append(smooth * min(1.0, i / 10))  # a hair of attack, so it doesn't crackle
    return _finish(samples, level)


# How the plastic shell rings when struck: (Hz, share, fade in ms). The pitches are
# unrelated on purpose; related ones would sound like a note.
SHELL = ((340, 0.50, 4.6), (870, 0.45, 3.4), (1430, 0.60, 2.7), (2210, 0.80, 2.0),
         (3170, 0.70, 1.5), (4450, 0.45, 1.0), (6300, 0.25, 0.6))


def _switch(impacts, level, pitch=1.0, seed=0):
    """A button: a few tiny impacts, each a burst of noise that rings the shell.

    impacts: (when in ms, strength, brightness 0 to 1).
    """
    chance = random.Random(seed)
    samples = [0.0] * int(RATE * 0.045)
    for when, strength, bright in impacts:
        start = int(RATE * when * chance.uniform(0.93, 1.07) / 1000)
        strength *= chance.uniform(0.92, 1.08)
        ring = [(math.tau * hz * pitch * chance.uniform(0.985, 1.015) / RATE,
                 share * (bright if hz > 1800 else 1.0), 1000 / RATE / fade, chance.uniform(0, math.tau))
                for hz, share, fade in SHELL]
        for i in range(len(samples) - start):
            value = sum(share * math.sin(turn * i + phase) * math.exp(-i * fade) for turn, share, fade, phase in ring)
            value += 1.6 * bright * chance.uniform(-1, 1) * math.exp(-i / (RATE * 0.00035))
            samples[start + i] += strength * value * min(1.0, (i + 1) / 4)
    return _finish(samples, level)


# The dome snaps, the button lands, the shell rattles. Coming up is the reverse, and lighter.
PRESS = (0, 0.45, 1.0), (3.6, 1.0, 0.8), (9.5, 0.16, 0.6)
RELEASE = (0, 0.8, 1.0), (2.4, 0.4, 0.7)
VARIANTS = 5   # no two real clicks are identical


def make_sounds():
    return {
        ("button", True): [_switch(PRESS, 0.34, seed=n) for n in range(VARIANTS)],
        ("button", False): [_switch(RELEASE, 0.16, 1.14, seed=50 + n) for n in range(VARIANTS)],
        ("pad", True): [_tap(0.24)],
        ("pad", False): [_tap(0.09, 1.15)],
    }


class Clicks:
    def __init__(self):
        self._playing = []   # [samples, position]; the audio thread takes finished ones out
        self._device = None
        self._idle = 0
        self._broken = miniaudio is None
        self._sounds = None
        if not self._broken:  # takes a moment, so not while the window is opening
            threading.Thread(target=self._prepare, daemon=True, name="clicks").start()

    def _prepare(self):
        self._sounds = make_sounds()

    def wake(self):
        """Have the audio device open and ready."""
        if self._broken:
            return
        if self._idle:
            GLib.source_remove(self._idle)
        self._idle = GLib.timeout_add_seconds(IDLE_SECONDS, self._sleep)
        if self._device:
            return
        try:
            self._device = miniaudio.PlaybackDevice(output_format=miniaudio.SampleFormat.SIGNED16, nchannels=1,
                                                    sample_rate=RATE, buffersize_msec=10, app_name="AeRemote")
            mixer = self.mix()
            next(mixer)
            self._device.start(mixer)
        except miniaudio.MiniaudioError as err:
            log.info("no click sounds: %s", err)
            self._broken = True

    def play(self, what, down):
        self.wake()
        if self._device and self._sounds:
            self._playing.append([random.choice(self._sounds[what, down]), 0])

    def mix(self):
        wanted = yield b""
        while True:
            out = [0] * wanted
            for voice in list(self._playing):
                samples, start = voice
                part = samples[start:start + wanted]
                for i, sample in enumerate(part):
                    out[i] += sample
                voice[1] += wanted
                if voice[1] >= len(samples):
                    self._playing.remove(voice)
            wanted = yield array.array("h", (min(max(s, -32768), 32767) for s in out))

    def _sleep(self):
        self._idle = 0
        self.close()
        return GLib.SOURCE_REMOVE

    def close(self):
        device, self._device = self._device, None
        if device:
            device.close()
        self._playing.clear()
