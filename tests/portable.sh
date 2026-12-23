#!/bin/bash
# Tries dist/'s AppImage and .tar.gz in a fresh container of another distro:
#
#   tests/portable.sh fedora44|debian13|ubuntu26.04|arch
#
# The container has graphics drivers and a font but no GTK, and no network while
# the app runs, so it cannot find anybody's TV. Pictures go in dist/screens-DISTRO.
set -euo pipefail

if [ "${1:-}" != --inside ]; then
    ROOT=$(cd "$(dirname "$0")/.." && pwd)
    apt="apt-get -qq update && DEBIAN_FRONTEND=noninteractive apt-get -qq install -y --no-install-recommends \
        weston xvfb imagemagick dbus fuse3 fonts-dejavu-core libegl1 libgl1 libgl1-mesa-dri mesa-vulkan-drivers libpulse0 ca-certificates curl"
    case "${1:-}" in
        fedora44)
            image=registry.fedoraproject.org/fedora:44
            setup="dnf -y -q install --setopt=install_weak_deps=False weston xorg-x11-server-Xvfb ImageMagick dbus-daemon \
                fuse3 dejavu-sans-fonts mesa-libEGL mesa-libGL mesa-dri-drivers mesa-vulkan-drivers pulseaudio-libs" ;;
        debian13)    image=docker.io/library/debian:trixie setup=$apt ;;
        ubuntu26.04) image=docker.io/library/ubuntu:26.04 setup=$apt ;;
        arch)
            image=docker.io/library/archlinux:latest
            setup="pacman -Syu --noconfirm --needed weston xorg-server-xvfb imagemagick dbus fuse3 ttf-dejavu mesa vulkan-swrast libpulse" ;;
        *) sed -n '2,7p' "$0" | sed 's/^# \{0,1\}//'; exit 2 ;;
    esac
    # pyatv's source holds the fake TV that tests/test_tv.py talks to.
    pyatv=https://files.pythonhosted.org/packages/de/7e/b752fdae36f3f63243da26a6e490ac019a03f8134339cab1d82401008aca/pyatv-0.18.0.tar.gz
    podman build -q -t "aeremote-try-$1" - <<END
FROM $image
RUN ($setup) >/dev/null
RUN curl -fsSL -o /pyatv.tar.gz $pyatv \
    && echo "f650807f6d5c15460677152d38c97e83d22ddfe2113d63689e71d9a27b616c35  /pyatv.tar.gz" | sha256sum -c --quiet \
    && mkdir /pyatv && tar -xzf /pyatv.tar.gz -C /pyatv --strip-components=1
END
    rm -rf "$ROOT/dist/screens-$1"
    mkdir -p "$ROOT/dist/screens-$1"
    # /dev/fuse is what an AppImage opens itself with.
    exec podman run --rm --network none --security-opt label=disable --device /dev/fuse --cap-add SYS_ADMIN \
        -v "$ROOT/tests:/try/tests:ro" -v "$ROOT/dist:/dist:ro" -v "$ROOT/dist/screens-$1:/out" \
        "aeremote-try-$1" bash /try/tests/portable.sh --inside
fi

if ldconfig -p | grep -E 'libgtk-4|libadwaita'; then echo "This container has its own GTK 4."; exit 1; fi
export HOME=/root XDG_RUNTIME_DIR=/run/try GTK_A11Y=none GDK_DEBUG=no-portals PYATV_SRC=/pyatv
mkdir -m 700 $XDG_RUNTIME_DIR

# Everything, with this Python: the look on Wayland, the talking to a TV,
# the certificates, and the computer's own sound library.
check() {
    echo "== $1: tests"
    mkdir -p "/out/$1"
    (cd /; "$2" -I /try/tests/shots.py "/out/$1"; "$2" -I /try/tests/test_tv.py
     "$2" -I -c 'import ssl; assert ssl.create_default_context().get_ca_certs(); print("ok   certificates")'
     "$2" -I -c 'import ctypes, os; ctypes.CDLL("libpulse.so.0", os.RTLD_NOW); print("ok   sound library")')
}
# The app as people start it, on X11, with a picture of the screen.
demo() {
    echo "== $1: --demo"
    "$2" --help >/dev/null
    DISPLAY=:9 WAYLAND_DISPLAY='' "$2" --demo & app=$!
    sleep 12
    DISPLAY=:9 import -window root "/out/$1/demo.png"
    kill $app  # fails, and so does this script, if it is no longer running
    wait $app || true
}
export -f check demo

Xvfb :9 -screen 0 700x950x24 2>/dev/null &
weston --backend=headless --renderer=gl --width=1300 --height=950 --socket=try --idle-time=0 2>/tmp/weston.log &
until [ -S $XDG_RUNTIME_DIR/try ]; do sleep 0.2; done
export WAYLAND_DISPLAY=try GSETTINGS_BACKEND=memory

dbus-run-session -- bash -euo pipefail -c '
    appimage=$(ls /dist/AeRemote-*.AppImage)
    "$appimage" --appimage-mount > /tmp/mount & mounted=$!
    until [ -s /tmp/mount ]; do sleep 0.2; done
    check appimage "$(cat /tmp/mount)/usr/lib/aeremote/runtime/bin/python3"
    demo appimage "$appimage"
    kill $mounted

    mkdir /tmp/unpacked
    tar -xzf /dist/aeremote-*.tar.gz -C /tmp/unpacked --strip-components=1
    /tmp/unpacked/install.sh
    rm -r /tmp/unpacked
    check tar "$HOME/.local/share/aeremote/lib/aeremote/runtime/bin/python3"
    demo tar "$HOME/.local/bin/aeremote"
    "$HOME/.local/bin/aeremote" --help >/dev/null
'
