"""Everything that talks to an Apple TV.

pyatv runs on its own thread with its own asyncio loop. The window calls the
plain methods of `Remote` (they return at once), and hears back through one
`emit(event, value)` callback, always on the GTK thread.

Two protocols are used, each paired with its own code:
  Companion  buttons, touch surface, keyboard, apps, power. Required.
  AirPlay    what is playing, with artwork. Optional.
"""
import asyncio
import collections
import json
import logging
import os
import shutil
import threading
import time

import aiohttp
import pyatv
from pyatv import exceptions
from pyatv.const import (DeviceState, FeatureName, FeatureState, KeyboardFocusState,
                         PairingRequirement, PowerState, Protocol, TouchAction)
from pyatv.interface import (AudioListener, DeviceListener, KeyboardListener,
                             PowerListener, PushListener)
from pyatv.protocols.companion.api import HidCommand
from pyatv.storage.file_storage import FileStorage

from . import youtube

log = logging.getLogger("aeremote")

NAME = "AeRemote"
OLD_NAME = "nixremote"  # what the app was called before; see carry_over_settings
BUTTONS = {
    "up": HidCommand.Up, "down": HidCommand.Down, "left": HidCommand.Left,
    "right": HidCommand.Right, "select": HidCommand.Select, "back": HidCommand.Menu,
    "home": HidCommand.Home, "playpause": HidCommand.PlayPause,
    "volup": HidCommand.VolumeUp, "voldown": HidCommand.VolumeDown,
}
STALE = 3.0          # a press waiting longer than this for a connection is dropped
REPLY_TIMEOUT = 3.0  # the TV answers in milliseconds; past this the link is dead
ART_WAITS = (0, 1, 2, 3, 5, 8)  # seconds between requests for artwork
ICON_URL = "https://itunes.apple.com/lookup"


def config_dir():
    return os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "aeremote")


def carry_over_settings():
    """Copy the pairings and settings of this app's earlier name, once."""
    new, old = config_dir(), os.path.join(os.path.dirname(config_dir()), OLD_NAME)
    if os.path.exists(new) or not os.path.isdir(old):
        return
    part = new + ".new"  # renamed into place, so a copy cut short is never used
    try:
        shutil.rmtree(part, ignore_errors=True)
        shutil.copytree(old, part)
        os.chmod(part, 0o700)
        os.rename(part, new)
    except (OSError, shutil.Error) as err:
        log.warning("the earlier settings could not be copied: %s", err)
        shutil.rmtree(part, ignore_errors=True)


def cache_dir():
    return os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "aeremote")


def needs_code(service):
    """Whether a service still has to be paired (None if it cannot be)."""
    if service is None or service.pairing in (PairingRequirement.Unsupported, PairingRequirement.Disabled):
        return None
    return service.pairing != PairingRequirement.NotNeeded and not service.credentials


def link_is_dead(error):
    """A refusal from the TV is an answer; silence or a closed socket is not."""
    while error is not None:
        if isinstance(error, (asyncio.TimeoutError, OSError, exceptions.ConnectionLostError,
                              exceptions.InvalidStateError)):
            return True
        error = error.__cause__
    return False


class _Listener(DeviceListener, PowerListener, KeyboardListener, AudioListener, PushListener):
    """Forwards pyatv's callbacks for one connection."""

    def __init__(self, remote, lost):
        self.remote, self.lost = remote, lost

    def connection_lost(self, exception):
        self.lost.set()

    def connection_closed(self):
        self.lost.set()

    def powerstate_update(self, old_state, new_state):
        self.remote._power_changed(new_state)

    def focusstate_update(self, old_state, new_state):
        self.remote._typing_changed()

    def volume_update(self, old_level, new_level):
        self.remote._volume_changed()

    def volume_device_update(self, output_device, old_level, new_level):
        pass

    def outputdevices_update(self, old_devices, new_devices):
        pass

    def playstatus_update(self, updater, playstatus):
        self.remote._spawn(self.remote._playing_changed(playstatus))

    def playstatus_error(self, updater, exception):
        log.info("now playing: %s", exception)


