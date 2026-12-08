#!/usr/bin/env bash
set -euo pipefail
root=$(cd "$(dirname "$0")/../.." && pwd)
out="$root/.verification/active-list-comparison/builds"
pin=cd65734cccdf2c60b2e446b0e6416400e697755d
mkdir -p "$out"
fetch_protocol() {
    local name=$1 hash=$2
    if [[ ! -s "$out/$name.xml" ]]; then
        curl -fLsS --max-time 30 \
            "https://raw.githubusercontent.com/KDE/plasma-wayland-protocols/$pin/src/protocols/$name.xml" \
            -o "$out/$name.xml"
    fi
    printf '%s  %s\n' "$hash" "$out/$name.xml" | sha256sum --check --status
    wayland-scanner client-header "$out/$name.xml" "$out/$name.h"
    wayland-scanner private-code "$out/$name.xml" "$out/$name.c"
}
fetch_protocol zkde-screencast-unstable-v1 0d9202011a47bb79e356774229a3ad64dca7c5d527e25a8cfc70a5fa6ba4dc20
fetch_protocol fake-input 89f4ada4a1f09168a4528f47c0495e3f89dc2a25e8b23f4539ed3f5110eff708
cc -O2 -I "$out" -o "$out/kde-window" "$root/experiments/live-docker/kde_benchmark_window.c" \
    "$out/zkde-screencast-unstable-v1.c" "$out/fake-input.c" $(pkg-config --cflags --libs wayland-client)
