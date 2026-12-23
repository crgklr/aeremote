"""The touch surface.

Click the middle to select, click near an edge to move that way, drag to swipe,
or swipe with two fingers on the laptop's touchpad. Holding a click holds the
button on the TV. A light follows the finger and the surface leans under it.
"""
import math

from gi.repository import Gdk, Gio, GLib, GObject, Graphene, Gsk, Gtk

from .widgets import Springy

HOLD_MS = 380       # a click held this long becomes a held button
SLOP = 9            # movement before a click becomes a swipe
SCROLL_GAIN = 2.6   # touchpad pixels to touch units
LIGHT = 220


class Surface(Gtk.Widget):
    """What is seen: the plate, its four dots, and the light under the finger."""
    __gtype_name__ = "AerSurface"

    def __init__(self):
        super().__init__(css_classes=["pad"], overflow=Gtk.Overflow.HIDDEN)
        self.light = Gtk.Box(css_classes=["light"], can_target=False)
        self.light.set_parent(self)
        self.dots = {}
        for side in ("up", "down", "left", "right"):
            self.dots[side] = Gtk.Box(css_classes=["dot"], can_target=False)
            self.dots[side].set_parent(self)
        self.note = Gtk.Label(css_classes=["pad-note"], can_target=False, justify=Gtk.Justification.CENTER,
                              wrap=True, visible=False)
        self.note.set_parent(self)
        self.at = (0, 0)
        self.connect("destroy", self._gone)

    def _gone(self, *_):
        for child in (self.light, self.note, *self.dots.values()):
            child.unparent()

    def do_measure(self, _orientation, _for_size):
        return 180, 300, -1, -1

    def do_size_allocate(self, width, height, _baseline):
        def place(child, x, y, w, h):
            child.measure(Gtk.Orientation.HORIZONTAL, -1)
            child.measure(Gtk.Orientation.VERTICAL, -1)
            child.allocate(w, h, -1, Gsk.Transform.new().translate(Graphene.Point().init(x, y)))

        place(self.light, self.at[0] - LIGHT / 2, self.at[1] - LIGHT / 2, LIGHT, LIGHT)
        inset, size = 21, 7
        middle_x, middle_y = (width - size) / 2, (height - size) / 2
        place(self.dots["up"], middle_x, inset, size, size)
        place(self.dots["down"], middle_x, height - inset - size, size, size)
        place(self.dots["left"], inset, middle_y, size, size)
        place(self.dots["right"], width - inset - size, middle_y, size, size)
        if self.note.get_visible():
            room = max(width - 90, 60)
            _, tall, _, _ = self.note.measure(Gtk.Orientation.VERTICAL, room)
            place(self.note, (width - room) / 2, (height - tall) / 2, room, tall)

    def shine(self, x, y):
        self.at = (x, y)
        self.light.add_css_class("on")
        self.queue_allocate()

    def fade(self):
        self.light.remove_css_class("on")


