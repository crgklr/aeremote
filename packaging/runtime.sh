#!/bin/bash
# Gathers Python, GTK 4, libadwaita and all they need from Debian 13 into one
# folder that runs on other distros. Called by build.sh:
#
#   runtime.sh RUNTIME_DIR SHARE_DIR LICENSE_DIR PYTHON_PACKAGE...
set -euo pipefail

RUNTIME=$1 SHARE=$2 LICENSES=$3
shift 3
SYSTEM=/usr/lib/x86_64-linux-gnu
apt-get -qq install -y --no-install-recommends python3 python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 \
    gsettings-desktop-schemas dconf-gsettings-backend librsvg2-common "$@" >/dev/null

mkdir -p "$RUNTIME"/{bin,lib/fallback,lib/python3,lib/gio/modules} "$SHARE/glib-2.0" "$LICENSES"
python=$(basename "$(readlink -f /usr/bin/python3)")
cp "/usr/bin/$python" "$RUNTIME/bin/python3"
cp -rL "/usr/lib/$python" "$RUNTIME/lib/"
cp -r /usr/lib/python3/dist-packages "$RUNTIME/lib/python3/"
cp /src/packaging/sitecustomize.py "$RUNTIME/lib/$python/"
cp -r $SYSTEM/girepository-1.0 "$RUNTIME/lib/"
cp -r /usr/share/glib-2.0/schemas "$SHARE/glib-2.0/"
cp $SYSTEM/gio/modules/libdconfsettings.so "$RUNTIME/lib/gio/modules/"
# Draws SVG icons. The list normally holds full paths; a bare name is looked up like any library.
loaders=$SYSTEM/gdk-pixbuf-2.0/2.10.0/loaders
cp $loaders/libpixbufloader_svg.so "$RUNTIME/lib/"
$SYSTEM/gdk-pixbuf-2.0/gdk-pixbuf-query-loaders $loaders/libpixbufloader_svg.so |
    sed "s|$loaders/||; /^#/d" > "$RUNTIME/lib/loaders.cache"

# Every library those load, except glibc, which has to be the computer's own.
mapfile -t libraries < <(
    { find "$RUNTIME" -type f \( -name '*.so' -o -name '*.so.*' -o -name python3 \)
      ls $SYSTEM/libadwaita-1.so.0 $SYSTEM/libgtk-4.so.1; } | xargs ldd | awk '$2 == "=>" && $3 ~ "^/" {print $3}' | sort -u
    echo $SYSTEM/libadwaita-1.so.0)
used=()
for library in "${libraries[@]}"; do
    owner=$(dpkg -S "$(realpath "$library")" | cut -d: -f1)
    [ "$owner" != libc6 ] || continue
    used+=("$owner")
    case $(basename "$library") in
        # The computer's graphics and sound drivers load these too, and may need newer
        # ones than Debian 13's, so ours are used only where it has none.
        libstdc++.*|libgcc_s.*|libz.*|libzstd.*|liblzma.*|libexpat.*|libffi.*|libX*|libxcb*|libbsd.*|libmd.*|libdrm*|libsystemd.*|libcap.*|libwayland-*|libvulkan.*)
            cp -L "$library" "$RUNTIME/lib/fallback/" ;;
        *)  cp -L "$library" "$RUNTIME/lib/" ;;
    esac
done
# The old-style RPATH on the program itself also covers every library it loads.
patchelf --force-rpath --set-rpath \
    "\$ORIGIN/../lib:/usr/lib64:$SYSTEM:/usr/lib:\$ORIGIN/../lib/fallback" "$RUNTIME/bin/python3"

# License texts. Python modules and data files count by the package they came from.
{ printf '%s\n' "${used[@]}"
  { find /usr/lib/python3/dist-packages "/usr/lib/$python" $SYSTEM/girepository-1.0 /usr/share/glib-2.0/schemas \
        -type f -not -name '*.pyc' -not -name gschemas.compiled
    ls "/usr/bin/$python" $SYSTEM/gio/modules/libdconfsettings.so $loaders/libpixbufloader_svg.so
  } | xargs realpath | xargs dpkg -S | sed 's/: .*//; s/:.*//'; } | sort -u > /tmp/packages
{ echo "AeRemote ships files from these Debian 13 packages in lib/aeremote/runtime, unmodified"
  echo "except for the library search path in bin/python3. Each one's license is in the folder"
  echo "beside this file, and its source code is at the address shown."
  echo
  xargs dpkg-query -W -f '${Package} ${Version}: https://snapshot.debian.org/package/${source:Package}/${source:Version}/\n' < /tmp/packages
} > "$LICENSES/PACKAGES.txt"
while read -r package; do
    install -Dm644 "/usr/share/doc/$package/copyright" "$LICENSES/$package/copyright"
done < /tmp/packages
cp -rL /usr/share/common-licenses "$LICENSES/"
