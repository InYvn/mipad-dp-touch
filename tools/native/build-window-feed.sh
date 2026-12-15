#!/bin/bash
# Compile the optional display relay. The fixture never opens a system picker.
set -euo pipefail
cd "$(dirname "$0")/../.."
mkdir -p build/native
flags=(
    -fobjc-arc -mmacosx-version-min=15.2 -Wall -Wextra -O2
    -framework AppKit -framework Foundation -framework CoreGraphics
    -framework QuartzCore -framework ScreenCaptureKit -framework CoreMedia
    -framework CoreVideo -framework VideoToolbox
)
library=libDPTWindowFeed.dylib
clang "${flags[@]}" -arch arm64 -arch x86_64 -dynamiclib -install_name "@rpath/$library" \
    tools/native/window-feed.m -o "build/native/$library"
clang "${flags[@]}" tools/native/test-window-feed.m -o build/native/test-window-feed
build/native/test-window-feed
