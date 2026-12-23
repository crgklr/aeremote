"""Runs the real backend against pyatv's fake Apple TV, over real sockets.

    PYATV_SRC=/path/to/pyatv-0.18.0 .venv/bin/python tests/test_tv.py

PYATV_SRC is an unpacked pyatv source release (the fake TV lives in its tests).
"""
import asyncio
import logging
import os
import stat
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
home = tempfile.TemporaryDirectory()
os.environ["XDG_CONFIG_HOME"] = os.environ["XDG_CACHE_HOME"] = home.name
sys.path[:0] = [HERE, os.environ["PYATV_SRC"]]

from pyatv.conf import AppleTV, ManualService  # noqa: E402
from pyatv.const import KeyboardFocusState, PairingRequirement, Protocol  # noqa: E402
from pyatv.protocols.companion.api import SystemStatus  # noqa: E402
from tests.fake_device import FakeAppleTV  # noqa: E402
from tests.fake_device import companion as fake  # noqa: E402
import aeremote.tv as tv  # noqa: E402

logging.basicConfig(level=logging.INFO if "-v" in sys.argv else logging.CRITICAL)
seen, latest, hids = [], {}, []


def emit(event, value):
    seen.append((event, value))
    latest[event] = value


def until(what, check, seconds=6):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            print("ok  ", what, flush=True)
            return
        time.sleep(0.02)
    print("FAIL", what, "| last events:", seen[-6:], "| hid:", hids[-6:], flush=True)
    os._exit(1)


# Record exactly what arrives at the TV, in order.
for name, tag in (("handle__hidc", "button"), ("handle__hidt", "touch")):
    def wrap(original, tag):
        def handler(self, message):
            c = message["_c"]
            hids.append((tag, c["_hidC"], c["_hBtS"]) if tag == "button" else (tag, c["_tPh"], c["_cx"], c["_cy"]))
            return original(self, message)
        return handler
    setattr(fake.FakeCompanionService, name, wrap(getattr(fake.FakeCompanionService, name), tag))

loop = asyncio.new_event_loop()
threading.Thread(target=loop.run_forever, daemon=True).start()


def on_tv(fn):
    async def run():
        return fn()
    return asyncio.run_coroutine_threadsafe(run(), loop).result(5)


async def start():
    device = FakeAppleTV(loop, test_mode=False)
    device.add_service(Protocol.Companion)
    device.add_service(Protocol.MRP)
    await device.start()
    return device


device = asyncio.run_coroutine_threadsafe(start(), loop).result(10)
state, use = device.get_state(Protocol.Companion), device.get_usecase(Protocol.Companion)
mrp = device.get_usecase(Protocol.MRP)
state.rti_text, state._rti_focus_state = "", KeyboardFocusState.Unfocused
use.set_installed_apps({"com.example.one": "One", "com.example.two": "Two"})
reachable = True


async def find(self, **_where):
    if reachable:
        conf = AppleTV("127.0.0.1", "Test TV")
        conf.add_service(ManualService("test-id", Protocol.Companion, device.get_port(Protocol.Companion), {},
                                       pairing_requirement=PairingRequirement.Mandatory))
        conf.add_service(ManualService("test-mrp", Protocol.MRP, device.get_port(Protocol.MRP), {}))
        conf.apply(await self.storage.get_settings(conf))
        self.confs[conf.identifier] = conf


async def no_icons(_wanted, _path):
    pass

old = os.path.join(home.name, tv.OLD_NAME)
os.mkdir(old)
with open(os.path.join(old, "settings.json"), "w", encoding="utf-8") as fh:
    fh.write('{"names": {"x": "Den"}}')
tv.Remote._find = find
tv.Remote._download_icons = staticmethod(no_icons)
remote = tv.Remote(emit, lambda fn, *a: fn(*a))
until("the earlier settings are copied, and kept",
      lambda: remote.settings == {"names": {"x": "Den"}} and os.listdir(old) == ["settings.json"])
until("and stay private", lambda: stat.S_IMODE(os.stat(tv.config_dir()).st_mode) == 0o700)
remote.scan()
until("scan lists the TV, unpaired", lambda: latest.get("tvs") and not latest["tvs"][0]["paired"])
tv_id = latest["tvs"][0]["id"]

