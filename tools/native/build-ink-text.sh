#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/../.."
mkdir -p build/native
clang -arch arm64 -arch x86_64 -mmacosx-version-min=13.0 -fobjc-arc -Wall -Wextra -O2 \
    -framework Foundation -framework CoreGraphics -framework Vision \
    tools/native/ink-text.m -o build/native/ink-text
build/native/ink-text selftest
