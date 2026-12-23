"""The window."""
import os
import time

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GdkPixbuf, Gio, GLib, Graphene, Gsk, Gtk  # noqa: E402

from .clicks import Clicks  # noqa: E402
from .pad import Pad  # noqa: E402
from .widgets import CodeField, Glyph, Rocker, RoundButton  # noqa: E402

APP_ID = "io.github.aersuite.aeremote"
KEYS = {
    Gdk.KEY_Up: "up", Gdk.KEY_Down: "down", Gdk.KEY_Left: "left", Gdk.KEY_Right: "right",
    Gdk.KEY_KP_Up: "up", Gdk.KEY_KP_Down: "down", Gdk.KEY_KP_Left: "left", Gdk.KEY_KP_Right: "right",
    Gdk.KEY_Return: "select", Gdk.KEY_KP_Enter: "select",
    Gdk.KEY_Escape: "back", Gdk.KEY_BackSpace: "back",
    Gdk.KEY_space: "playpause", Gdk.KEY_h: "home", Gdk.KEY_Home: "home",
}
VOLUME_KEYS = {Gdk.KEY_plus: 1, Gdk.KEY_equal: 1, Gdk.KEY_KP_Add: 1, Gdk.KEY_minus: -1, Gdk.KEY_KP_Subtract: -1}


def clock(seconds):
    seconds = max(int(seconds), 0)
    hours, rest = divmod(seconds, 3600)
    return f"{hours}:{rest // 60:02}:{rest % 60:02}" if hours else f"{rest // 60}:{rest % 60:02}"


def load_texture(data):
    try:
        return Gdk.Texture.new_from_bytes(GLib.Bytes.new(data)) if data else None
    except GLib.Error:
        return None


def main_color(image):
    """An icon's strongest color as a top-to-bottom wash. (Icons are mostly white
    or black; blurring one like a photo gives gray.)"""
    image = image.scale_simple(24, 24, GdkPixbuf.InterpType.BILINEAR)
    data, step, row = image.get_pixels(), image.get_n_channels(), image.get_rowstride()
    total, mix = 0.0, [0.0, 0.0, 0.0]
    for y in range(24):
        for x in range(24):
            pixel = data[y * row + x * step:][:3]
            weight = (max(pixel) - min(pixel)) ** 2 + 1
            total += weight
            mix = [m + weight * p for m, p in zip(mix, pixel)]
    color = [m / total for m in mix]
    shades = b"".join(bytes(int(c * shade) for c in color) for shade in (0.95, 0.75, 0.5, 0.3))
    return Gdk.MemoryTexture.new(1, 4, Gdk.MemoryFormat.R8G8B8, GLib.Bytes.new(shades), 3)


def link(label, action):
    button = Gtk.Button(label=label, css_classes=["text-key"], halign=Gtk.Align.CENTER)
    button.connect("clicked", lambda *_: action())
    return button


class Picture(Gtk.Widget):
    """An image cropped to fill a fixed, rounded frame."""
    __gtype_name__ = "NixPicture"

    def __init__(self, width, height, css, shaped=False):
        """shaped: keep the height but take the width from the picture, within reason."""
        self.shaped = shaped
        super().__init__(css_classes=[css], overflow=Gtk.Overflow.HIDDEN, halign=Gtk.Align.CENTER,
                         valign=Gtk.Align.CENTER)
        self.size, self.texture = (width, height), None

    def set_texture(self, texture):
        self.texture = texture
        if self.shaped:
            height = self.size[1]
            shape = texture.get_width() / texture.get_height() if texture else 1
            self.size = (round(height * min(max(shape, 0.67), 1.78)), height)
            self.queue_resize()
        self.queue_draw()

    def do_measure(self, orientation, _for_size):
        size = self.size[orientation == Gtk.Orientation.VERTICAL]
        return size, size, -1, -1

    def do_snapshot(self, snapshot):
        if self.texture:
            w, h = self.get_width(), self.get_height()
            tw, th = self.texture.get_width(), self.texture.get_height()
            scale = max(w / tw, h / th)
            tw, th = tw * scale, th * scale
            snapshot.append_scaled_texture(self.texture, Gsk.ScalingFilter.TRILINEAR,
                                           Graphene.Rect().init((w - tw) / 2, (h - th) / 2, tw, th))


