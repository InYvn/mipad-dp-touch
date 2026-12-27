#!/system/bin/sh
# The manager's generic action only reports status. Mode changes are explicit.
set -u
umask 077
MODDIR=${0%/*}
export MIPAD_PLATFORM_BUSYBOX=/data/adb/ksu/bin/busybox
[ -x "$MIPAD_PLATFORM_BUSYBOX" ] || exit 70
[ "$(id -u)" = 0 ] && [ "$(id -Z)" = u:r:ksu:s0 ] || exit 70
if [ "$(readlink /proc/self/ns/mnt)" != "$(readlink /proc/1/ns/mnt)" ]; then
 [ "${MIPAD_NS_ENTERED:-0}" = 0 ] || exit 70
 export MIPAD_NS_ENTERED=1
 exec "$MIPAD_PLATFORM_BUSYBOX" nsenter --mount=/proc/1/ns/mnt -- "$MIPAD_PLATFORM_BUSYBOX" sh -o standalone "$0" "$@"
fi
. "$MODDIR/profile.sh"
. "$MODDIR/common.sh"
. "$MODDIR/interposer.sh"
. "$MODDIR/activation.sh"

case "${1:-status}" in
 status) act_status;;
 touch|pen|compat|mic-on|mic-off|split|ink|mic|inkmic) with_activation_lock act_select "$1";;
 *) exit 64;;
esac
