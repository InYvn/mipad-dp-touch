#!/bin/sh
# Build the DP HAL interposer DSO (arm64 Android) with the NDK.
#   ANDROID_NDK_HOME=~/android-ndk-r27c ./build_android.sh
set -e
HERE=$(cd "$(dirname "$0")" && pwd)
NDK=${ANDROID_NDK_HOME:-$HOME/android-ndk-r27c}
CC="$NDK/toolchains/llvm/prebuilt/darwin-x86_64/bin/aarch64-linux-android26-clang"
[ -x "$CC" ] || { echo "找不到 NDK clang: $CC"; exit 1; }
OUT=${1:-$HERE/build}
mkdir -p "$OUT"
"$CC" -shared -fPIC -O2 -Wall -DMIPAD_PEN_SPLIT \
  -o "$OUT/fullsplit-pen-split.so" "$HERE/fullsplit-interposer-v4.c" -llog
echo "built: $OUT/fullsplit-pen-split.so"
"$CC" -shared -fPIC -O2 -Wall -DMIPAD_PEN_SPLIT -DMIPAD_INK_GUARD \
  -o "$OUT/fullsplit-pen-guard.so" "$HERE/fullsplit-interposer-v4.c" -llog
echo "built: $OUT/fullsplit-pen-guard.so"
