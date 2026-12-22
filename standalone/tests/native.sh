#!/bin/bash
# The fixture supplies a fake picker and pixel buffers. No real screen input.
set -euo pipefail
cd "$(dirname "$0")/../.."
dir=$(mktemp -d)
trap 'rm -f "$dir/host" "$dir/window"; rmdir "$dir"' EXIT
flags=(-Wall -Wextra -Werror -fobjc-arc -mmacosx-version-min=15.2 -O2
       -framework AppKit -framework Foundation -framework CoreGraphics
       -framework QuartzCore -framework ScreenCaptureKit -framework CoreMedia
       -framework CoreVideo -framework VideoToolbox)
clang "${flags[@]}" tools/native/test-window-feed.m -o "$dir/host"
"$dir/host"
clang "${flags[@]}" -DDPT_WINDOW_ONLY=1 tools/native/test-window-feed.m -o "$dir/window"
"$dir/window"
