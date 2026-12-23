#!/bin/bash
# Builds the package for one distro in a podman container of that distro, or
# the downloads that run on any recent distro (in a Debian 13 container):
#
#   scripts/package.sh fedora44      dist/aeremote-<version>-1.fc44.x86_64.rpm
#   scripts/package.sh debian13      dist/aeremote_<version>-1~debian13_amd64.deb
#   scripts/package.sh ubuntu26.04   dist/aeremote_<version>-1~ubuntu26.04_amd64.deb
#   scripts/package.sh portable      dist/AeRemote-<version>-x86_64.AppImage and .AppImage.zsync
#                                    dist/aeremote-<version>-x86_64.tar.gz
#
# The version comes from VERSION. Nothing is installed on this computer.
set -euo pipefail

ROOT=$(cd "$(dirname "$0")/.." && pwd)
case "${1:-}" in
    fedora44) image=registry.fedoraproject.org/fedora:44 ;;
    debian13|portable) image=docker.io/library/debian:trixie ;;
    ubuntu26.04) image=docker.io/library/ubuntu:26.04 ;;
    *) sed -n '2,11p' "$0" | sed 's/^# \{0,1\}//'; exit 2 ;;
esac
mkdir -p "$ROOT/dist"
# SELinux labels are left alone rather than rewritten on the source tree.
exec podman run --rm --security-opt label=disable \
    -v "$ROOT:/src:ro" -v "$ROOT/dist:/out" "$image" bash /src/packaging/build.sh "$1"
