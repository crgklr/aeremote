"""Development aid: walk the demo through its screens and save a picture of each.

    tests/headless.sh .venv/bin/python tests/shots.py OUTDIR
"""
import os
import sys
import tempfile
import traceback

import gi

gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from aeremote.app import RemoteApp  # noqa: E402
from aeremote import app as app_module  # noqa: E402
from aeremote.demo import DemoRemote, _art  # noqa: E402

out = sys.argv[1]
heard = []


class SilentClicks:
    def play(self, what, down):
        heard.append((what, down))

    def wake(self): pass
    def close(self): pass


app_module.Clicks = SilentClicks
app = RemoteApp(DemoRemote, "io.github.aersuite.aeremote.Shots")


def shoot(name):
    win = app.get_active_window()
    for _ in range(50):  # there is nothing to take between a change and its drawing
        snap = Gtk.Snapshot()
        Gtk.WidgetPaintable.new(win).snapshot(snap, win.get_width() * 2, win.get_height() * 2)
        node = snap.to_node()
        if node:
            break
        GLib.MainContext.default().iteration(True)
    assert node, f"{name} is empty"
    win.get_renderer().render_texture(node, None).save_to_png(f"{out}/{name}.png")
    print(name, win.get_css_classes(), win.get_width(), win.get_height(), flush=True)


def script():
    yield 600
    win = app.get_active_window()
    pad = win.pad
    yield 900
    shoot("1-find")
    win._pick(win.tvs[1])
    yield 1300
    win.code._put("12")
    yield 300
    shoot("2-code")
    win.code._put("0000")
    yield 600
    shoot("3-wrong")
    yield 1200
    win.code._put("1234")
    yield 1500
    shoot("4-playing-code")
    win.code._put("1234")
    yield 3000
    shoot("5-remote")
    log, none = win.remote.log, Gdk.ModifierType(0)

    def expect(what, wanted):
        assert log == wanted, (what, log)
        print("ok  ", what, flush=True)
        log.clear()

    for _ in range(4):  # the keyboard repeats while an arrow is held
        win._key_down(None, Gdk.KEY_Left, 113, none)
    expect("held arrow presses once", [("press", "left")])
    win._key_up(None, Gdk.KEY_Left, 113, none)
    expect("and releases once", [("release", "left")])
    win._key_down(None, Gdk.KEY_Escape, 9, none)
    win._release_all()
    expect("losing focus lets go of keys", [("press", "back"), ("release", "back")])
    middle = pad.get_width() / 2, pad.get_height() / 2
    pad._begin(None, *middle)
    pad._end()
    expect("click selects", [("press", "select"), ("release", "select")])
    pad._begin(None, *middle)
    yield 500
    expect("long click holds", [("press", "select")])
    pad._end()
    expect("until let go", [("release", "select")])
    assert heard == [("pad", True), ("pad", False)] * 2, heard  # and nothing for the keyboard
    heard.clear()
    win.keys["back"]._set(True)
    win.keys["back"]._set(False)
    win.rocker._pressed(None, 1, 30, 20)
    win.rocker._released()
    win.rocker._released()
    pad._begin(None, 100, 200)
    pad._update(None, 60, -60)
    pad._end()
    assert heard == [("button", True), ("button", False)] * 2 + [("pad", True)], heard
    print("ok   clicks sound for buttons and pad; a swipe has no release", flush=True)
    log.clear()
    win._event("power", False)
    pad._begin(None, *middle)
    pad._end()
    expect("asleep: a click only wakes", [("release", "select")])
    yield 600
    pad._begin(None, pad.get_width() * 0.9, pad.get_height() * 0.5)
    yield 250
    shoot("6-press-right")
    pad._end()
    yield 300
    pad._begin(None, 100, 200)
    pad._update(None, 60, -60)
    win.keys["playpause"]._set(True)
    yield 200
    shoot("7-swipe")
    pad._end()
    win.keys["playpause"]._set(False)
    win._open_apps()
    yield 900
    shoot("8-apps")
    win._launch({"id": "Search", "name": "Search"})
    yield 1200
    win.entry.set_text("harbor li")
    yield 300
    shoot("9-typing")
    win._show_typing(None)
    icon = os.path.join(tempfile.mkdtemp(), "icon.png")  # without artwork, the app's icon stands in
    with open(icon, "wb") as fh:
        fh.write(_art())
    win._event("icons", {"example.app": icon})
    win._event("app", "example.app")
    win._event("artwork", None)
    yield 1200
    assert win.now.art.texture, "the app icon is not shown"
    shoot("11-app-icon")
    win._event("playing", None)
    win._event("volume", None)
    win._event("power", False)
    yield 900
    shoot("10-asleep")
    win.menu.popup()
    yield 700
    print(win.remote.log)
    win.close()


def step(steps):
    try:
        GLib.timeout_add(next(steps), lambda: step(steps) and False)
    except StopIteration:
        pass
    except Exception:
        traceback.print_exc()
        os._exit(1)


GLib.timeout_add_seconds(35, lambda: (print("TIMED OUT", flush=True), os._exit(3)))
app.connect("activate", lambda *_: step(script()))
sys.exit(app.run([]))
