# AeRemote

An Apple TV remote for Linux (GTK 4, libadwaita, [pyatv](https://pyatv.dev)).

    ./install.sh        # then open "AeRemote", or run aeremote
    aeremote --demo    # try the window with a pretend TV

The first time, pick a TV and type the code it shows. It then offers a second
code, which lets the remote show what is playing. That one is optional.

On GNOME it also adds a **TV Remote** tile to Quick Settings (the menu at the top
right). Log out and back in once for it to appear.

## The touch surface

| Do this | It does |
|---|---|
| Swipe with two fingers on the touchpad, or drag | Swipe |
| Click the middle | Select |
| Click near an edge | Move one step that way |
| Click and hold | Holds that button on the TV |
| Mouse wheel | Up and down |

## Keys

| Key | Button |
|---|---|
| Arrows, Enter | Move, select |
| Esc or Backspace | Back |
| Space | Play or pause |
| H (hold for Control Center) | Home |
| + and − | Volume |
| M | Mute, when the TV reports its volume |
| A | Apps |

When a text field opens on the TV, a field appears here; type and it follows.
Esc goes back to the remote.

## Notes

- Pairing keys are in `~/.config/aeremote/pyatv.json`, readable only by you.
- App artwork comes from Apple's public store lookup, which is sent the
  identifiers of the TV's apps. It is kept for 30 days in `~/.cache/aeremote`.
- YouTube's TV app shares no thumbnails, so while it plays, the video's title and
  channel are searched on YouTube to find one.
- `aeremote --debug` logs what happens.

## Code

- `tv.py`: everything that talks to the TV, on its own thread
- `app.py`: the window; `pad.py`: the touch surface; `widgets.py`: buttons and glyphs
- `clicks.py`: the click sounds, made in code; `PRESS`, `RELEASE` and `SHELL` shape the buttons
- `shell/`: the GNOME Shell extension for the Quick Settings tile
- `tests/test_tv.py`: the real backend against pyatv's fake Apple TV
- `tests/shots.py`: walks the window through every screen, off-screen, with checks
