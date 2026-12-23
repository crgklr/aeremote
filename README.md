# AeRemote

An Apple TV remote for Linux (GTK 4, libadwaita, [pyatv](https://pyatv.dev)).

<img src="docs/screenshot.png" width="300" alt="AeRemote while something plays">

## Install

Packages are on the [releases page](https://github.com/crgklr/aeremote/releases):

| Distro | Install |
|---|---|
| Fedora 44 | `sudo dnf install ./aeremote-*.fc44.x86_64.rpm` |
| Debian 13 | `sudo apt install ./aeremote_*debian13_amd64.deb` |
| Ubuntu 26.04 | `sudo apt install ./aeremote_*ubuntu26.04_amd64.deb` |
| Others, nothing to install | `chmod +x AeRemote-*.AppImage`, then open it |
| Others, for yourself only | Unpack `aeremote-*-x86_64.tar.gz` and run its `./install.sh` |

The AppImage and the `.tar.gz` hold the same files: AeRemote with its own Python,
GTK 4 and libadwaita. They need a 64-bit Intel or AMD computer with a desktop and
glibc 2.39 or newer, and are tried on Fedora 44, Debian 13, Ubuntu 26.04 and Arch.
The AppImage also needs FUSE 3, which most desktops already have.
The AppImage does not add AeRemote to the app grid or Quick Settings; the
`.tar.gz` does both, or runs from its folder with `bin/aeremote`. AppImage
updaters such as Gear Lever can fetch new versions.

On any distro with PyGObject, GTK 4 and libadwaita 1.6 or newer, `install.sh` also
works from a copy of this repository:

    ./install.sh                # install or update
    ./install.sh --uninstall    # remove it; keeps TV pairings

`SHA256SUMS` on the releases page lists every download; check yours with
`sha256sum -c --ignore-missing SHA256SUMS`.

Then open **AeRemote** from the app grid, or run `aeremote`.
`aeremote --demo` tries the window with a pretend TV.

## First use

The first time, pick a TV and type the code it shows. It then offers a second
code, which lets the remote show what is playing. That one is optional.

## The Quick Settings tile

On GNOME 48, 49 and 50 there is also a **TV Remote** tile for Quick Settings (the
menu at the top right). Clicking it opens the remote.

- From a package: log out and back in, then turn on **AeRemote** in the
  Extensions app, or run `gnome-extensions enable aeremote@crgklr.github.io`.
  A package cannot turn it on for you.
- From `install.sh`: it is already on; log out and back in once for it to appear.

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

## What it stores and sends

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
- `tests/test_tv.py`: the real backend against pyatv's fake Apple TV (needs the pyatv source; see the file)
- `tests/shots.py`: walks the window through every screen, off-screen, with checks
- `scripts/package.sh fedora44|debian13|ubuntu26.04`: builds that package in a
  podman container, into `dist/`. `packaging/vendor.txt` lists the Python
  packages that ship inside it

- `scripts/package.sh portable`: the AppImage and the `.tar.gz`, put together from
  Debian 13 by `packaging/runtime.sh`; `tests/portable.sh` tries both on another distro

## License

GPL-3.0-or-later. The packages also contain other people's Python packages under
their own licenses, listed in `third-party/THIRD-PARTY.txt` in
`/usr/share/licenses/aeremote` (Fedora) or `/usr/share/doc/aeremote` (Debian, Ubuntu).
The AppImage and the `.tar.gz` have that in `share/doc/aeremote`, and
`third-party/runtime/PACKAGES.txt` lists the Debian packages inside, with where to
get their source code.

AeRemote is not affiliated with or endorsed by Apple. Apple TV and AirPlay are
trademarks of Apple Inc.

The hand in the app icon is a render of
[Hand gesture1](https://sketchfab.com/3d-models/hand-gesture1-4373c37a0dde401facb10973a7935d15) by Nol22,
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), recolored and combined with our own drawing.
