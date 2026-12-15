#!/system/bin/sh
# KernelSU runs this after boot, soft reboot or a supported hot install.
# Never activate out of modules_update, or under a connected DP-in session.
set -eu
umask 077
script=$(readlink -f "$0") || exit 70
MODDIR=${script%/*}
[ "$MODDIR" = /data/adb/modules/mipad_dptouch_fullsplit_local ] || exit 70
cd "$MODDIR"
export MIPAD_PLATFORM_BUSYBOX=/data/adb/ksu/bin/busybox
[ -x "$MIPAD_PLATFORM_BUSYBOX" ] || exit 70
[ "$(id -u)" = 0 ] && [ "$(id -Z)" = u:r:ksu:s0 ] || exit 70
[ "$(getenforce)" = Enforcing ] || exit 70
if [ "$(readlink /proc/self/ns/mnt)" != "$(readlink /proc/1/ns/mnt)" ]; then
 [ "${MIPAD_NS_ENTERED:-0}" = 0 ] || exit 70
 export MIPAD_NS_ENTERED=1
 exec "$MIPAD_PLATFORM_BUSYBOX" nsenter --mount=/proc/1/ns/mnt -- "$MIPAD_PLATFORM_BUSYBOX" sh -o standalone "$script" "$@"
fi
. ./profile.sh
. ./common.sh
. ./interposer.sh
. ./activation.sh
. ./auto.sh
act_module_current && [ . -ef "$MODDIR" ] || exit 1
# 契约失败时留一行可排查的记录（只读 prop/hash），再按原语义退出。
diag_fail() {
 S=/data/adb/mipad_dptouch_v102
 mkdir -p "$S" 2>/dev/null || true
 {
  echo "time=$(date)"
  echo "device=$(getprop ro.product.device) model=$(getprop ro.product.model) board=$(getprop ro.product.board) hw=$(getprop ro.hardware)"
  echo "hal=$(sha256sum /odm/bin/vendor.xiaomi.usb.dp-service 2>/dev/null | cut -d ' ' -f1)"
  echo "rc=$(sha256sum /odm/etc/init/vendor.xiaomi.usb.dp-service.rc 2>/dev/null | cut -d ' ' -f1)"
 } >> "$S/last-error.log" 2>/dev/null || true
}
# One worker per installed script inode. The status page probes this lock.
# Keep the separate activation lock free while waiting for unplug.
exec 8< ./service.sh
if ! "$MIPAD_PLATFORM_BUSYBOX" flock -n 8; then
 # A simultaneous status probe holds it only for the lifetime of its shell.
 sleep 0.2
 "$MIPAD_PLATFORM_BUSYBOX" flock -n 8 || exit 0
fi
auto_start