class Backdrop(Gtk.Widget):
    """The window's background: a soft wash of color from whatever is playing."""
    __gtype_name__ = "NixBackdrop"

    def __init__(self):
        super().__init__(hexpand=True, vexpand=True, can_target=False)
        self.old = self.new = self.data = None
        self.mix = 1.0
        self.fade = Adw.TimedAnimation.new(self, 0, 1, 900, Adw.CallbackAnimationTarget.new(self._step))

    def set_art(self, data, is_icon=False):
        if data == self.data:
            return
        self.data = data
        self.old, self.new, self.mix = self.new, self._soften(data, is_icon) if data else None, 0.0
        self.fade.reset()
        self.fade.play()

    def _step(self, value):
        self.mix = value
        self.queue_draw()

    @staticmethod
    def _soften(data, is_icon):
        try:
            loader = GdkPixbuf.PixbufLoader()
            loader.write(data)
            loader.close()
            image = loader.get_pixbuf()
        except GLib.Error:
            return None
        if is_icon:
            return main_color(image)
        for size in (64, 16, 5, 12, 48, 192):  # down to a few colors, then smoothly back up
            image = image.scale_simple(size, size, GdkPixbuf.InterpType.BILINEAR)
        kind = Gdk.MemoryFormat.R8G8B8A8 if image.get_has_alpha() else Gdk.MemoryFormat.R8G8B8
        return Gdk.MemoryTexture.new(image.get_width(), image.get_height(), kind,
                                     image.read_pixel_bytes(), image.get_rowstride())

    def do_snapshot(self, snapshot):
        area = Graphene.Rect().init(0, 0, self.get_width(), self.get_height())
        for texture, strength in ((self.old, 1 - self.mix), (self.new, self.mix)):
            if texture and strength > 0:
                snapshot.push_opacity(0.42 * strength)
                snapshot.append_scaled_texture(texture, Gsk.ScalingFilter.LINEAR, area)
                snapshot.pop()


class NowPlaying(Gtk.Box):
    def __init__(self, on_seek):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=7, margin_bottom=14)
        self.info, self.on_seek = None, on_seek
        self._moving = False
        self.art = Picture(50, 50, "art", shaped=True)
        self.title = Gtk.Label(css_classes=["np-title"], xalign=0, ellipsize=3)
        self.detail = Gtk.Label(css_classes=["np-detail"], xalign=0, ellipsize=3)
        words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER, spacing=1, hexpand=True)
        words.append(self.title)
        words.append(self.detail)
        top = Gtk.Box(spacing=12)
        top.append(self.art)
        top.append(words)
        self.append(top)
        self.line = Gtk.Box(spacing=9)
        self.gone = Gtk.Label(css_classes=["np-time"], width_chars=5, xalign=0)
        self.left = Gtk.Label(css_classes=["np-time"], width_chars=5, xalign=1)
        self.scrub = Gtk.Scale(hexpand=True, draw_value=False, css_classes=["scrub"], focusable=False,
                               valign=Gtk.Align.CENTER)
        self.scrub.update_property([Gtk.AccessibleProperty.LABEL], ["Position"])
        self.scrub.set_range(0, 1)
        self.scrub.connect("change-value", self._dragged)
        for part in (self.gone, self.scrub, self.left):
            self.line.append(part)
        self.append(self.line)
        self._send = 0
        GLib.timeout_add(500, self._tick)

    def show_info(self, info):
        self.info = info
        self.title.set_label(info["title"])
        self.detail.set_label(info["detail"])
        self.detail.set_visible(bool(info["detail"]))
        length = info["length"] or 0
        self.line.set_visible(length > 0 and info["position"] is not None)
        if length > 0:
            self.scrub.set_range(0, length)
        self._tick()

    def _tick(self):
        info = self.info
        if info and self.line.get_visible() and not self._send:
            now = info["position"] + (time.monotonic() - info["at"] if info["running"] else 0)
            self._show_time(min(now, info["length"]))
        return GLib.SOURCE_CONTINUE

    def _show_time(self, now):
        self.scrub.set_value(now)
        self.gone.set_label(clock(now))
        self.left.set_label("−" + clock(self.info["length"] - now))

    def _dragged(self, _scale, _kind, value):
        value = min(max(value, 0), self.info["length"])
        self._show_time(value)
        if self._send:
            GLib.source_remove(self._send)
        self._send = GLib.timeout_add(250, self._seek, value)
        return True

    def _seek(self, value):
        self._send = 0
        self.info["position"], self.info["at"] = value, time.monotonic()
        self.on_seek(value)
        return GLib.SOURCE_REMOVE


