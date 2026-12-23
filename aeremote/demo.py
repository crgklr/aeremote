"""A pretend Apple TV, for trying the window without one. Any code but 0000 pairs."""
import time

from gi.repository import GdkPixbuf, GLib


def _art():
    size = 200
    data = bytearray()
    for y in range(size):
        for x in range(size):
            sun = (x - 100) ** 2 + (y - 88) ** 2 < 46 ** 2 and y < 126
            sea = y >= 126
            t = y / size
            data += bytes((255, 214, 140) if sun else
                          (int(70 - 40 * t), int(40 + 20 * t), int(120 - 20 * t)) if sea else
                          (int(120 + 130 * t), int(50 + 90 * t), int(150 - 40 * t)))
    image = GdkPixbuf.Pixbuf.new_from_bytes(GLib.Bytes.new(bytes(data)), GdkPixbuf.Colorspace.RGB, False, 8,
                                            size, size, size * 3)
    return bytes(image.save_to_bufferv("png", [], [])[1])


class DemoRemote:
    def __init__(self, emit, post):
        self._emit, self.settings = emit, {}
        self.tvs = [{"id": str(i), "name": n, "model": "Apple TV 4K", "paired": False, "playing": True}
                    for i, n in enumerate(("Living Room", "Bedroom", "Upstairs"))]
        self.volume, self.muted, self.running, self.position = 40, 0, True, 1312
        self.pairing = None
        self.log = []

    def _later(self, ms, event, value=None):
        GLib.timeout_add(ms, lambda: self._emit(event, value) and False)

    def scan(self):
        self._emit("scanning", True)
        self._later(700, "tvs", self.tvs)
        self._later(750, "scanning", False)

    def pair(self, tv_id, what):
        self.pairing = (tv_id, what)
        self._later(600, "pairing", {"stage": "code", "what": what})

    def pair_code(self, code):
        tv_id, what = self.pairing
        tv = self.tvs[int(tv_id)]
        if code == "0000":
            self._later(400, "pairing", {"stage": "wrong", "what": what})
            return
        tv.update({"paired": True} if what == "remote" else {"playing": False})
        self._later(400, "pairing", {"stage": "done", "what": what, "tv": dict(tv)})

    def connect(self, tv_id):
        self._later(300, "state", "connected")
        self._later(310, "power", True)
        self._later(320, "volume", self.volume)
        self._later(330, "apps", [{"id": n, "name": n} for n in (
            "TV", "Music", "Photos", "Arcade", "Podcasts", "Fitness", "Settings", "App Store", "Search")])
        if not self.tvs[int(tv_id)]["playing"]:
            GLib.timeout_add(700, lambda: self._playing() and False)
            self._later(720, "artwork", _art())

    def _playing(self):
        self._emit("playing", {"title": "The Long Way Home", "detail": "Harbor Lights · S2 E4", "app": "TV",
                               "running": self.running, "position": self.position, "length": 3130,
                               "at": time.monotonic()})

    def press(self, button):
        self.log.append(("press", button))
        if button == "playpause":
            self.running = not self.running
            self._playing()
        elif button in ("volup", "voldown"):
            self.volume = min(max(self.volume + (4 if button == "volup" else -4), 0), 100)
            self._emit("volume", self.volume)

    def release(self, button):
        self.log.append(("release", button))

    def touch(self, phase, x, y):
        self.log.append((phase, int(x), int(y)))

    def power(self, on):
        self._later(500, "power", on)

    def mute(self):
        self.volume, self.muted = (0, self.volume) if self.volume else (self.muted or 20, 0)
        self._emit("volume", self.volume)

    def seek(self, seconds):
        self.position = seconds
        self._playing()

    def launch(self, app_id):
        if app_id == "Search":
            self._later(400, "typing", "")

    def type_text(self, text):
        self.log.append(("type", text))

    def forget(self, tv_id):
        self.tvs[int(tv_id)].update(paired=False, playing=True)

    def pair_cancel(self): pass
    def check(self): pass
    def disconnect(self): pass
    def close(self): pass
    def save_settings(self): pass