class Pad(Springy):
    __gtype_name__ = "AerPad"
    __gsignals__ = {"click": (GObject.SignalFlags.RUN_FIRST, None, (bool,)),  # True going down, False coming up
                    "down": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
                    "up": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
                    "touch": (GObject.SignalFlags.RUN_FIRST, None, (str, float, float))}

    def __init__(self):
        self.surface = Surface()
        super().__init__(self.surface, hexpand=True, vexpand=True, accessible_role=Gtk.AccessibleRole.GROUP)
        self.update_property([Gtk.AccessibleProperty.LABEL], ["Touch surface"])
        self._mode = None    # None, "press", "hold" or "swipe"
        self._button = None
        self._timer = 0
        drag = Gtk.GestureDrag(button=1)
        drag.connect("drag-begin", self._begin)
        drag.connect("drag-update", self._update)
        drag.connect("drag-end", lambda *_: self._end())
        drag.connect("cancel", lambda *_: self._end(cancelled=True))
        self.add_controller(drag)

        self._finger = None  # where the two-finger swipe has got to, in touch units
        self._wheel = [0.0, 0.0]
        self._lift = 0
        source = Gio.SettingsSchemaSource.get_default()
        name = "org.gnome.desktop.peripherals.touchpad"
        self._touchpad = Gio.Settings.new(name) if source and source.lookup(name, True) else None
        scroll = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.BOTH_AXES)
        scroll.connect("scroll", self._scroll)
        scroll.connect("scroll-end", lambda *_: self._lifted())
        self.add_controller(scroll)

    # ---- looks

    def lean(self, button):
        """Tip toward a side, or sink in the middle."""
        for side, dot in self.surface.dots.items():
            (dot.add_css_class if side == button else dot.remove_css_class)("lit")
        tilt = {"up": (5, 0), "down": (-5, 0), "left": (0, -5), "right": (0, 5)}.get(button, (0.0, 0.0))
        self.spring_to(0.975 if button else 1.0, tilt)

    def set_note(self, text):
        self.surface.note.set_label(text or "")
        self.surface.note.set_visible(bool(text))

    # ---- click, hold, drag

    def zone(self, x, y):
        across = (x / max(self.get_width(), 1) - 0.5) * 2
        along = (y / max(self.get_height(), 1) - 0.5) * 2
        if math.hypot(across, along) < 0.58:
            return "select"
        if abs(across) > abs(along):
            return "right" if across > 0 else "left"
        return "down" if along > 0 else "up"

    def _units(self, x, y):
        return (min(max(x / max(self.get_width(), 1), 0), 1) * 1000,
                min(max(y / max(self.get_height(), 1), 0), 1) * 1000)

    def _begin(self, _gesture, x, y):
        self._lifted()
        self._start = (x, y)
        self._mode, self._button = "press", self.zone(x, y)
        self.emit("click", True)
        self.surface.shine(x, y)
        self.lean(self._button)
        self._timer = GLib.timeout_add(HOLD_MS, self._held)

    def _held(self):
        self._timer = 0
        self._mode = "hold"
        self.emit("down", self._button)
        return GLib.SOURCE_REMOVE

    def _update(self, _gesture, dx, dy):
        if self._mode not in ("press", "swipe"):
            return
        x, y = self._start[0] + dx, self._start[1] + dy
        if self._mode == "press":
            if math.hypot(dx, dy) < SLOP:
                return
            self._stop_timer()
            self._mode = "swipe"
            self.lean(None)
            self.emit("touch", "begin", *self._units(*self._start))
        self._last = self._units(x, y)
        self.surface.shine(x, y)
        self.emit("touch", "move", *self._last)

    def _end(self, cancelled=False):
        mode, self._mode = self._mode, None
        self._stop_timer()
        if mode is None:
            return
        self.surface.fade()
        self.lean(None)
        if mode != "swipe":
            self.emit("click", False)
        if mode == "swipe":
            self.emit("touch", "end", *self._last)
        elif mode == "hold":
            self.emit("up", self._button)
        elif not cancelled:
            self.emit("down", self._button)
            self.emit("up", self._button)

    def _stop_timer(self):
        if self._timer:
            GLib.source_remove(self._timer)
            self._timer = 0

    # ---- two fingers on the touchpad, or a mouse wheel

    def _scroll(self, controller, dx, dy):
        if self._mode:
            return True
        if controller.get_unit() == Gdk.ScrollUnit.WHEEL:
            self._wheel_turned(dx, dy)
            return True
        # Follow the fingers themselves, whichever way scrolling is set.
        way = -1 if self._touchpad and self._touchpad.get_boolean("natural-scroll") else 1
        if dx == 0 and dy == 0:
            return True
        if self._finger is None:
            self._finger = [500.0, 500.0]
            self.emit("touch", "begin", *self._finger)
        x, y = self._finger[0] + dx * way * SCROLL_GAIN, self._finger[1] + dy * way * SCROLL_GAIN
        if not (20 <= x <= 980 and 20 <= y <= 980):
            # Off the edge: lift and set down again on the far side, as a thumb does.
            self.emit("touch", "end", *self._finger)
            x, y = 500.0, 500.0
            self.emit("touch", "begin", x, y)
        self._finger = [x, y]
        self.emit("touch", "move", x, y)
        self.surface.shine(x / 1000 * self.get_width(), y / 1000 * self.get_height())
        if self._lift:
            GLib.source_remove(self._lift)
        self._lift = GLib.timeout_add(160, self._lift_timeout)  # if no scroll-end comes
        return True

    def _lift_timeout(self):
        self._lift = 0
        self._lifted()
        return GLib.SOURCE_REMOVE

    def _lifted(self):
        if self._lift:
            GLib.source_remove(self._lift)
            self._lift = 0
        if self._finger:
            self.emit("touch", "end", *self._finger)
            self._finger = None
            self.surface.fade()

    def _wheel_turned(self, dx, dy):
        for axis, (delta, less, more) in enumerate(((dx, "left", "right"), (dy, "up", "down"))):
            self._wheel[axis] += delta
            while abs(self._wheel[axis]) >= 1:
                button = more if self._wheel[axis] > 0 else less
                self._wheel[axis] -= math.copysign(1, self._wheel[axis])
                self.emit("down", button)
                self.emit("up", button)
                self.lean(button)
                GLib.timeout_add(110, lambda: self.lean(None))
