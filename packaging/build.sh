#!/bin/bash
# Runs inside the container that scripts/package.sh starts.
set -euo pipefail

TARGET=$1
VERSION=$(cat /src/VERSION)
ID=io.github.aersuite.aeremote
TILE=aeremote@aersuite.github.io
TREE=/tmp/tree
APP=$TREE/usr/lib/aeremote

# What the app needs from the distro. DISTRO_PYTHON is what pyatv needs beyond
# the vendored packages; check_vendor.py fails if the two together fall short.
case $TARGET in
    fedora44)
        DOCS=$TREE/usr/share/licenses/aeremote
        DISTRO_PYTHON="python3-aiohttp python3-cffi python3-cryptography python3-ifaddr python3-pydantic python3-requests python3-six python3-tabulate"
        dnf -y -q install python3-pip python3-packaging rpm-build appstream desktop-file-utils $DISTRO_PYTHON
        ;;
    debian13|ubuntu26.04)
        DOCS=$TREE/usr/share/doc/aeremote
        DISTRO_PYTHON="python3-aiohttp python3-ifaddr python3-pydantic python3-requests python3-six python3-tabulate"
        [ $TARGET = debian13 ] && DISTRO_PYTHON+=" python3-pycparser" || DISTRO_PYTHON+=" python3-cffi python3-cryptography"
        export DEBIAN_FRONTEND=noninteractive
        apt-get -qq update
        apt-get -qq install -y --no-install-recommends python3-pip python3-packaging binutils appstream desktop-file-utils $DISTRO_PYTHON >/dev/null
        ;;
esac

# The app and its vendored packages, with bytecode for this distro's Python.
mkdir -p "$APP/vendor" "$DOCS"
cp -r /src/aeremote "$APP/"
find "$APP/aeremote" -name __pycache__ -prune -exec rm -rf {} +
lists=(-r /src/packaging/vendor.txt)
[ ! -f "/src/packaging/vendor-$TARGET.txt" ] || lists+=(-r "/src/packaging/vendor-$TARGET.txt")
python3 -m pip install -q --root-user-action=ignore --disable-pip-version-check --no-cache-dir --no-compile \
    --no-deps --only-binary :all: --require-hashes --target "$APP/vendor" "${lists[@]}"
rm -rf "$APP/vendor/bin"  # pyatv's command-line tools
python3 /src/packaging/check_vendor.py "$APP/vendor" "$DOCS/third-party"
python3 -m compileall -q --invalidation-mode unchecked-hash -s "$TREE" -p / "$APP"

install -Dm755 /src/packaging/aeremote "$TREE/usr/bin/aeremote"
install -Dm644 /src/data/icon.svg "$TREE/usr/share/icons/hicolor/scalable/apps/$ID.svg"
install -Dm644 "/src/data/$ID.desktop" "$TREE/usr/share/applications/$ID.desktop"
install -Dm644 "/src/data/$ID.metainfo.xml" "$TREE/usr/share/metainfo/$ID.metainfo.xml"
mkdir -p "$TREE/usr/share/gnome-shell/extensions"
cp -r "/src/shell/$TILE" "$TREE/usr/share/gnome-shell/extensions/"
chmod -R u=rwX,go=rX "$TREE"
desktop-file-validate "$TREE/usr/share/applications/$ID.desktop"
appstreamcli validate --no-net "$TREE/usr/share/metainfo/$ID.metainfo.xml"

abi=$(python3 -c 'import sys; print("%d.%d" % sys.version_info[:2])')
if [ "$TARGET" = fedora44 ]; then
    install -Dm644 /src/LICENSE "$DOCS/LICENSE"

    rpmbuild -bb --quiet --define "_topdir /tmp/rpm" --define "tree $TREE" --define "app_version $VERSION" \
        --define "python_abi $abi" --define "distro_python $DISTRO_PYTHON" /src/packaging/aeremote.spec
    cp /tmp/rpm/RPMS/x86_64/*.rpm /out/
else
    cp /src/packaging/copyright "$DOCS/copyright"
    next=${abi%.*}.$((${abi#*.} + 1))
    mkdir -p "$TREE/DEBIAN"
    cat > "$TREE/DEBIAN/control" <<CONTROL
Package: aeremote
Version: $VERSION-1~$TARGET
Architecture: amd64
Maintainer: Aer Suite <noreply@aersuite.github.io>
Installed-Size: $(du -sk "$TREE/usr" | cut -f1)
Section: video
Priority: optional
Homepage: https://github.com/aersuite/aeremote
Depends: python3 (>= $abi), python3 (<< $next), libc6, libstdc++6, python3-gi, gir1.2-gtk-4.0, gir1.2-adw-1 (>= 1.6), $(echo $DISTRO_PYTHON | sed 's/ /, /g')
Recommends: libpulse0
Description: Apple TV remote for the Linux desktop
 AeRemote controls an Apple TV on your network with the touchpad, the mouse or
 the keyboard. It shows what is playing, types into the TV's text fields and
 opens its apps. On GNOME it adds a tile to Quick Settings.
 .
 AeRemote is not affiliated with or endorsed by Apple.
CONTROL
    (cd "$TREE" && find usr -type f -print0 | sort -z | xargs -0 md5sum) > "$TREE/DEBIAN/md5sums"
    dpkg-deb --root-owner-group -Zxz --build "$TREE" "/out/aeremote_$VERSION-1~${TARGET}_amd64.deb"
fi
ls -l /out
