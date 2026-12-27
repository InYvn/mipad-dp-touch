#!/bin/bash
# Linked into Mipad DP Touch. Tests use generated signals and fake USB only.
set -euo pipefail
cd "$(dirname "$0")"
out="$PWD/../build/native"
mkdir -p "$out"
tmp="$(mktemp -d "$PWD/../build/sound-tests.XXXXXXXX")"
flags=(-O2 -Wall -Wextra -Werror -fobjc-arc -mmacosx-version-min=14.4 -I.
       -framework Foundation -framework CoreGraphics -framework CoreAudio -framework AppKit
       -framework AudioToolbox -framework AVFoundation -framework IOKit)
common=(Devices.m Routes.m Preview.m)
lib=libDPTSound.dylib
clang "${flags[@]}" -dynamiclib -install_name "@rpath/$lib" "${common[@]}" \
    Session.m mic/Control.m mic/Bridge.m mic/Input.m Host.m -o "$out/$lib"
# The app routes output and observes USB demand. Keep the experimental
# independent microphone path and its permissions out of the shipped host.
symbols="$(nm -g "$out/$lib")"
if grep -Eq '_(measureSpeakers|measurementInputs|validMeasurementInput|playAlignmentSignals|makeProbes|compareProbes|AudioUnitRender|OBJC_CLASS_\$_AVCaptureDevice)$' <<<"$symbols"; then
    echo "Unexpected measurement or capture entry point in $lib" >&2
    exit 1
fi
clang "${flags[@]}" "${common[@]}" Session.m tests/output.m -o "$tmp/check"
"$tmp/check" --samples
clang "${flags[@]}" Session.m tests/session.m -o "$tmp/session"
"$tmp/session"
clang "${flags[@]}" tests/host.m -o "$tmp/host"
"$tmp/host"
clang "${flags[@]}" -DDPT_TEST_ALIGNMENT mic/Input.m tests/input.m -o "$tmp/input"
"$tmp/input"
clang "${flags[@]}" -DDPT_TEST_ALIGNMENT Alignment.c tests/measure.m -o "$tmp/measure"
"$tmp/measure"
clang "${flags[@]}" mic/Control.m mic/Bridge.m mic/test.m -o "$tmp/control"
"$tmp/control"
clang "${flags[@]}" mic/Control.m tests/control.m -o "$tmp/connect"
"$tmp/connect"
clang -O3 -Wall -Wextra -Werror -I. Alignment.c tests/alignment.c -o "$tmp/alignment"
"$tmp/alignment"
clang -O2 -Wall -Wextra -Werror -I. tests/demand.c -o "$tmp/demand"
"$tmp/demand"
mode="${DPT_USB_MIC:-auto}"
if [[ "$mode" == "1" ]] || { [[ "$mode" == "auto" ]] &&
    [[ -d "${ANDROID_NDK_HOME:-$HOME/android-ndk-r27c}" ]] &&
    { [[ -n "${R8_JAR:-}" ]] || command -v "${D8:-d8}" >/dev/null; }; }; then
    bash mic/build.sh "$tmp/payload"
    mkdir -p "$out/sound"
    cp "$tmp/payload/"{classes.dex,mic-source.bin} "$out/sound/"
else
    echo "未构建平板麦克风组件。需要本机 JDK、NDK 和 D8，可指定 DPT_USB_MIC=1 严格检查。"
fi
