#!/system/bin/sh
set -eu
MODDIR=${0%/*}
export MIPAD_PLATFORM_BUSYBOX=/data/adb/ksu/bin/busybox
[ -x "$MIPAD_PLATFORM_BUSYBOX" ] || exit 70
[ "$(id -Z)" = u:r:ksu:s0 ] || exit 70
if [ "$(readlink /proc/self/ns/mnt)" != "$(readlink /proc/1/ns/mnt)" ]; then
 [ "${MIPAD_NS_ENTERED:-0}" = 0 ] || exit 70
 export MIPAD_NS_ENTERED=1
 exec "$MIPAD_PLATFORM_BUSYBOX" nsenter --mount=/proc/1/ns/mnt -- "$MIPAD_PLATFORM_BUSYBOX" sh -o standalone "$0" "$@"
fi
. "$MODDIR/common.sh"
. "$MODDIR/interposer.sh"
. "$MODDIR/activation.sh"

remove_overlays() {
 local hal dso
 global_check && act_disconnected || {
  fail '未确认 USB 已断开；不改动运行时。兼容模式请从模块页面切换。'; return 1;
 }
 hal=$(act_mount_root "$HAL") && dso=$(act_mount_root "$DSO_TARGET") || {
  fail '覆盖归属不明，保留现场'; return 1;
 }
 # Detach the patched executable first. If the library is busy, detach only
 # the same verified bind, while still unplugged. Existing mappings keep
 # their inode; future opens see the stock pair.
 if [ -n "$hal" ]; then umount "$HAL" || return 1; fi
 if [ -n "$dso" ] && ! umount "$DSO_TARGET"; then
  if ! { act_disconnected &&
         [ "$(act_mount_root "$HAL" && printf .)" = . ] &&
         [ "$(act_mount_root "$DSO_TARGET")" = "$dso" ] &&
         umount -l "$DSO_TARGET"; }; then
   # If this was an owned pair and the library is still in place, restore
   # the executable rather than leave a mismatched pair after uninstall.
   if [ -n "$hal" ] && act_disconnected &&
      [ "$(act_mount_root "$HAL" && printf .)" = . ] &&
      [ "$(act_mount_root "$DSO_TARGET")" = "$dso" ] &&
      mount --bind "$hal" "$HAL" && [ "$(act_mount_root "$HAL")" = "$hal" ]; then
    fail '撤除库失败，已恢复原挂载组合；保留恢复记录。'; return 1
   fi
   fail '撤除库失败，无法确认恢复；保留恢复记录。'; return 1
  fi
 fi
 [ "$(act_mount_root "$HAL" && printf .)" = . ] &&
 [ "$(act_mount_root "$DSO_TARGET" && printf .)" = . ] &&
 run_locked restore-none || return 1
 rm -f "$STATE/pen-mode" "$STATE/off"
}
with_activation_lock remove_overlays
