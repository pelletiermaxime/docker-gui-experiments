#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p build
export BLOOD_CC="$PWD/blood-clang"
if ! printf '#include <webgpu/webgpu.h>\n#include <webgpu/wgpu.h>\n' | clang -E -x c - >/dev/null; then
    echo "Install wgpu-native v29 with its development headers." >&2
    exit 1
fi
case ${1:-dynamic} in
    dynamic) out=build/blood ;;
    static)
        # Give Blood a distinct compiler path for its link cache. Only wgpu
        # changes linkage. Keep the archive outside Blood's source scan.
        archive=${WGPU_ARCHIVE:-$(clang -print-file-name=libwgpu_native.a)}
        [[ -f $archive ]] || { echo "Set WGPU_ARCHIVE to libwgpu_native.a" >&2; exit 1; }
        mkdir -p .blood/wgpu-static
        ln -sfn "$(realpath "$archive")" .blood/wgpu-static/libwgpu_native.a
        export BLOOD_CC="$PWD/.blood/clang-static"
        cmp -s blood-clang "$BLOOD_CC" || cp blood-clang "$BLOOD_CC"
        out=build/blood-static ;;
    *) echo "Usage: ./build.sh [dynamic|static]" >&2; exit 1 ;;
esac
blood build -o "$out"
if readelf -d "$out" | grep -F 'libwgpu_native.so' >/dev/null; then
    mode=dynamic
else
    mode=static
fi
[[ $mode == "${1:-dynamic}" ]] || { echo "Unexpected wgpu linkage: $mode" >&2; exit 1; }
