#!/bin/bash
# Runs a command inside a private, invisible Wayland session.
exec dbus-run-session -- bash -c '
  mutter --headless --wayland --no-x11 --wayland-display aeremote-test --virtual-monitor 1300x950 >/dev/null 2>&1 &
  shell=$!
  for _ in $(seq 50); do [ -S "$XDG_RUNTIME_DIR/aeremote-test" ] && break; sleep 0.1; done
  WAYLAND_DISPLAY=aeremote-test GSETTINGS_BACKEND=memory GTK_A11Y=none GDK_DEBUG=no-portals "$@"
  code=$?
  kill $shell
  exit $code' _ "$@"
