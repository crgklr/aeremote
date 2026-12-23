#!/bin/bash
# Installs (or removes) AeRemote for the current user.
#
#   ./install.sh               install or update
#   ./install.sh --uninstall   remove it; keeps TV pairings
#   ./install.sh --purge       remove it and its pairings
#
# In the unpacked .tar.gz everything it needs is included. From the source it
# needs PyGObject, GTK 4 and libadwaita 1.6 or newer:
#   Fedora:          python3-gobject gobject-introspection gtk4 libadwaita
#   Debian, Ubuntu:  python3-gi python3-venv gir1.2-gtk-4.0 gir1.2-adw-1
# Everything else goes in its own venv. (There are .rpm and .deb packages too;
# see README.md.)
set -euo pipefail

HERE=$(cd "$(dirname "$0")" && pwd)
ID=io.github.crgklr.aeremote
DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
APP="$DATA/aeremote"
BIN="$HOME/.local/bin/aeremote"
DESKTOP="$DATA/applications/$ID.desktop"
ICONS="$DATA/icons/hicolor"
TILE=aeremote@crgklr.github.io
SHELL_EXT="$DATA/gnome-shell/extensions/$TILE"
RUNTIME=lib/aeremote/runtime/bin/python3  # only the .tar.gz has it
PYTHON=python3
for place in "$APP" "$HERE"; do
    [ ! -x "$place/$RUNTIME" ] || PYTHON="$place/$RUNTIME"
done
# Turns the Quick Settings tile on or off, leaving other extensions alone.
tile() {
    "$PYTHON" - "$TILE" "$1" <<'PY'
import sys
from gi.repository import Gio
source = Gio.SettingsSchemaSource.get_default()
if source and source.lookup("org.gnome.shell", True):
    settings = Gio.Settings.new("org.gnome.shell")
    names = [n for n in settings.get_strv("enabled-extensions") if n != sys.argv[1]]
    settings.set_strv("enabled-extensions", names + [sys.argv[1]] * (sys.argv[2] == "on"))
    Gio.Settings.sync()
PY
}
die() { echo "Error: $*" >&2; exit 1; }
refresh() {
    command -v update-desktop-database >/dev/null && update-desktop-database -q "$DATA/applications" || true
    # An out-of-date icon index hides new icons, so bring an existing one up to date.
    if [ -f "$DATA/icons/hicolor/icon-theme.cache" ]; then
        gtk4-update-icon-cache -qtf "$DATA/icons/hicolor" 2>/dev/null ||
            gtk-update-icon-cache -qtf "$DATA/icons/hicolor" 2>/dev/null || touch "$DATA/icons/hicolor"
    fi
}

case "${1:-}" in
    --uninstall|--purge)
        tile off
        rm -rf "$APP" "$SHELL_EXT"
        rm -f "$BIN" "$DESKTOP" "$ICONS"/*/apps/"$ID".*
        if [ "$1" = --purge ]; then
            rm -rf "${XDG_CONFIG_HOME:-$HOME/.config}/aeremote" "${XDG_CACHE_HOME:-$HOME/.cache}/aeremote"
        fi
        refresh
        echo "Removed."
        exit ;;
    "") ;;
    *) sed -n '2,6p' "$0" | sed 's/^# \{0,1\}//'; exit 2 ;;
esac

mkdir -p "$(dirname "$BIN")" "$(dirname "$DESKTOP")" "$ICONS"
if [ -x "$HERE/$RUNTIME" ]; then
    icons="$HERE/share/icons/hicolor"
    desktop="$HERE/share/applications/$ID.desktop"
    extension="$HERE/share/gnome-shell/extensions/$TILE"
    rm -rf "$APP" "$BIN"
    mkdir -p "$APP"
    cp -r "$HERE/bin" "$HERE/lib" "$HERE/share" "$APP/"
    ln -s "$APP/bin/aeremote" "$BIN"
else
    icons="$HERE/data/icons/hicolor"
    desktop="$HERE/data/$ID.desktop"
    extension="$HERE/shell/$TILE"
    python3 -c 'import gi
gi.require_version("Gtk", "4.0"); gi.require_version("Adw", "1")
from gi.repository import Adw; Adw.BottomSheet' 2>/dev/null ||
        die "PyGObject, GTK 4 and libadwaita 1.6+ are needed; the top of this script lists the packages."
    want=$(python3 -c 'import sys; print("%d.%d" % sys.version_info[:2])')
    have=$("$APP/venv/bin/python" -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null || true)
    if [ "$want" != "$have" ]; then
        rm -rf "$APP"
        python3 -m venv --system-site-packages "$APP/venv"
    fi
    "$APP/venv/bin/python" -m pip install --quiet --disable-pip-version-check -r "$HERE/requirements.txt"
    rm -rf "$APP/aeremote" "$BIN"
    cp -r "$HERE/aeremote" "$APP/"
    cat > "$BIN" <<SH
#!/bin/sh
PYTHONPATH="$APP" exec "$APP/venv/bin/python" -P -m aeremote "\$@"
SH
    chmod +x "$BIN"
fi
rm -f "$ICONS/scalable/apps/$ID.svg"  # the icon before 0.1.2
cp -r "$icons/." "$ICONS/"
sed "s|^Exec=.*|Exec=$BIN|" "$desktop" > "$DESKTOP"
refresh
if command -v gnome-shell >/dev/null; then
    new=no
    [ -d "$SHELL_EXT" ] || new=yes
    rm -rf "$SHELL_EXT"
    mkdir -p "$(dirname "$SHELL_EXT")"
    cp -r "$extension" "$SHELL_EXT"
    tile on
    [ $new = no ] || echo "Log out and back in once to see the TV Remote tile in Quick Settings."
fi
"$BIN" --help >/dev/null || die "the installed command does not start."
echo "Installed. Open AeRemote from the app grid, or run: aeremote"
