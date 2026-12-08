#!/usr/bin/env bash
set -euo pipefail
root=$(cd "$(dirname "$0")/../.." && pwd)
out="$root/.verification/active-list-comparison/builds"
src="$out/slint-hover-src"
cache=${CARGO_HOME:-$HOME/.cargo}
shopt -s nullglob
compilers=("$cache"/registry/src/*/i-slint-compiler-1.18.1)
if [[ ${#compilers[@]} != 1 ]]; then
    echo 'Build the pinned Slint renderer app first so the locked compiler source is available.' >&2
    exit 1
fi
if [[ ! -d "$src" ]]; then
    mkdir -p "$src/app/src"
    cp -a "${compilers[0]}" "$src/compiler"
    cp "$root/experiments/live-docker/slint-renderers/"{Cargo.toml,Cargo.lock} "$src/app/"
    cp "$root/experiments/live-docker/slint-renderers/src/main.rs" "$src/app/src/"
    patch -d "$src" -p1 --batch --fuzz=0 < "$root/experiments/live-docker/slint-hover.patch"
else
    patch -d "$src" -p1 --batch --fuzz=0 --dry-run --reverse --quiet < "$root/experiments/live-docker/slint-hover.patch"
fi
CARGO_TARGET_DIR="$out/slint-target" SLINT_STYLE=fluent \
    cargo build --offline --release --locked -j 4 --no-default-features --features software,femtovg-wgpu \
    --manifest-path "$src/app/Cargo.toml"
