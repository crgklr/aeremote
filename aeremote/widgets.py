"""Small drawn pieces: glyphs, buttons that spring, the volume rocker, code boxes."""
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GLib, GObject, Graphene, Gsk, Gtk  # noqa: E402

# Drawn on a 24-unit grid: (path, stroke width), or width 0 for a filled shape.
GLYPHS = {
    "back": [("M14.6 5.2 L7.8 12 L14.6 18.8", 2.3)],
    "tv": [("M5.6 4.8 H18.4 A2.6 2.6 0 0 1 21 7.4 V14.2 A2.6 2.6 0 0 1 18.4 16.8 H5.6 A2.6 2.6 0 0 1 3 14.2 "
            "V7.4 A2.6 2.6 0 0 1 5.6 4.8 Z", 1.9), ("M8.6 20 H15.4", 1.9)],
    "playpause": [("M3.6 7.2 L11 12 L3.6 16.8 Z", 0), ("M3.6 7.2 L11 12 L3.6 16.8 Z", 1.6),
                  ("M15.6 7.2 V16.8 M20.4 7.2 V16.8", 2.5)],
    "apps": [("M4.2 6 A1.8 1.8 0 0 1 6 4.2 H8.6 A1.8 1.8 0 0 1 10.4 6 V8.6 A1.8 1.8 0 0 1 8.6 10.4 H6 A1.8 1.8 0 0 1 4.2 8.6 Z "
              "M13.6 6 A1.8 1.8 0 0 1 15.4 4.2 H18 A1.8 1.8 0 0 1 19.8 6 V8.6 A1.8 1.8 0 0 1 18 10.4 H15.4 A1.8 1.8 0 0 1 13.6 8.6 Z "
              "M4.2 15.4 A1.8 1.8 0 0 1 6 13.6 H8.6 A1.8 1.8 0 0 1 10.4 15.4 V18 A1.8 1.8 0 0 1 8.6 19.8 H6 A1.8 1.8 0 0 1 4.2 18 Z "
              "M13.6 15.4 A1.8 1.8 0 0 1 15.4 13.6 H18 A1.8 1.8 0 0 1 19.8 15.4 V18 A1.8 1.8 0 0 1 18 19.8 H15.4 A1.8 1.8 0 0 1 13.6 18 Z", 0)],
    "plus": [("M12 5.4 V18.6 M5.4 12 H18.6", 2.3)],
    "minus": [("M5.4 12 H18.6", 2.3)],
    "power": [("M12 3.4 V11.4", 2.1), ("M7.3 6.3 A7.9 7.9 0 1 0 16.7 6.3", 2.1)],
    "mute": [("M4 9.6 H7 L11.4 5.8 V18.2 L7 14.4 H4 Z", 0), ("M4 9.6 H7 L11.4 5.8 V18.2 L7 14.4 H4 Z", 1.5),
             ("M15.4 9.6 L20.2 14.4 M20.2 9.6 L15.4 14.4", 1.9)],
    "down": [("M6 9.4 L12 15.2 L18 9.4", 2.6)],
    "check": [("M5 12.6 L10 17.4 L19 7", 2.4)],
    "keyboard": [("M5 6 H19 A2.4 2.4 0 0 1 21.4 8.4 V15.6 A2.4 2.4 0 0 1 19 18 H5 A2.4 2.4 0 0 1 2.6 15.6 V8.4 A2.4 2.4 0 0 1 5 6 Z", 1.8),
                 ("M6.6 10 H6.7 M10.2 10 H10.3 M13.8 10 H13.9 M17.4 10 H17.5 M8.4 14.2 H15.6", 1.9)],
}


def rgba(text):
    color = Gdk.RGBA()
    color.parse(text)
    return color


class Glyph(Gtk.Widget):
    """A line icon in the current text color, sharp at any scale."""
    __gtype_name__ = "AerGlyph"

    def __init__(self, name, size=24, **kwargs):
        super().__init__(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER, can_target=False, **kwargs)
        self.size = size
        self.parts = []
        for path, width in GLYPHS[name]:
            stroke = Gsk.Stroke.new(width or 1)
            stroke.set_line_cap(Gsk.LineCap.ROUND)
            stroke.set_line_join(Gsk.LineJoin.ROUND)
            self.parts.append((Gsk.Path.parse(path), stroke if width else None))

    def do_measure(self, _orientation, _for_size):
        return self.size, self.size, -1, -1

    def do_snapshot(self, snapshot):
        color = self.get_color()
        snapshot.scale(self.size / 24, self.size / 24)
        for path, stroke in self.parts:
            if stroke:
                snapshot.append_stroke(path, stroke, color)
            else:
                snapshot.append_fill(path, Gsk.FillRule.WINDING, color)


