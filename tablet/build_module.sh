#!/bin/sh
# Build the current dual-interface module. The separate package_module.py
# recreates only the archived 2.2.1 package.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
BASE=${1:-"$HERE/dist/mipad-dp-touch-module-v2.2.5.zip"}
OUT=${2:-"$HERE/dist"}
if [ "$#" -gt 2 ] || [ ! -f "$BASE" ]; then
    echo "用法  $0 <原版 2.2.5 模块 ZIP> [输出目录]" >&2
    echo "需要已校验的兼容模式文件，详见 tablet/README.md" >&2
    exit 2
fi
"$HERE/native/build_android.sh" "$HERE/native/build"
bash "$HERE/microphone/build.sh" "$HERE/native/build"
exec python3 "$HERE/package_pen_split.py" --base "$BASE" \
    --dso "$HERE/native/build/fullsplit-pen-split.so" --output-dir "$OUT"
