#!/bin/bash
# Build the local worker for the tablet module. The Mac contains no Android payload.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
top="$(cd "$here/../.." && pwd)"
resources="${1:?请指定组件构建目录}"
mkdir -p "$resources" "$top/build"
resources="$(cd "$resources" && pwd)"
work="$(mktemp -d "$top/build/mic-helpers.XXXXXXXX")"
mkdir -p "$work/dex" "$work/tests"
ndk="${ANDROID_NDK_HOME:-$HOME/android-ndk-r27c}"
src="$top/tablet/microphone"
jbin="${JAVA_HOME:+$JAVA_HOME/bin/}"
cc="$ndk/toolchains/llvm/prebuilt/darwin-x86_64/bin/aarch64-linux-android34-clang"
"${jbin}javac" -g:none --release 11 -Xlint:all -Werror -d "$work/dex" \
    "$src/SessionPolicy.java" "$src/MicSession.java"
"${jbin}javac" --release 11 -Xlint:all -Werror -d "$work/tests" \
    -cp "$work/dex" "$src/PolicyTest.java"
"${jbin}java" -cp "$work/tests:$work/dex" PolicyTest
if [[ -n "${R8_JAR:-}" ]]; then
    d8=("${jbin}java" -Xmx256m -cp "$R8_JAR" com.android.tools.r8.D8)
else
    d8=("${D8:-d8}")
fi
"${d8[@]}" --release --min-api 34 --output "$resources" "$work/dex/"*.class
"$cc" -fPIC -shared -fvisibility=hidden -std=c17 -O2 -Wall -Wextra -Werror \
    -Wl,-z,max-page-size=16384 "$src/mic-source.c" -laaudio -o "$resources/libmic-source.so"