class RemoteWindow(Adw.ApplicationWindow):
    def __init__(self, app, make_remote):
        super().__init__(application=app, title="Remote", default_width=344, default_height=724,
                         width_request=300, height_request=560,
                         overflow=Gtk.Overflow.HIDDEN)
        self.add_css_class("remote")  # added, not set: GTK's own classes round the corners
        self.tvs, self.tv, self.apps = [], None, []
        self.art = self.app_id = None
        self.icons, self.held = {}, {}
        self.awake, self.state = None, "connecting"
        self.pairing = None        # (TV, "remote" or "playing") while the code page is up
        self._note_timer = 0
        self._checked = time.monotonic()

        self.clicks = Clicks()
        pointer = Gtk.EventControllerMotion()
        pointer.connect("enter", lambda *_: self.clicks.wake())
        pointer.connect("motion", lambda *_: self.clicks.wake())
        self.add_controller(pointer)

        self.backdrop = Backdrop()
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, transition_duration=260)
        self.stack.add_named(self._find_page(), "find")
        self.stack.add_named(self._pair_page(), "pair")
        self.stack.add_named(self._remote_page(), "remote")
        bars = Adw.ToolbarView(content=self.stack)
        bars.add_top_bar(self._header())
        layers = Gtk.Overlay(child=self.backdrop)
        layers.add_overlay(bars)
        self.sheet = Adw.BottomSheet(content=layers, sheet=self._apps_sheet(), css_classes=["apps"])
        self.set_content(self.sheet)

        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self._key_down)
        keys.connect("key-released", self._key_up)
        self.add_controller(keys)
        self.connect("notify::is-active", self._focus_changed)
        self.connect("close-request", self._closing)

        self.remote = make_remote(self._event, GLib.idle_add)
        saved = self.remote.settings.get("tv")
        if saved:
            name = self.remote.settings.get("names", {}).get(saved, "Apple TV")
            self._open_tv({"id": saved, "name": name, "paired": True, "playing": None, "model": ""})
            GLib.timeout_add_seconds(6, lambda: self.remote.scan())
        else:
            self._show_find()
        self._watch_sleep()

    # ---- building ------------------------------------------------------------------

    def _header(self):
        self.power_key = RoundButton("power", "Power", None, 34, 18, "small-key")
        self.power_key.set_margin_start(5)
        self.power_key.connect("up", lambda *_: self._toggle_power())
        self.power_key.connect("click", lambda _b, down: self.clicks.play("button", down))
        self.name = Gtk.Label(ellipsize=3, max_width_chars=17)
        self.spinner = Adw.Spinner(visible=False)
        self.spinner.set_size_request(13, 13)
        self.arrow = Glyph("down", 12, css_classes=["dim"])
        face = Gtk.Box(spacing=7)
        for part in (self.name, self.spinner, self.arrow):
            face.append(part)
        self.menu = Gtk.Popover(css_classes=["tvs"], has_arrow=False)
        self.menu.connect("show", lambda *_: (self._fill_menu(), self.remote.scan()))
        self.picker = Gtk.MenuButton(child=face, popover=self.menu, css_classes=["tv-name"], focusable=False)
        self.bar = Adw.HeaderBar(title_widget=self.picker, decoration_layout=":close")
        self.bar.pack_start(self.power_key)
        return self.bar

    def _find_page(self):
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_start=20, margin_end=20,
                       margin_top=16, margin_bottom=20)
        page.append(Gtk.Label(label="Choose an Apple TV", css_classes=["big-title"], xalign=0, wrap=True))
        self.find_note = Gtk.Label(css_classes=["body"], xalign=0, wrap=True, margin_bottom=12)
        page.append(self.find_note)
        self.rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        page.append(self.rows)
        self.searching = Adw.Spinner(margin_top=18, halign=Gtk.Align.CENTER)
        self.searching.set_size_request(26, 26)
        page.append(self.searching)
        self.again = link("Look again", lambda: self.remote.scan())
        self.again.set_margin_top(10)
        page.append(self.again)
        return Gtk.ScrolledWindow(child=page, hscrollbar_policy=Gtk.PolicyType.NEVER)

    def _pair_page(self):
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin_start=22, margin_end=22,
                       valign=Gtk.Align.CENTER, margin_bottom=60)
        self.pair_title = Gtk.Label(css_classes=["big-title"], wrap=True, justify=Gtk.Justification.CENTER)
        self.pair_text = Gtk.Label(css_classes=["body"], wrap=True, justify=Gtk.Justification.CENTER)
        self.code = CodeField()
        self.code.set_margin_top(20)
        self.code.connect("complete", self._code_entered)
        self.pair_wait = Adw.Spinner(margin_top=12, halign=Gtk.Align.CENTER)
        self.pair_wait.set_size_request(24, 24)
        self.pair_skip = link("Cancel", self._leave_pairing)
        self.pair_skip.set_margin_top(10)
        for part in (self.pair_title, self.pair_text, self.code, self.pair_wait, self.pair_skip):
            page.append(part)
        return page

    def _remote_page(self):
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin_start=20, margin_end=20, margin_top=4,
                       margin_bottom=24)
        self.now = NowPlaying(lambda seconds: self.remote.seek(seconds))
        self.now_slot = Gtk.Revealer(child=self.now, transition_duration=320)
        page.append(self.now_slot)

        self.entry = Gtk.Entry(css_classes=["type-field"], margin_bottom=14)
        self._entry_quiet = False
        self.entry.connect("changed", self._typed)
        self.entry.connect("activate", lambda *_: self.pad.grab_focus())
        self.entry_slot = Gtk.Revealer(child=self.entry, transition_duration=260)
        page.append(self.entry_slot)

        self.pad = Pad()
        self.pad.set_focusable(True)
        self.pad.connect("down", lambda _p, button: self._down(button))
        self.pad.connect("up", lambda _p, button: self._up(button))
        self.pad.connect("touch", lambda _p, phase, x, y: self._touched(phase, x, y))
        page.append(self.pad)

        keys = Gtk.Grid(column_spacing=52, row_spacing=14, halign=Gtk.Align.CENTER, margin_top=22)
        self.keys = {
            "back": RoundButton("back", "Back", "Esc"),
            "home": RoundButton("tv", "Home", "H; hold for Control Center"),
            "playpause": RoundButton("playpause", "Play or pause", "Space"),
        }
        for name, button in self.keys.items():
            button.connect("down", lambda _b, n=name: self._down(n))
            button.connect("up", lambda _b, n=name: self._up(n))
        apps = RoundButton("apps", "Apps", "A")
        apps.connect("up", lambda *_: self._open_apps())
        self.rocker = Rocker()
        self.rocker.connect("step", lambda _r, step: self._tap("volup" if step > 0 else "voldown"))
        self.rocker.connect("mute", lambda *_: self.remote.mute())
        keys.attach(self.keys["back"], 0, 0, 1, 1)
        keys.attach(self.keys["home"], 1, 0, 1, 1)
        keys.attach(self.keys["playpause"], 0, 1, 1, 1)
        keys.attach(apps, 0, 2, 1, 1)
        keys.attach(self.rocker, 1, 1, 1, 2)
        page.append(keys)
        for button in (*self.keys.values(), apps, self.rocker):
            button.connect("click", lambda _b, down: self.clicks.play("button", down))
        self.pad.connect("click", lambda _p, down: self.clicks.play("pad", down))
        return Adw.Clamp(child=page, maximum_size=420, tightening_threshold=380)

    def _apps_sheet(self):
        self.grid = Gtk.FlowBox(max_children_per_line=3, min_children_per_line=3, homogeneous=True,
                                selection_mode=Gtk.SelectionMode.NONE, row_spacing=6, column_spacing=2,
                                valign=Gtk.Align.START)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_start=14, margin_end=14,
                      margin_top=28, margin_bottom=16)
        box.append(Gtk.Label(label="Apps", css_classes=["sheet-title"], xalign=0, margin_start=8))
        self.no_apps = Gtk.Label(label="Apps appear once the TV is connected.", css_classes=["body"],
                                 xalign=0, margin_start=8, wrap=True)
        box.append(self.no_apps)
        box.append(self.grid)
        scroller = Gtk.ScrolledWindow(child=box, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                      propagate_natural_height=True, max_content_height=520)
        return scroller

    # ---- pages ------------------------------------------------------------------------

    def _show_find(self, note=None):
        self.pairing, self.tv = None, None
        self.find_note.set_label(note or "It needs to be on the same network as this computer.")
        self.power_key.set_visible(False)
        self.bar.set_show_title(False)
        self.sheet.set_open(False)
        self.backdrop.set_art(None)
        self.stack.set_visible_child_name("find")
        self._fill_rows()
        self.remote.scan()

    def _fill_rows(self):
        while child := self.rows.get_first_child():
            self.rows.remove(child)
        for tv in self.tvs:
            words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            words.append(Gtk.Label(label=tv["name"], css_classes=["name"], xalign=0, ellipsize=3))
            words.append(Gtk.Label(label=tv["model"], css_classes=["np-detail"], xalign=0, ellipsize=3))
            face = Gtk.Box(spacing=15)
            face.append(Glyph("tv", 27))
            face.append(words)
            row = Gtk.Button(child=face, css_classes=["tv-row"])
            row.connect("clicked", lambda _b, t=tv: self._pick(t))
            self.rows.append(row)

    def _pick(self, tv):
        self.menu.popdown()
        if not tv["paired"]:
            self._start_pairing(tv, "remote")
        elif not self.tv or self.tv["id"] != tv["id"] or self.pairing:
            self._open_tv(tv)

    def _open_tv(self, tv):
        self._release_all()
        self.pairing, self.tv, self.awake = None, tv, None
        self.apps, self.icons, self.app_id = [], {}, None
        self._fill_apps()
        self.remote.settings.setdefault("names", {})[tv["id"]] = tv["name"]
        self.name.set_label(tv["name"])
        self.set_title(tv["name"])
        self.power_key.set_visible(True)
        self.bar.set_show_title(True)
        self.stack.set_visible_child_name("remote")
        self.pad.grab_focus()
        self._show_playing(None)
        self._show_typing(None)
        self.rocker.set_level(None)
        self._show_state("connecting")
        self.remote.connect(tv["id"])

    def _start_pairing(self, tv, what):
        self.pairing = (tv, what)
        self.power_key.set_visible(False)
        self.bar.set_show_title(False)
        self.pair_title.set_label("Enter the code" if what == "remote" else "See what’s playing")
        self.pair_text.set_label(f"Asking {tv['name']} for a code…")
        self.pair_skip.set_label("Cancel" if what == "remote" else "Not now")
        self.code.set_visible(False)
        self.pair_wait.set_visible(True)
        self.stack.set_visible_child_name("pair")
        self.remote.pair(tv["id"], what)

    def _code_entered(self, _field, code):
        self.pair_wait.set_visible(True)
        self.remote.pair_code(code)

    def _leave_pairing(self):
        tv, what = self.pairing
        self.remote.pair_cancel()
        if what == "playing":
            self._open_tv(tv)
        else:
            self._show_find()

    def _pairing_event(self, news):
        if not self.pairing:
            return
        tv, what = self.pairing
        stage = news["stage"]
        if news["what"] != what:
            return
        if stage == "code":
            self.pair_text.set_label(f"Type the four digits on {tv['name']}." if what == "remote" else
                                     f"{tv['name']} is showing one more code. It lets the remote show "
                                     "the title, artwork and time.")
            self.pair_wait.set_visible(False)
            was_hidden = not self.code.get_visible()
            self.code.set_visible(True)
            if was_hidden or self.code.locked:
                self.code.reset()
        elif stage == "wrong":
            self.code.reset(wrong=True)
            self.code.locked = True  # until the TV shows a new code
            self.pair_text.set_label("That code didn’t match. Asking for a new one…")
            self.pair_wait.set_visible(True)
            self.remote.pair(tv["id"], what)
        elif stage == "failed":
            if what == "playing":
                self._open_tv(tv)
            else:
                self._show_find(f"Couldn’t pair with {tv['name']}. Check that it’s on, then try again.")
        elif stage == "done":
            fresh = news["tv"]
            if what == "remote" and fresh["playing"]:
                self._start_pairing(fresh, "playing")
            else:
                self._open_tv(fresh)

    def _fill_menu(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)

        def item(label, action, checked=False):
            face = Gtk.Box(spacing=9)
            face.append(Glyph("check", 15, css_classes=[] if checked else ["dim"], opacity=1 if checked else 0))
            face.append(Gtk.Label(label=label, xalign=0, hexpand=True, ellipsize=3, max_width_chars=26))
            button = Gtk.Button(child=face)
            button.connect("clicked", lambda *_: (self.menu.popdown(), action()))
            box.append(button)

        tvs = self.tvs if any(self.tv and t["id"] == self.tv["id"] for t in self.tvs) else [self.tv, *self.tvs]
        for tv in filter(None, tvs):
            item(tv["name"], lambda t=tv: self._pick(t), bool(self.tv) and tv["id"] == self.tv["id"])
        if self.tv:
            box.append(Gtk.Separator())
            current = next((t for t in self.tvs if t["id"] == self.tv["id"]), self.tv)
            if current["playing"]:
                item("Show what’s playing…", lambda: self._start_pairing(current, "playing"))
            item("Forget this TV", self._forget)
        self.menu.set_child(box)

    def _forget(self):
        gone = self.tv["id"]
        self.remote.settings.get("names", {}).pop(gone, None)
        self.remote.forget(gone)
        self.tvs = [t for t in self.tvs if t["id"] != gone]
        self._show_find()

    # ---- buttons, keys and touch ------------------------------------------------------------

    def _wake(self):
        """If the TV is asleep, any button only wakes it."""
        if self.awake is not False:
            return False
        self.remote.power(True)
        self._show_power(None)
        return True

    def _down(self, button):
        if not self._wake():
            self.remote.press(button)

    def _up(self, button):
        self.remote.release(button)  # ignored if its press was used for waking

    def _tap(self, button):
        self._down(button)
        self._up(button)

    def _touched(self, phase, x, y):
        if self.awake is not False:
            self.remote.touch(phase, x, y)

    def _toggle_power(self):
        on = self.awake is False
        self.remote.power(on)
        self._show_power(None if on else False)

    def _key_down(self, controller, keyval, keycode, state):
        if state & Gdk.ModifierType.CONTROL_MASK:
            if keyval in (Gdk.KEY_q, Gdk.KEY_w):
                self.close()
                return True
            return False
        if self.stack.get_visible_child_name() != "remote" or self.sheet.get_open() or self.menu.get_visible() \
                or state & Gdk.ModifierType.ALT_MASK:
            return False
        if self.entry.has_focus() or self.get_focus() and self.get_focus().is_ancestor(self.entry):
            if keyval == Gdk.KEY_Escape:
                self.pad.grab_focus()
                return True
            if keyval not in (Gdk.KEY_Up, Gdk.KEY_Down):
                return False
        if keycode in self.held:
            return True  # the keyboard repeating
        keyval = Gdk.keyval_to_lower(keyval)
        if keyval in KEYS:
            button = KEYS[keyval]
            self.held[keycode] = button
            self._press_look(button, True)
            self._down(button)
        elif keyval in VOLUME_KEYS:
            self.held[keycode] = "volume"
            self.rocker.start(VOLUME_KEYS[keyval])
        elif keyval == Gdk.KEY_m:
            self.remote.mute()
        elif keyval == Gdk.KEY_a:
            self._open_apps()
        else:
            return False
        return True

    def _key_up(self, _controller, _keyval, keycode, _state):
        self._let_go(self.held.pop(keycode, None))

    def _let_go(self, button):
        if button == "volume":
            self.rocker.stop()
        elif button:
            self._press_look(button, False)
            self._up(button)

    def _release_all(self):
        while self.held:
            self._let_go(self.held.popitem()[1])

    def _press_look(self, button, pressed):
        if button in self.keys:
            self.keys[button].show_pressed(pressed)
        else:
            self.pad.lean(button if pressed else None)

    def _focus_changed(self, *_):
        if not self.is_active():
            self._release_all()
        elif self.tv and time.monotonic() - self._checked > 30:
            self._checked = time.monotonic()
            self.remote.check()

    def _watch_sleep(self):
        def slept(_bus, _sender, _path, _iface, _signal, values):
            if not values.unpack()[0] and self.tv:
                self.remote.check()
        try:
            self._bus = Gio.bus_get_sync(Gio.BusType.SYSTEM)
        except GLib.Error:
            return
        self._bus.signal_subscribe("org.freedesktop.login1", "org.freedesktop.login1.Manager", "PrepareForSleep",
                                   "/org/freedesktop/login1", None, Gio.DBusSignalFlags.NONE, slept)

    # ---- typing ---------------------------------------------------------------------------

    def _show_typing(self, text):
        self.entry_slot.set_reveal_child(text is not None)
        if text is None:
            if self.stack.get_visible_child_name() == "remote":
                self.pad.grab_focus()
            return
        self._entry_quiet = True
        self.entry.set_text(text)
        self._entry_quiet = False
        self.entry.set_placeholder_text(f"Type on {self.tv['name']}")
        self.sheet.set_open(False)
        self.entry.grab_focus()
        self.entry.set_position(-1)

    def _typed(self, entry):
        if not self._entry_quiet:
            self.remote.type_text(entry.get_text())

    # ---- apps ------------------------------------------------------------------------------

    def _open_apps(self):
        self._release_all()
        self._fill_apps()
        self.sheet.set_open(True)

    def _fill_apps(self):
        used = self.remote.settings.get("used", {})
        self.no_apps.set_visible(not self.apps)
        self.grid.remove_all()
        for app in sorted(self.apps, key=lambda a: (-used.get(a["id"], 0), a["name"].lower())):
            tile = Picture(85, 51, "tile")
            path = self.icons.get(app["id"])
            if path:
                try:
                    tile.set_texture(Gdk.Texture.new_from_filename(path))
                except GLib.Error:
                    path = None
            stack = Gtk.Overlay(child=tile, halign=Gtk.Align.CENTER)
            if not path:
                stack.add_overlay(Gtk.Label(label=app["name"][:1].upper(), css_classes=["initial"]))
            face = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            face.append(stack)
            face.append(Gtk.Label(label=app["name"], css_classes=["name"], ellipsize=3, max_width_chars=10))
            button = Gtk.Button(child=face, css_classes=["app"])
            button.connect("clicked", lambda _b, a=app: self._launch(a))
            self.grid.append(button)

    def _launch(self, app):
        self.sheet.set_open(False)
        self.pad.grab_focus()
        self.remote.settings.setdefault("used", {})[app["id"]] = int(time.time())
        self.remote.save_settings()
        self.remote.launch(app["id"])

    # ---- news from the TV ---------------------------------------------------------------------

    def _event(self, event, value):
        if event == "tvs":
            self.tvs = value
            for tv in value:
                self.remote.settings.setdefault("names", {})[tv["id"]] = tv["name"]
            if self.tv:
                self.name.set_label(self.remote.settings["names"].get(self.tv["id"], self.tv["name"]))
            if self.stack.get_visible_child_name() == "find":
                self._fill_rows()
            if self.menu.get_visible():
                self._fill_menu()
        elif event == "scanning":
            self.searching.set_visible(value)
            self.again.set_visible(not value)
            if not value and not self.tvs and self.stack.get_visible_child_name() == "find":
                self.find_note.set_label("None found. Check that the TV is on the same network as this computer.")
        elif event == "pairing":
            self._pairing_event(value)
        elif not self.tv or self.pairing:
            pass  # late news from a TV that was just left
        elif event == "state":
            if value == "unpaired":
                self._show_find(f"{self.tv['name']} needs to be paired again.")
            else:
                self._show_state(value)
        elif event == "power":
            self._show_power(value)
        elif event == "volume":
            self.rocker.set_level(value)
        elif event == "playing":
            self._show_playing(value)
        elif event == "artwork":
            self.art = value
            self._show_art()
        elif event == "app":
            self.app_id = value
            self._show_art()
        elif event == "typing":
            self._show_typing(value)
        elif event == "apps":
            self.apps = value
            if self.sheet.get_open():
                self._fill_apps()
        elif event == "icons":
            self.icons = value
            self._show_art()
            if self.sheet.get_open():
                self._fill_apps()
        return GLib.SOURCE_REMOVE

    def _show_state(self, state):
        self.state = state
        self.spinner.set_visible(state != "connected")
        self.arrow.set_visible(state == "connected")
        if self._note_timer:
            GLib.source_remove(self._note_timer)
            self._note_timer = 0
        if state == "connecting" and not self.pad.surface.note.get_visible():
            self._note_timer = GLib.timeout_add(1500, self._late_note)  # quick connections say nothing
        else:
            self._show_note()

    def _late_note(self):
        self._note_timer = 0
        self._show_note()
        return GLib.SOURCE_REMOVE

    def _show_note(self):
        if self.state != "connected":
            note = f"Can’t reach {self.tv['name']}.\nTrying again…" if self.state == "offline" else "Connecting…"
        else:
            note = "Asleep\nClick to wake" if self.awake is False else None
        self.pad.set_note(note)

    def _show_power(self, awake):
        self.awake = awake
        for widget in (self.pad.surface, self.power_key.face):
            (widget.add_css_class if awake is False else widget.remove_css_class)("asleep")
        self._show_art()
        if self.state == "connected":
            self._show_note()

    def _show_playing(self, info):
        if info:
            self.now.show_info(info)
        else:
            self.now.info = self.art = None
            self._show_art()
        self.now_slot.set_reveal_child(bool(info))

    def _show_art(self):
        """The picture of what is playing or, without one, the app's own icon and color."""
        icon = None
        if not self.art and self.icons.get(self.app_id):
            try:
                with open(self.icons[self.app_id], "rb") as fh:
                    icon = fh.read()
            except OSError:
                pass
        self.now.art.set_texture(load_texture(self.art or icon))
        self.backdrop.set_art(None if self.awake is False else self.art or icon, is_icon=not self.art)

    def _closing(self, *_):
        self._release_all()
        self.set_visible(False)
        self.clicks.close()
        self.remote.save_settings()
        self.remote.close()
        return False


class RemoteApp(Adw.Application):
    def __init__(self, make_remote, app_id=APP_ID):
        super().__init__(application_id=app_id)
        self.make_remote = make_remote

    def do_startup(self):
        Adw.Application.do_startup(self)
        self.get_style_manager().set_color_scheme(Adw.ColorScheme.FORCE_DARK)
        css = Gtk.CssProvider()
        css.load_from_path(os.path.join(os.path.dirname(__file__), "style.css"))
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), css,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        Gtk.Window.set_default_icon_name(APP_ID)

    def do_activate(self):
        window = self.get_active_window() or RemoteWindow(self, self.make_remote)
        window.present()
