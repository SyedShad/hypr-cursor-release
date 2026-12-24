#!/usr/bin/env bash
# Build the test helpers into tests/build/.
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p build
stable=$(pkg-config --variable=pkgdatadir wayland-protocols)

generate() {
  wayland-scanner client-header "$2" "build/$1.h"
  wayland-scanner private-code "$2" "build/$1.c"
}
generate xdg-shell "$stable/stable/xdg-shell/xdg-shell.xml"
generate pointer-constraints "$stable/unstable/pointer-constraints/pointer-constraints-unstable-v1.xml"
generate virtual-pointer protocols/wlr-virtual-pointer-unstable-v1.xml
generate virtual-keyboard protocols/virtual-keyboard-unstable-v1.xml

# shellcheck disable=SC2046
cc -O1 -Ibuild -o build/standin standin.c build/xdg-shell.c build/pointer-constraints.c \
  $(pkg-config --cflags --libs wayland-client wayland-cursor cairo)
# shellcheck disable=SC2046
cc -O1 -Ibuild -o build/input input.c build/virtual-pointer.c build/virtual-keyboard.c \
  $(pkg-config --cflags --libs wayland-client xkbcommon)
cc -shared -fPIC -o build/shim.so shim.c