class Springy(Gtk.Widget):
    """Holds one child that can shrink and tilt, and springs back."""
    __gtype_name__ = "AerSpringy"

    def __init__(self, child, **kwargs):
        super().__init__(**kwargs)
        self.child = child
        child.set_parent(self)
        self.scale, self.tilt = 1.0, (0.0, 0.0)
        self._from = self._to = (1.0, 0.0, 0.0)
        self._spring = Adw.SpringAnimation.new(
            self, 0, 1, Adw.SpringParams.new(0.62, 1.0, 420), Adw.CallbackAnimationTarget.new(self._step))
        self.connect("destroy", lambda *_: child.unparent())

    def spring_to(self, scale=1.0, tilt=(0.0, 0.0)):
        self._from = (self.scale, *self.tilt)
        self._to = (scale, *tilt)
        self._spring.reset()
        self._spring.play()

    def _step(self, t):
        now = [a + (b - a) * t for a, b in zip(self._from, self._to)]
        self.scale, self.tilt = now[0], (now[1], now[2])
        self.queue_allocate()

    def do_get_request_mode(self):
        return Gtk.SizeRequestMode.CONSTANT_SIZE

    def do_measure(self, orientation, for_size):
        low, natural, _, _ = self.child.measure(orientation, for_size)
        return low, natural, -1, -1

    def do_size_allocate(self, width, height, _baseline):
        transform = None
        if abs(self.scale - 1) > 0.0005 or any(abs(t) > 0.02 for t in self.tilt):
            middle = Graphene.Point().init(width / 2, height / 2)
            back = Graphene.Point().init(-width / 2, -height / 2)
            transform = Gsk.Transform.new().translate(middle).perspective(900)
            transform = transform.rotate_3d(self.tilt[0], Graphene.Vec3().init(1, 0, 0))
            transform = transform.rotate_3d(self.tilt[1], Graphene.Vec3().init(0, 1, 0))
            transform = transform.scale(self.scale, self.scale).translate(back)
        self.child.allocate(width, height, -1, transform)