remote.pair(tv_id, "remote")
until("TV asked for a code", lambda: (latest.get("pairing") or {}).get("stage") == "code")
remote.pair_code("9999")
until("wrong code is refused", lambda: latest["pairing"]["stage"] == "wrong")
remote.pair(tv_id, "remote")
until("a new code is asked for", lambda: latest["pairing"]["stage"] == "code")
remote.pair_code("1111")
until("right code pairs", lambda: latest["pairing"]["stage"] == "done" and latest["pairing"]["tv"]["paired"])
keyfile = os.path.join(tv.config_dir(), "pyatv.json")
until("pairing keys are private", lambda: stat.S_IMODE(os.stat(keyfile).st_mode) == 0o600)

remote.connect(tv_id)
until("connected", lambda: latest.get("state") == "connected")
until("TV reported awake", lambda: latest.get("power") is True)
until("volume level known", lambda: latest.get("volume") == 10.0)
until("app list", lambda: [a["name"] for a in latest.get("apps", [])] == ["One", "Two"])

hids.clear()
for button in tv.BUTTONS:
    remote.tap(button)
expected = [("button", c.value, way) for c in tv.BUTTONS.values() for way in (1, 2)]
until("every button: down then up, in order", lambda: hids == expected)

hids.clear()
remote.press("home")
time.sleep(0.6)
assert hids == [("button", 7, 1)], hids
remote.release("home")
until("a held button stays down until let go", lambda: hids == [("button", 7, 1), ("button", 7, 2)])

hids.clear()
remote.touch("begin", 100, 500)
for x in range(110, 900, 10):
    remote.touch("move", x, 500)
    time.sleep(0.002)
remote.touch("end", 900, 500)
until("swipe arrives: press, moves, release", lambda: hids and hids[-1] == ("touch", 4, 900, 500))
xs = [h[2] for h in hids]
assert hids[0] == ("touch", 1, 100, 500) and xs == sorted(xs) and len(xs) > 10, hids

remote.mute()
until("mute", lambda: state.volume == 0 and latest["volume"] == 0)
remote.mute()
until("unmute restores the level", lambda: abs(state.volume - 10) < 0.01 and latest["volume"] > 9)

remote.launch("com.example.two")
until("app opens", lambda: state.active_app == "com.example.two")
remote.power(False)
until("sleep", lambda: not state.powered_on)
on_tv(lambda: use.set_system_status(SystemStatus.Asleep))
until("TV says it is asleep", lambda: latest["power"] is False)
remote.power(True)
until("wake", lambda: state.powered_on)

on_tv(lambda: setattr(state, "rti_focus_state", KeyboardFocusState.Focused))
until("text field appears", lambda: latest.get("typing") == "")
for text in ("h", "he", "hel", "hello", "hello k", "hello kart"):
    remote.type_text(text)
    time.sleep(0.01)
until("typing is mirrored", lambda: state.rti_text == "hello kart")
on_tv(lambda: setattr(state, "rti_focus_state", KeyboardFocusState.Unfocused))
until("text field goes away", lambda: latest["typing"] is None)

on_tv(lambda: mrp.example_video(title="A Film", total_time=600, position=30))
until("now playing", lambda: (latest.get("playing") or {}).get("title") == "A Film" and latest["playing"]["length"] == 600)
until("which app is playing", lambda: latest.get("app"))
until("no picture yet", lambda: "artwork" in latest and not latest["artwork"])
picture = b"a picture"  # turns up late, never flagged or announced: what some apps do
player = mrp.state.states[mrp.state.active_player]
on_tv(lambda: setattr(player, "artwork", picture))
until("a late, unannounced picture is still found", lambda: latest["artwork"] == picture)
asked = []


async def thumbnail(*about):
    asked.append(about)
    return b"from youtube"

tv.youtube.APP, tv.youtube.thumbnail = latest["app"], thumbnail
on_tv(lambda: mrp.example_video(title="A Clip", artist="A Channel", total_time=90, position=1))
until("YouTube without a picture: looked up by title, channel, length",
      lambda: latest["artwork"] == b"from youtube" and asked[0] == ("A Clip", "A Channel", 90))
on_tv(lambda: mrp.nothing_playing())
until("nothing playing", lambda: latest["playing"] is None)

reachable = False
seen.clear()
state.rti_session_uuid = None  # the fake never ends a text session when its client vanishes
on_tv(lambda: [c.transport.abort() for c in list(state.clients)])
until("a dropped link is noticed", lambda: ("state", "offline") in seen)
reachable = True
hids.clear()
remote.tap("select")
until("a press while offline reconnects and still lands",
      lambda: hids == [("button", 6, 1), ("button", 6, 2)] and latest["state"] == "connected")

remote.forget(tv_id)
until("forgetting removes the pairing", lambda: latest["tvs"] and not latest["tvs"][0]["paired"])
remote.close()
print("ALL PASSED", flush=True)
os._exit(0)
