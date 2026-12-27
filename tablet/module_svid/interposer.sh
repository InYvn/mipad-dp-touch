#!/system/bin/sh
# interposer：patched HAL + DSO 的布置与核对，被 service.sh / action.sh source。
# 约定：调用方已进入 init mount namespace，已 source profile.sh，$MODDIR 已设置。
HAL=/odm/bin/vendor.xiaomi.usb.dp-service
DSO_TARGET=/odm/lib64/libanc_supermoon.so
LIBDIR=/mnt/vendor/mipad_lib
PATCH="$MODDIR/bin/hal-patch"
DSO="$MODDIR/lib/fullsplit-v4.so"

_i_selected_dso() {
 if pen_split_profile_check; then
  case "$(cat "$STATE/pen-mode" 2>/dev/null)" in
   split) printf '%s\n' "$MODDIR/lib/fullsplit-pen-split.so"; return;;
   ink) printf '%s\n' "$MODDIR/lib/fullsplit-pen-guard.so"; return;;
   mic|inkmic) act_dso "$(cat "$STATE/pen-mode")"; return;;
  esac
 fi
 printf '%s\n' "$DSO"
}

_i_say() { echo "interposer: $*"; }
_i_ident() { stat -c '%d:%i' "$1" 2>/dev/null; }
_i_mounted() { grep -q " $1 " /proc/self/mountinfo 2>/dev/null; }
_i_sha() { sha256sum "$1" 2>/dev/null | cut -d' ' -f1; }
# 同一个文件：先比 inode；tmpfs 重建过时 inode 会变，再比内容。
_i_ours() {
 [ -f "$1" ] && [ -f "$2" ] || return 1
 [ "$(_i_ident "$1")" = "$(_i_ident "$2")" ] && return 0
 [ -n "$(_i_sha "$1")" ] && [ "$(_i_sha "$1")" = "$(_i_sha "$2")" ]
}

# 有进程映射的 inode 是否就是“当前目标 inode”（= 原厂库）。
# 映射旧 DSO 的孤儿 inode 不算：重新 bind 不影响已运行进程。
_i_maps_original() {
 local ino
 ino=$(stat -c %i "$DSO_TARGET" 2>/dev/null) || return 1
 [ -n "$ino" ] || return 1
 awk -v t="$DSO_TARGET" -v i="$ino" '$6==t && $5==i {f=1} END{exit !f}' \
  /proc/[0-9]*/maps 2>/dev/null
}

# KernelSU may hide both the DSO pathname and its original device number.
# Hash the executable mapping itself; the path may be masked.
interposer_hal_state() {
 local p digest span
 p=$(pidof vendor.xiaomi.usb.dp-service 2>/dev/null)
 [ -n "$p" ] || { echo stopped; return; }
 digest=$(_i_sha "$DSO")
 if [ -n "$digest" ]; then
  for span in $(awk -v t="$DSO_TARGET" '
    $2~/x/ && ($6==t || $6=="/") {print $1; if (++n==12) exit}
   ' "/proc/$p/maps" 2>/dev/null); do
   if [ "$(_i_sha "/proc/$p/map_files/$span")" = "$digest" ]; then
    echo "active:$p"; return
   fi
  done
 fi
 echo "pending:$p"
}

# Legacy firmware only. Audited split upgrades go through activate().
interposer_reconcile() {
 local dso hal selected
 selected=$(_i_selected_dso)
 local DSO="$selected"
 [ "$DSO" != "$MODDIR/lib/fullsplit-pen-split.so" ] || _i_say "匹配双接口候选配置"
 if ! (cd "$MODDIR" && sha256sum -c files.sha256 >/dev/null); then
  _i_say "模块文件校验失败"; return 1
 fi
 [ -e "$DSO_TARGET" ] || { _i_say "目标库不存在"; return 1; }
 [ -x "$PATCH" ] || { _i_say "缺少 hal-patch"; return 1; }
 [ -f "$DSO" ] || { _i_say "缺少 DSO"; return 1; }

 dso=$(act_mount_root "$DSO_TARGET") && hal=$(act_mount_root "$HAL") || {
  _i_say '存在未知或堆叠的挂载，未修改'; return 1;
 }
 if [ -n "$dso" ] || [ -n "$hal" ]; then
  [ -n "$dso" ] && [ -n "$hal" ] && _i_ours "$DSO_TARGET" "$DSO" || return 2
  case "$(interposer_hal_state)" in active:*) return 0 ;; *) return 2 ;; esac
 fi
 profile_check || pen_split_profile_check || { _i_say '未核对的固件，仅保留 SVID'; return 1; }
 if _i_maps_original; then
  _i_say "原厂库正被进程映射，本次不覆盖"
  return 3
 fi

 mkdir -p "$LIBDIR" || return 1
 mountpoint -q "$LIBDIR" || mount -t tmpfs -o size=16m tmpfs "$LIBDIR" || return 1
 cp "$DSO" "$LIBDIR/dso.new" && chmod 644 "$LIBDIR/dso.new" &&
  chcon u:object_r:vendor_file:s0 "$LIBDIR/dso.new" && mv -f "$LIBDIR/dso.new" "$LIBDIR/dso.so" || return 1
 "$PATCH" "$HAL" "$LIBDIR/hal-patched" "$DSO_TARGET" && chmod 755 "$LIBDIR/hal-patched" &&
  chcon u:object_r:hal_usb_dp_relay_default_exec:s0 "$LIBDIR/hal-patched" || return 1
 mount --bind "$LIBDIR/dso.so" "$DSO_TARGET" || return 1
 if ! mount --bind "$LIBDIR/hal-patched" "$HAL"; then
  umount "$DSO_TARGET" 2>/dev/null
  return 1
 fi
 _i_say "已布置"
 case "$(interposer_hal_state)" in active:*) return 0 ;; *) return 2 ;; esac
}

interposer_report() {
 local selected
 selected=$(_i_selected_dso)
 local DSO="$selected"
 echo "SVID: $([ -n "$(awk -v t="$TARGET" '$5==t {print $1}' /proc/self/mountinfo 2>/dev/null)" ] && cat "$TARGET" 2>/dev/null || echo 未挂载)"
 echo "HAL bind: $(_i_mounted "$HAL" && echo yes || echo no)"
 echo "DSO bind: $(_i_mounted "$DSO_TARGET" && echo yes || echo no)"
 echo "HAL: $(interposer_hal_state)"
}
