# Packs the tree that packaging/build.sh prepared.
# The vendored libraries are private: other packages must not find them here.
%global __provides_exclude_from ^/usr/lib/aeremote/.*$
%global debug_package %{nil}
%global __os_install_post %{nil}

Name:     aeremote
Version:  %{app_version}
Release:  1%{?dist}
Summary:  Apple TV remote for the Linux desktop
License:  GPL-3.0-or-later AND MIT AND BSD-3-Clause AND LGPL-2.1-or-later AND (Apache-2.0 OR BSD-3-Clause)
URL:      https://github.com/crgklr/aeremote
Requires: python(abi) = %{python_abi}
Requires: python3-gobject
# The cairo typelib, which GTK needs and python3-gobject does not bring.
Requires: gobject-introspection
Requires: gtk4
Requires: libadwaita >= 1.6
Requires: hicolor-icon-theme
Requires: %{distro_python}
Recommends: pulseaudio-libs

%description
AeRemote controls an Apple TV on your network with the touchpad, the mouse or
the keyboard. It shows what is playing, types into the TV's text fields and
opens its apps. On GNOME it adds a tile to Quick Settings.

AeRemote is not affiliated with or endorsed by Apple.

%install
cp -a %{tree}/. %{buildroot}/

%files
%license /usr/share/licenses/aeremote
/usr/bin/aeremote
/usr/lib/aeremote
/usr/share/applications/io.github.crgklr.aeremote.desktop
/usr/share/icons/hicolor/scalable/apps/io.github.crgklr.aeremote.svg
/usr/share/metainfo/io.github.crgklr.aeremote.metainfo.xml
%dir /usr/share/gnome-shell
%dir /usr/share/gnome-shell/extensions
/usr/share/gnome-shell/extensions/aeremote@crgklr.github.io
