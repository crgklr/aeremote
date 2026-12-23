#!/bin/bash
# Runs inside the container that scripts/package.sh starts.
set -euo pipefail

TARGET=$1
VERSION=$(cat /src/VERSION)
ID=io.github.crgklr.aeremote
TILE=aeremote@crgklr.github.io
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
    debian13|ubuntu26.04|portable)
        DOCS=$TREE/usr/share/doc/aeremote
        DISTRO_PYTHON="python3-aiohttp python3-ifaddr python3-pydantic python3-requests python3-six python3-tabulate"
        [ $TARGET = ubuntu26.04 ] && DISTRO_PYTHON+=" python3-cffi python3-cryptography" || DISTRO_PYTHON+=" python3-pycparser"
        export DEBIAN_FRONTEND=noninteractive
        apt-get -qq update
        if [ $TARGET = portable ]; then  # before the build tools, so none of them end up in it
            apt-get -qq install -y --no-install-recommends patchelf file curl ca-certificates >/dev/null
            bash /src/packaging/runtime.sh "$APP/runtime" "$TREE/usr/share" "$DOCS/third-party/runtime" $DISTRO_PYTHON
        fi
        apt-get -qq install -y --no-install-recommends python3-pip python3-packaging binutils appstream desktop-file-utils $DISTRO_PYTHON >/dev/null
        ;;
esac

# The app and its vendored packages, with bytecode for this distro's Python.
mkdir -p "$APP/vendor" "$DOCS"
cp -r /src/aeremote "$APP/"
find "$APP/aeremote" -name __pycache__ -prune -exec rm -rf {} +
lists=(-r /src/packaging/vendor.txt)
[[ $TARGET != debian13 && $TARGET != portable ]] || lists+=(-r /src/packaging/vendor-debian13.txt)
python3 -m pip install -q --root-user-action=ignore --disable-pip-version-check --no-cache-dir --no-compile \
    --no-deps --only-binary :all: --require-hashes --target "$APP/vendor" "${lists[@]}"
rm -rf "$APP/vendor/bin"  # pyatv's command-line tools
python3 /src/packaging/check_vendor.py "$APP/vendor" "$DOCS/third-party"
install -Dm644 /src/data/icons/CREDITS.txt "$DOCS/third-party/icon.txt"
python3 -m compileall -q --invalidation-mode unchecked-hash -s "$TREE" -p / "$APP"

launcher=aeremote
[ $TARGET != portable ] || launcher=aeremote-portable
install -Dm755 /src/packaging/$launcher "$TREE/usr/bin/aeremote"
mkdir -p "$TREE/usr/share/icons"
cp -r /src/data/icons/hicolor "$TREE/usr/share/icons/"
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
elif [ "$TARGET" = portable ]; then
    install -Dm644 /src/LICENSE "$DOCS/LICENSE"
    fetch() {  # URL, SHA-256, file
        curl -fsSL -o "$3" "$1"
        echo "$2  $3" | sha256sum -c --quiet
    }
    # appimagetool packs the AppImage; the runtime is the part of it that starts it.
    appimage=https://github.com/AppImage
    fetch $appimage/appimagetool/releases/download/1.9.1/appimagetool-x86_64.AppImage \
        ed4ce84f0d9caff66f50bcca6ff6f35aae54ce8135408b3fa33abfc3cb384eb0 /tmp/appimagetool
    fetch $appimage/type2-runtime/releases/download/20251108/runtime-x86_64 \
        2fca8b443c92510f1483a883f60061ad09b46b978b2631c807cd873a47ec260d /tmp/appimage-runtime
    chmod +x /tmp/appimagetool

    echo "Newest glibc symbol used:" "$(find "$APP" -type f \( -name '*.so*' -o -name python3 \) -exec objdump -T {} + |
        grep -o 'GLIBC_2[.0-9]*' | sort -Vu | tail -1)"

    # The .tar.gz: the same files, with the installer and the README on top.
    name=aeremote-$VERSION-x86_64
    cp -a "$TREE/usr" "/tmp/$name"
    cp /src/install.sh /src/README.md /src/LICENSE "/tmp/$name/"
    tar -C /tmp --owner=0 --group=0 --sort=name -czf "/out/$name.tar.gz" "$name"

    mkdir "$DOCS/third-party/appimage-runtime"
    fetch https://raw.githubusercontent.com/AppImage/type2-runtime/20251108/LICENSE \
        aa154fc9070614bbe7921f89db11efd1dba7a1f3a41685958110e2230f9c0ca1 "$DOCS/third-party/appimage-runtime/LICENSE"
    ln -s usr/bin/aeremote "$TREE/AppRun"
    cp "/src/data/$ID.desktop" "$TREE/"
    cp "/src/data/icons/hicolor/256x256/apps/$ID.png" "$TREE/"
    # The update information lets AppImage updaters fetch new versions from
    # GitHub's releases; they compare against the .zsync file written beside it.
    cd /out
    ARCH=x86_64 APPIMAGE_EXTRACT_AND_RUN=1 /tmp/appimagetool --no-appstream --runtime-file /tmp/appimage-runtime \
        -u "gh-releases-zsync|crgklr|aeremote|latest|AeRemote-*-x86_64.AppImage.zsync" \
        "$TREE" "AeRemote-$VERSION-x86_64.AppImage"
else
    cp /src/packaging/copyright "$DOCS/copyright"
    next=${abi%.*}.$((${abi#*.} + 1))
    mkdir -p "$TREE/DEBIAN"
    cat > "$TREE/DEBIAN/control" <<CONTROL
Package: aeremote
Version: $VERSION-1~$TARGET
Architecture: amd64
Maintainer: Aer Suite <crgklr@users.noreply.github.com>
Installed-Size: $(du -sk "$TREE/usr" | cut -f1)
Section: video
Priority: optional
Homepage: https://github.com/crgklr/aeremote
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
