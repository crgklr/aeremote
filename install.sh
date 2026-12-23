#!/bin/bash
# Installs (or removes) AeRemote for the current user.
#
#   ./install.sh               install or update
#   ./install.sh --uninstall   remove it; keeps TV pairings
#   ./install.sh --purge       remove it and its pairings
#
# Needs PyGObject, GTK 4 and libadwaita 1.6 or newer (on Fedora:
# python3-gobject gtk4 libadwaita). Everything else goes in its own venv.
set -euo pipefail

HERE=$(cd "$(dirname "$0")" && pwd)
ID=io.github.aersuite.aeremote
DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
APP="$DATA/aeremote"
BIN="$HOME/.local/bin/aeremote"
DESKTOP="$DATA/applications/$ID.desktop"
ICON="$DATA/icons/hicolor/scalable/apps/$ID.svg"
TILE=aeremote@aersuite.github.io
SHELL_EXT="$DATA/gnome-shell/extensions/$TILE"
# Turns the Quick Settings tile on or off, leaving other extensions alone.
tile() {
    python3 - "$TILE" "$1" <<'PY'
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
        rm -f "$BIN" "$DESKTOP" "$ICON"
        if [ "$1" = --purge ]; then
            rm -rf "${XDG_CONFIG_HOME:-$HOME/.config}/aeremote" "${XDG_CACHE_HOME:-$HOME/.cache}/aeremote"
        fi
        refresh
        echo "Removed."
        exit ;;
    "") ;;
    *) sed -n '2,9p' "$0" | sed 's/^# \{0,1\}//'; exit 2 ;;
esac

python3 -c 'import gi
gi.require_version("Gtk", "4.0"); gi.require_version("Adw", "1")
from gi.repository import Adw; Adw.BottomSheet' 2>/dev/null ||
    die "PyGObject, GTK 4 and libadwaita 1.6+ are needed (Fedora: sudo dnf install python3-gobject gtk4 libadwaita)."

mkdir -p "$APP" "$(dirname "$BIN")" "$(dirname "$DESKTOP")" "$(dirname "$ICON")"
want=$(python3 -c 'import sys; print("%d.%d" % sys.version_info[:2])')
have=$("$APP/venv/bin/python" -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null || true)
if [ "$want" != "$have" ]; then
    rm -rf "$APP/venv"
    python3 -m venv --system-site-packages "$APP/venv"
fi
"$APP/venv/bin/python" -m pip install --quiet --disable-pip-version-check -r "$HERE/requirements.txt"
rm -rf "$APP/aeremote"
cp -r "$HERE/aeremote" "$APP/"
cp "$HERE/data/icon.svg" "$ICON"
cat > "$BIN" <<SH
#!/bin/sh
PYTHONPATH="$APP" exec "$APP/venv/bin/python" -m aeremote "\$@"
SH
chmod +x "$BIN"
cat > "$DESKTOP" <<D
[Desktop Entry]
Type=Application
Name=AeRemote
Comment=Control an Apple TV from this computer
Keywords=remote;tv;appletv;aeremote;
Exec=$BIN
Icon=$ID
Terminal=false
Categories=AudioVideo;Video;
StartupWMClass=$ID
D
refresh
if command -v gnome-shell >/dev/null; then
    new=no
    [ -d "$SHELL_EXT" ] || new=yes
    rm -rf "$SHELL_EXT"
    mkdir -p "$(dirname "$SHELL_EXT")"
    cp -r "$HERE/shell/$TILE" "$SHELL_EXT"
    tile on
    [ $new = no ] || echo "Log out and back in once to see the TV Remote tile in Quick Settings."
fi
"$BIN" --help >/dev/null || die "the installed command does not start."
echo "Installed. Open AeRemote from the app grid, or run: aeremote"