class Remote:
    def __init__(self, emit, post):
        self._emit_ui, self._post = emit, post
        carry_over_settings()
        self.settings = self._load_settings()
        self.loop = asyncio.new_event_loop()
        self.storage = None
        self.confs = {}
        self.atv = self.api = None
        self._session_task = self._pairing = self._pairing_for = None
        self._wake = self._work = None
        self._queue = collections.deque()
        self._held = set()
        self._text = self._text_task = None
        self._muted_from = None
        self._art_id = None
        self._typing = False
        self._tasks = set()
        self._ready = threading.Event()
        threading.Thread(target=self._thread, daemon=True, name="appletv").start()
        self._ready.wait()

    # ---- called from the window -------------------------------------------------

    def scan(self):
        self._call(self._scan())

    def connect(self, tv_id):
        self._call(self._connect(tv_id))

    def disconnect(self):
        self._call(self._stop_session())

    def forget(self, tv_id):
        self._call(self._forget(tv_id))

    def pair(self, tv_id, what):
        """what: "remote" or "playing"."""
        self._call(self._pair_begin(tv_id, what))

    def pair_code(self, code):
        self._call(self._pair_finish(code))

    def pair_cancel(self):
        self._call(self._pair_cancel())

    def press(self, button):
        self._call_soon(self._enqueue, "press", button)

    def release(self, button):
        self._call_soon(self._enqueue, "release", button)

    def tap(self, button):
        self.press(button)
        self.release(button)

    def touch(self, phase, x, y):
        """phase: "begin", "move" or "end"; x and y run 0-1000."""
        self._call_soon(self._enqueue, phase, (int(x), int(y)))

    def power(self, on):
        self._call_soon(self._enqueue, "power", on)

    def launch(self, bundle_id):
        self._call_soon(self._enqueue, "launch", bundle_id)

    def mute(self):
        self._call(self._mute())

    def seek(self, seconds):
        self._call(self._seek(seconds))

    def type_text(self, text):
        self._call_soon(self._type, text)

    def check(self):
        """The laptop woke or the window came back: find out if the link survived."""
        self._call(self._check())

    def close(self):
        done = asyncio.run_coroutine_threadsafe(self._shutdown(), self.loop)
        try:
            done.result(2)
        except Exception:  # quitting either way
            pass

    # ---- plumbing ---------------------------------------------------------------

    def _thread(self):
        asyncio.set_event_loop(self.loop)
        self._wake, self._work = asyncio.Event(), asyncio.Event()
        self.loop.run_until_complete(self._open_storage())
        self._ready.set()
        self.loop.run_forever()

    async def _open_storage(self):
        # Pairing keys: readable by this user only, from the first byte.
        os.makedirs(config_dir(), mode=0o700, exist_ok=True)
        path = os.path.join(config_dir(), "pyatv.json")
        if os.path.exists(path):
            os.chmod(path, 0o600)
        else:
            os.close(os.open(path, os.O_CREAT | os.O_WRONLY, 0o600))
        self.storage = FileStorage(path, self.loop)
        if os.path.getsize(path):
            await self.storage.load()

    def _load_settings(self):
        try:
            with open(os.path.join(config_dir(), "settings.json"), encoding="utf-8") as fh:
                return json.load(fh)
        except (OSError, ValueError):
            return {}

    def save_settings(self):
        os.makedirs(config_dir(), mode=0o700, exist_ok=True)
        path = os.path.join(config_dir(), "settings.json")
        with open(path + ".new", "w", encoding="utf-8") as fh:
            json.dump(self.settings, fh, indent=1)
        os.replace(path + ".new", path)

    def emit(self, event, value=None):
        self._post(self._emit_ui, event, value)

    def _call(self, coro):
        self._call_soon(self._spawn, coro)

    def _call_soon(self, fn, *args):
        self.loop.call_soon_threadsafe(fn, *args)

    def _spawn(self, coro):
        task = self.loop.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._finished)
        return task

    def _finished(self, task):
        self._tasks.discard(task)
        if not task.cancelled() and task.exception():
            log.warning("background task failed", exc_info=task.exception())

    async def _shutdown(self):
        await self._pair_cancel()
        await self._stop_session()

    # ---- finding TVs --------------------------------------------------------------

    async def _find(self, **where):
        found = await pyatv.scan(self.loop, storage=self.storage, **where)
        for conf in found:
            if needs_code(conf.get_service(Protocol.Companion)) is None:
                continue  # a HomePod, a Mac, or an AirPlay-only television
            self.confs[conf.identifier] = conf
        return found

    async def _scan(self):
        self.emit("scanning", True)
        try:
            await self._find(timeout=4)
        except Exception as err:
            log.warning("scan failed: %s", err)
        self._emit_tvs()
        self.emit("scanning", False)

    def _emit_tvs(self):
        self.emit("tvs", sorted((self._describe(c) for c in self.confs.values()), key=lambda t: t["name"].lower()))

    @staticmethod
    def _describe(conf):
        return {"id": conf.identifier, "name": conf.name, "model": conf.device_info.model_str,
                "paired": needs_code(conf.get_service(Protocol.Companion)) is False,
                "playing": needs_code(conf.get_service(Protocol.AirPlay))}

    async def _locate(self, tv_id):
        """The TV's current address. Asks its last address first, which is quick."""
        address = self.settings.get("addresses", {}).get(tv_id)
        self.confs.pop(tv_id, None)
        for where in ([{"hosts": [address], "timeout": 2}] if address else []) + [{"identifier": tv_id, "timeout": 5}]:
            try:
                await self._find(**where)
            except Exception as err:
                log.info("looking for the TV: %s", err)
            if tv_id in self.confs:
                conf = self.confs[tv_id]
                self.settings.setdefault("addresses", {})[tv_id] = str(conf.address)
                self.save_settings()
                return conf
        return None

    async def _forget(self, tv_id):
        await self._stop_session()
        conf = self.confs.get(tv_id)
        for stored in list(self.storage.settings):
            protocols = stored.protocols
            ids = {protocols.companion.identifier, protocols.airplay.identifier, protocols.mrp.identifier}
            if tv_id in ids or (conf and ids & set(conf.all_identifiers)):
                await self.storage.remove_settings(stored)
        await self.storage.save()
        self.confs.pop(tv_id, None)
        self.settings.get("addresses", {}).pop(tv_id, None)
        if self.settings.get("tv") == tv_id:
            self.settings.pop("tv")
        self.save_settings()
        await self._scan()

    # ---- pairing --------------------------------------------------------------------

    async def _pair_begin(self, tv_id, what):
        await self._pair_cancel()
        self._pairing_for = (tv_id, what)
        try:
            conf = self.confs.get(tv_id) or await self._locate(tv_id)
            if conf is None:
                raise exceptions.ConnectionFailedError("not found")
            (await self.storage.get_settings(conf)).info.name = NAME
            pairing = await pyatv.pair(conf, Protocol.Companion if what == "remote" else Protocol.AirPlay,
                                       self.loop, storage=self.storage, name=NAME)
            self._pairing = pairing
            await pairing.begin()
        except Exception as err:
            log.warning("pairing could not start: %s", err)
            if self._pairing_for == (tv_id, what):
                await self._pair_cancel()
                self.emit("pairing", {"stage": "failed", "what": what})
            return
        self.emit("pairing", {"stage": "code", "what": what})

    async def _pair_finish(self, code):
        pairing, self._pairing = self._pairing, None
        if not pairing:
            return
        tv_id, what = self._pairing_for
        try:
            pairing.pin(code)
            await pairing.finish()
            good = pairing.has_paired
        except Exception as err:
            log.info("pairing: %s", err)
            good = False
        await pairing.close()
        if not good:
            self.emit("pairing", {"stage": "wrong", "what": what})
            return
        await self.storage.save()
        conf = self.confs[tv_id]
        conf.apply(await self.storage.get_settings(conf))
        self.emit("pairing", {"stage": "done", "what": what, "tv": self._describe(conf)})
        self._emit_tvs()

    async def _pair_cancel(self):
        pairing, self._pairing, self._pairing_for = self._pairing, None, None
        if pairing:
            await pairing.close()

    # ---- the connection ---------------------------------------------------------------

    async def _connect(self, tv_id):
        await self._stop_session()
        self.settings["tv"] = tv_id
        self.save_settings()
        self._session_task = self._spawn(self._session(tv_id))

    async def _stop_session(self):
        task, self._session_task = self._session_task, None
        if task:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        self._queue.clear()

    async def _session(self, tv_id):
        """Keeps one TV connected until told to stop."""
        delay = 1
        while True:
            self.emit("state", "connecting")
            self._wake.clear()
            conf = await self._locate(tv_id)
            if conf and needs_code(conf.get_service(Protocol.Companion)):
                self.emit("state", "unpaired")
                return
            lost = asyncio.Event()
            try:
                if conf is None:
                    raise exceptions.ConnectionFailedError("not on the network")
                atv = await self._open(conf)
            except exceptions.AuthenticationError as err:
                log.warning("the TV refused the pairing: %s", err)
                self.emit("state", "unpaired")
                return
            except Exception as err:
                log.info("could not connect: %s", err)
                self.emit("state", "offline")
                try:  # a button press or the laptop waking cuts the wait short
                    await asyncio.wait_for(self._wake.wait(), delay)
                except asyncio.TimeoutError:
                    pass
                delay = min(delay * 2, 20)
                continue
            delay = 1
            pump = None
            try:
                self._attach(atv, lost)
                pump = self.loop.create_task(self._pump(lost))
                self.emit("state", "connected")
                self._spawn(self._fetch_apps())
                await lost.wait()
                log.info("connection lost")
            finally:
                if pump:
                    pump.cancel()
                self.atv = self.api = None
                self._held.clear()
                self.emit("playing", None)
                self.emit("app", None)
                self.emit("typing", None)
                atv.listener = None
                closing = atv.close()
                if closing:
                    await asyncio.wait(closing, timeout=1.5)

    async def _open(self, conf):
        try:
            return await asyncio.wait_for(pyatv.connect(conf, self.loop, storage=self.storage), 12)
        except Exception as err:
            airplay = conf.get_service(Protocol.AirPlay)
            if not airplay or not airplay.credentials:
                raise
            # Trouble with now-playing must not take the buttons down with it.
            log.info("full connection failed (%s); trying buttons only", err)
        buttons_only = pyatv.conf.AppleTV(conf.address, conf.name, conf.deep_sleep, conf.properties, conf.device_info)
        buttons_only.add_service(conf.get_service(Protocol.Companion))
        return await asyncio.wait_for(pyatv.connect(buttons_only, self.loop, storage=self.storage), 12)

    def _attach(self, atv, lost):
        self.atv = atv
        self.api = atv.remote_control.get(Protocol.Companion).api
        self._listener = _Listener(self, lost)  # pyatv keeps only weak references
        atv.listener = self._listener
        atv.power.listener = self._listener
        atv.audio.listener = self._listener
        atv.keyboard.listener = self._listener
        self._art_id = self._muted_from = None
        self._typing = False
        self._power_changed(atv.power.power_state)
        self._typing_changed()
        self._spawn(self._volume_later())
        try:
            atv.push_updater.listener = self._listener
            atv.push_updater.start()
            self._spawn(self._watch_app(atv))
        except exceptions.NotSupportedError:
            pass  # AirPlay is not paired

    async def _check(self):
        self._wake.set()
        api = self.api
        if api and not await self._alive(api) and api is self.api:
            self._listener.lost.set()

    @staticmethod
    async def _alive(api):
        try:
            await asyncio.wait_for(api.fetch_attention_state(), 1.5)
        except Exception as err:
            return not link_is_dead(err)
        return True

    # ---- buttons and touch, strictly in order ---------------------------------------------

    def _enqueue(self, kind, value):
        if not self._session_task:
            return
        if kind in ("begin", "move", "end"):
            if not self.api:
                return
            if kind == "move" and self._queue and self._queue[-1][0] == "move":
                self._queue.pop()  # only the newest finger position matters
        self._queue.append((kind, value, time.monotonic()))
        self._work.set()
        self._wake.set()

    async def _pump(self, lost):
        api = self.api
        while True:
            while not self._queue:
                self._work.clear()
                await self._work.wait()
            kind, value, when = self._queue.popleft()
            if time.monotonic() - when > STALE and kind != "release":
                continue
            try:
                await asyncio.wait_for(self._perform(api, kind, value), REPLY_TIMEOUT)
            except Exception as err:
                log.info("%s %s: %r", kind, value, err)
                if link_is_dead(err):
                    lost.set()
                    return

    async def _perform(self, api, kind, value):
        if kind == "press":
            self._held.add(value)
            await api.hid_command(True, BUTTONS[value])
        elif kind == "release":
            if value in self._held:  # its press may have been dropped as stale
                self._held.discard(value)
                await api.hid_command(False, BUTTONS[value])
        elif kind == "power":
            await api.hid_command(False, HidCommand.Wake if value else HidCommand.Sleep)
        elif kind == "launch":
            await api.launch_app(value)
        else:
            phase = {"begin": TouchAction.Press, "move": TouchAction.Hold, "end": TouchAction.Release}[kind]
            await api.hid_event(*value, phase)

    # ---- state coming back ------------------------------------------------------------------

    def _power_changed(self, state):
        self.emit("power", {PowerState.On: True, PowerState.Off: False}.get(state))

    async def _volume_later(self):
        await asyncio.sleep(0.5)  # the TV reports its volume just after connecting
        self._volume_changed()

    def _audio(self):
        """Whichever protocol can set an exact volume right now, if either can."""
        for protocol in (Protocol.Companion, Protocol.MRP):
            features = self.atv and self.atv.features.get(protocol)
            if features and features.get_feature(FeatureName.SetVolume).state == FeatureState.Available:
                return self.atv.audio.get(protocol)
        return None

    def _volume_changed(self):
        """Level 0-100, or None when only the television itself knows its volume."""
        if not self.atv:
            return
        audio = self._audio()
        level = audio.volume if audio else None
        if level:
            self._muted_from = None
        self.emit("volume", level)

    async def _mute(self):
        audio = self._audio()
        if not audio:
            return
        level = audio.volume
        target, keep = (0.0, level) if level > 0 else (self._muted_from or 20.0, None)
        try:
            await audio.set_volume(target)
        except (asyncio.TimeoutError, exceptions.ProtocolError) as err:
            log.info("mute: %r", err)
        self._muted_from = keep
        self._volume_changed()

    def _typing_changed(self):
        self._spawn(self._typing_settled(self.atv))

    async def _typing_settled(self, atv):
        # Reading or writing text restarts the TV's text session, which can look
        # like the keyboard closing for a moment. Report only what lasts.
        if atv.keyboard.text_focus_state != KeyboardFocusState.Focused:
            await asyncio.sleep(0.4)
        if atv is not self.atv:
            return
        if atv.keyboard.text_focus_state != KeyboardFocusState.Focused:
            self._typing = False
            self.emit("typing", None)
        elif not self._typing:
            self._typing = True
            try:
                text = await asyncio.wait_for(atv.keyboard.text_get(), REPLY_TIMEOUT)
            except Exception as err:
                log.info("reading the text field: %r", err)
                text = ""
            self.emit("typing", text or "")

    def _type(self, text):
        self._text = text
        if not self._text_task or self._text_task.done():
            self._text_task = self._spawn(self._send_text())

    async def _send_text(self):
        while self._text is not None and self.atv:
            text, self._text = self._text, None
            try:
                await asyncio.wait_for(self.atv.keyboard.text_set(text), REPLY_TIMEOUT)
            except Exception as err:
                log.info("typing: %r", err)

    async def _seek(self, seconds):
        if self.atv:
            try:
                await asyncio.wait_for(self.atv.remote_control.set_position(int(seconds)), REPLY_TIMEOUT)
            except Exception as err:
                log.info("seek: %r", err)

    async def _playing_changed(self, status):
        atv = self.atv
        if not atv:
            return
        if status.device_state in (DeviceState.Idle, DeviceState.Stopped) or not status.title:
            self._art_id = None
            self.emit("playing", None)
            return
        try:
            app = atv.metadata.app
        except exceptions.NotSupportedError:
            app = None
        if status.series_name:
            detail = status.series_name
            if status.season_number and status.episode_number:
                detail += f" · S{status.season_number} E{status.episode_number}"
        else:
            detail = status.artist or (app.name if app else "") or ""
        self.emit("playing", {
            "title": status.title, "detail": detail, "app": app.name if app else "",
            "running": status.device_state == DeviceState.Playing,
            "position": status.position, "length": status.total_time, "at": time.monotonic(),
        })
        key = (status.title, detail, atv.metadata.artwork_id)
        if key != self._art_id:
            self._art_id = key
            self._spawn(self._artwork(atv, key))

    async def _artwork(self, atv, key):
        """Find the picture for what is playing.

        Apps often have it ready only some seconds after the title, and nothing
        announces it then, so ask a few times before giving up.
        """
        for attempt, wait in enumerate(ART_WAITS):
            await asyncio.sleep(wait)
            if atv is not self.atv or key != self._art_id:
                return
            picture = await self._ask_for_artwork(atv)
            if not picture and attempt < 3:  # a few tries: the length can follow the title
                picture = await self._youtube_artwork(atv)
            if atv is not self.atv or key != self._art_id:
                return
            if picture or attempt == 0:  # on the first miss, clear the previous picture
                self.emit("artwork", picture)
            if picture:
                return
        log.info("no artwork came for %s; the TV said: %s", key, atv.metadata.get(Protocol.MRP).psm.playing.metadata)

    @staticmethod
    async def _ask_for_artwork(atv):
        # pyatv's own artwork() does not ask unless the app has flagged a picture,
        # and remembers an empty answer. Ask the TV itself.
        source = atv.metadata.get(Protocol.MRP)
        for size in ((400, -1), (400, 400)):
            try:
                art = await asyncio.wait_for(source._fetch_artwork(*size), 5)
            except Exception as err:
                log.info("artwork %s: %r", size, err)
                continue
            if art and art.bytes:
                return art.bytes
        return None

    @staticmethod
    async def _youtube_artwork(atv):
        try:
            if atv.metadata.app.identifier != youtube.APP:
                return None
            now = await atv.metadata.playing()
            return await youtube.thumbnail(now.title, now.artist, now.total_time) if now.title else None
        except Exception as err:
            log.info("youtube thumbnail: %r", err)
            return None

    async def _watch_app(self, atv):
        """Report which app the TV has in charge of playback, even between videos."""
        last = None
        while atv is self.atv:
            try:
                app = atv.metadata.app
            except (exceptions.NotSupportedError, exceptions.BlockedStateError):
                return
            app = app.identifier if app else None
            if app != last:
                last = app
                self.emit("app", app)
            await asyncio.sleep(1)

    # ---- apps --------------------------------------------------------------------------------

    async def _fetch_apps(self):
        atv = self.atv
        try:
            apps = await asyncio.wait_for(atv.apps.app_list(), 6)
        except Exception as err:
            log.info("app list: %r", err)
            return
        apps = [{"id": a.identifier, "name": a.name} for a in apps if a.name]
        self.emit("apps", apps)
        folder = os.path.join(cache_dir(), "icons")
        os.makedirs(folder, exist_ok=True)

        def path(app_id):
            return os.path.join(folder, "".join(c if c.isalnum() or c in ".-" else "_" for c in app_id))

        def stale(app_id):  # an empty file marks "the store has no artwork"
            try:
                return time.time() - os.path.getmtime(path(app_id)) > 30 * 86400
            except OSError:
                return True

        wanted = [a["id"] for a in apps if stale(a["id"])]
        try:
            await self._download_icons(wanted, path)
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as err:
            log.info("app artwork: %r", err)
        self.emit("icons", {a["id"]: path(a["id"]) for a in apps
                            if os.path.exists(path(a["id"])) and os.path.getsize(path(a["id"]))})

    @staticmethod
    async def _download_icons(wanted, path):
        if not wanted:
            return
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=20)) as web:
            for start in range(0, len(wanted), 40):
                batch = wanted[start:start + 40]
                async with web.get(ICON_URL, params={"bundleId": ",".join(batch), "entity": "tvSoftware"}) as reply:
                    reply.raise_for_status()
                    found = {r["bundleId"]: r["artworkUrl512"].replace("512x512bb", "320x320bb")
                             for r in (await reply.json(content_type=None))["results"] if r.get("artworkUrl512")}
                for app_id in batch:
                    data = b""
                    if app_id in found:
                        async with web.get(found[app_id]) as reply:
                            if reply.status != 200:
                                continue
                            data = await reply.read()
                    with open(path(app_id), "wb") as fh:
                        fh.write(data)