class RoundButton(Springy):
    """A round remote button. Reports real press and release, so holding works."""
    __gtype_name__ = "AerRoundButton"
    __gsignals__ = {"click": (GObject.SignalFlags.RUN_FIRST, None, (bool,)),  # by mouse only: True going down, False coming up
                    "down": (GObject.SignalFlags.RUN_FIRST, None, ()),
                    "up": (GObject.SignalFlags.RUN_FIRST, None, ())}

    def __init__(self, glyph, label, hint, size=70, glyph_size=27, css="key"):
        self.face = Gtk.CenterBox(css_classes=[css])
        self.face.set_size_request(size, size)
        self.face.set_center_widget(Glyph(glyph, glyph_size))
        super().__init__(self.face, tooltip_text=f"{label}  ({hint})" if hint else label,
                         accessible_role=Gtk.AccessibleRole.BUTTON,
                         halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        self.update_property([Gtk.AccessibleProperty.LABEL], [label])
        self.pressed = False
        click = Gtk.GestureClick(button=1)
        click.connect("pressed", lambda *_: self._set(True))
        click.connect("released", lambda *_: self._set(False))
        click.connect("cancel", lambda *_: self._set(False))
        click.connect("unpaired-release", lambda *_: self._set(False))
        self.add_controller(click)

    def _set(self, pressed):
        if pressed == self.pressed:
            return
        self.pressed = pressed
        self.show_pressed(pressed)
        self.emit("click", pressed)
        self.emit("down" if pressed else "up")

    def show_pressed(self, pressed):
        (self.face.add_css_class if pressed else self.face.remove_css_class)("pressed")
        self.spring_to(0.92 if pressed else 1.0)


class Rocker(Springy):
    """Volume: one tall pill. Upper half up, lower half down, repeats while held."""
    __gtype_name__ = "AerRocker"
    __gsignals__ = {"click": (GObject.SignalFlags.RUN_FIRST, None, (bool,)),  # by mouse only: True going down, False coming up
                    "step": (GObject.SignalFlags.RUN_FIRST, None, (int,)),
                    "mute": (GObject.SignalFlags.RUN_FIRST, None, ())}

    def __init__(self, width=70, height=154):
        self.level = Gtk.Box(css_classes=["level"], valign=Gtk.Align.END, can_target=False)
        glyphs = Gtk.CenterBox(orientation=Gtk.Orientation.VERTICAL, css_classes=["rocker-glyphs"], can_target=False)
        glyphs.set_start_widget(Glyph("plus", 25, margin_top=23))
        self.mute_glyph = Glyph("mute", 21, visible=False, css_classes=["dim"])
        glyphs.set_center_widget(self.mute_glyph)
        glyphs.set_end_widget(Glyph("minus", 25, margin_bottom=23))
        face = Gtk.Overlay(css_classes=["key", "rocker"], overflow=Gtk.Overflow.HIDDEN)
        face.set_size_request(width, height)
        face.set_child(self.level)
        face.add_overlay(glyphs)
        super().__init__(face, tooltip_text="Volume  (+ and −, M to mute)", halign=Gtk.Align.CENTER,
                         valign=Gtk.Align.CENTER, accessible_role=Gtk.AccessibleRole.GROUP)
        self.update_property([Gtk.AccessibleProperty.LABEL], ["Volume"])
        self.height = height
        self._timer = 0
        self._clicked = False
        click = Gtk.GestureClick(button=1)
        click.connect("pressed", self._pressed)
        for name in ("released", "cancel", "unpaired-release"):
            click.connect(name, lambda *_: self._released())
        self.add_controller(click)

    def set_level(self, level):
        """0-100, or None when only the television knows."""
        self.mute_glyph.set_visible(level is not None)
        self.level.set_size_request(-1, round(self.height * (level or 0) / 100))
        self.level.set_visible(bool(level))
        (self.mute_glyph.remove_css_class if level == 0 else self.mute_glyph.add_css_class)("dim")

    def _released(self):
        self.stop()
        if self._clicked:
            self._clicked = False
            self.emit("click", False)

    def _pressed(self, _gesture, _count, _x, y):
        self._clicked = True
        self.emit("click", True)
        if self.mute_glyph.get_visible() and abs(y - self.height / 2) < 19:
            self.spring_to(0.95)
            self.emit("mute")
        else:
            self.start(1 if y < self.height / 2 else -1)

    def start(self, step):
        self.stop()
        self.spring_to(0.97, (7.0 * step, 0.0))
        self.emit("step", step)
        self._timer = GLib.timeout_add(380, self._repeat, step, True)

    def _repeat(self, step, first=False):
        self.emit("step", step)
        if first:
            self._timer = GLib.timeout_add(130, self._repeat, step)
            return GLib.SOURCE_REMOVE
        return GLib.SOURCE_CONTINUE

    def stop(self):
        if self._timer:
            GLib.source_remove(self._timer)
            self._timer = 0
        self.spring_to()


class CodeField(Gtk.Box):
    """Four boxes for the code on the TV; reports itself when full."""
    __gtype_name__ = "AerCodeField"
    __gsignals__ = {"complete": (GObject.SignalFlags.RUN_FIRST, None, (str,))}

    def __init__(self):
        super().__init__(spacing=12, halign=Gtk.Align.CENTER, focusable=True, css_classes=["code"],
                         accessible_role=Gtk.AccessibleRole.TEXT_BOX)
        self.update_property([Gtk.AccessibleProperty.LABEL], ["Code shown on the TV"])
        self.boxes = [Gtk.Label(css_classes=["code-digit"], width_chars=1) for _ in range(4)]
        for box in self.boxes:
            self.append(box)
        self.code, self.locked = "", False
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self._key)
        self.add_controller(keys)
        click = Gtk.GestureClick()
        click.connect("pressed", lambda *_: self.grab_focus())
        self.add_controller(click)
        self._show()

    def reset(self, wrong=False):
        self.code, self.locked = "", False
        self._show()
        if wrong:
            self.add_css_class("shake")
            GLib.timeout_add(500, lambda: self.remove_css_class("shake"))
        self.grab_focus()

    def _key(self, _controller, keyval, _code, state):
        if state & Gdk.ModifierType.CONTROL_MASK:
            if keyval in (Gdk.KEY_v, Gdk.KEY_V):
                self.get_clipboard().read_text_async(None, self._pasted)
                return True
            return False
        if keyval == Gdk.KEY_BackSpace:
            self._put(self.code[:-1])
            return True
        char = chr(Gdk.keyval_to_unicode(keyval) or 0)
        if char.isascii() and char.isdigit():
            self._put(self.code + char)
            return True
        return False

    def _pasted(self, clipboard, result):
        try:
            text = clipboard.read_text_finish(result) or ""
        except GLib.Error:
            return
        self._put("".join(c for c in text if c.isascii() and c.isdigit()))

    def _put(self, code):
        if self.locked:
            return
        self.code = code[:4]
        self._show()
        if len(self.code) == 4:
            self.locked = True
            self.emit("complete", self.code)

    def _show(self):
        for i, box in enumerate(self.boxes):
            box.set_label(self.code[i] if i < len(self.code) else "")
            (box.add_css_class if i == len(self.code) else box.remove_css_class)("next")
