#!/system/bin/sh
# Sourced by action.sh and service.sh. Tests substitute device operations.
ACT_NAME=vendor.usb.dp.hal
ACT_EXE=vendor.xiaomi.usb.dp-service
ACT_STOCK=af5506dc0d460b71309488c02257c432889151b318b5625cc0ec7c587d2a17fe
ACT_PATCHED=fead499830babf94765a81c3706ea6c55c592bba7c4e8000d8cb7f6a23551c22
ACT_STOCK_LIB=64fcbe4d6cbc173b171107172b69000c79d7b2a934c5368a8c923d762c5e9c27
ACT_GADGET=/config/usb_gadget/g1
ACT_TYPEC=/sys/class/typec

act_msg() { ACT_MESSAGE=$*; printf 'Mipad DP Touch：%s\n' "$ACT_MESSAGE"; }

# The split HAL may also match other firmware revisions. Only expose UAC2
# on the revision tested with the microphone bridge. act_preflight still
# verifies the device, HAL, init contract, namespace and module manifest.
act_mic_supported() {
 [ "$(getprop ro.build.version.incremental)" = OS4.0.100.1.XBMCNXM ]
}

act_saved_mode() {
 local saved=split
 [ ! -L "$STATE/pen-mode" ] || return 1
 if [ -e "$STATE/pen-mode" ]; then
  [ -f "$STATE/pen-mode" ] && saved=$(cat "$STATE/pen-mode") || return 1
 fi
 case "$saved" in
  split|ink|mic|inkmic|compat) printf '%s\n' "$saved";;
  *) return 1;;
 esac
}

# Keep the old five pen-mode values readable on downgrade. An old split or
# ink record indicates touch preference, not an explicit UAC2 opt-out.
act_resolve_mode() {
 local enabled=0
 [ "$1" != compat ] || { echo compat; return 0; }
 case "${2:-auto}" in
  auto)
   if [ ! -e "$STATE/usb-mic-off" ] && [ ! -L "$STATE/usb-mic-off" ] && act_mic_supported; then
    enabled=1
   fi;;
  on) enabled=1;;
  off) ;;
  *) return 1;;
 esac
 case "$1" in
  split|mic) if [ "$enabled" = 1 ]; then echo mic; else echo split; fi;;
  ink|inkmic) if [ "$enabled" = 1 ]; then echo inkmic; else echo ink; fi;;
  *) return 1;;
 esac
}

act_dso() {
 case "$1" in
  split) printf '%s\n' "$MODDIR/lib/fullsplit-pen-split.so";;
  ink) printf '%s\n' "$MODDIR/lib/fullsplit-pen-guard.so";;
  mic) printf '%s\n' "$MODDIR/lib/fullsplit-pen-mic.so";;
  inkmic) printf '%s\n' "$MODDIR/lib/fullsplit-pen-guard-mic.so";;
  compat) printf '%s\n' "$MODDIR/lib/fullsplit-v4.so";;
  *) return 1;;
 esac
}

# A hot update replaces the installed files, but the previous verified pair
# can still be mounted until activation. These are NDK r27c builds
# of this project's split DSO. They are never used as installation sources.
act_previous_split() {
 case "$1" in
  7aeec2a0fa149894e64271192e023c033d6608a74d7ad889a6cdbe99e7e30f36) echo '2.4.0';;
  ebf4f2345e5d8397afdad65fad75b5ba428a61651bcbe3d90f1077ec1a88b2aa) echo '2.4.1 (5f87fcf)';;
  1c124937e8315228c8dfb96f01485a29266838aa38d78285c2c1ef3d22ec8ae4) echo '2.4.1';;
  640611aea891fd69f595334b291accfdff662e8b8f2892e0315c256c37f1721d) echo '2.4.1 (bc02b2a)';;
  034b11a3aa82c95d8aafc3c0fdb246201c522e00960cd8da50f33e5ea0e07f13) echo '2.4.2-test1 / 2.4.1 (874c6cf)';;
  1d2c508fb897d58d2aa3ac522914229b5f11bd29ec105b89caebc37522c862f7|\
  ec3eacb5a57ca817b4b628675cb41638e96993d7c6700512bac52d6a758c2e0a) echo '2.6.0';;
  *) return 1;;
 esac
}

# Only consider an upgrade when both binds belong to this module and the
# executable still matches the audited HAL. A digest alone is not ownership.
act_upgrade_from() {
 local lib hal
 lib=$(act_mount_root "$DSO_TARGET") && [ -n "$lib" ] &&
 hal=$(act_mount_root "$HAL") && [ -n "$hal" ] &&
 [ "$(_i_sha "$HAL")" = "$ACT_PATCHED" ] &&
 act_previous_split "$(_i_sha "$DSO_TARGET")"
}

act_auto_running() (
 [ -x "${MIPAD_PLATFORM_BUSYBOX:-}" ] && [ -r "$MODDIR/service.sh" ] || return 1
 exec 8< "$MODDIR/service.sh" || return 1
 ! "$MIPAD_PLATFORM_BUSYBOX" flock -n 8
)

# Start the module-local HID listener only after the verified microphone
# profile was committed. No inherited installation/activation locks or pipes.
# The executable takes its own singleton lock and exits on disable or upgrade.
act_listen() {
 case "$1" in mic|inkmic) ;; *) return 0;; esac
 [ "${MODDIR:-}" = /data/adb/modules/mipad_dptouch_fullsplit_local ] &&
 act_module_current && [ -x "$MODDIR/bin/usb-listener" ] || return 0
 "$MODDIR/bin/usb-listener" 8>&- 9>&- </dev/null >/dev/null 2>&1 &
}

act_mic_status() {
 local label='普通双接口'
 [ "$1" != inkmic ] || label='笔优先'
 if [ "$(readlink "$ACT_GADGET/configs/b.1/function4")" = '../../../../usb_gadget/g1/functions/uac2.mipad_mic' ] &&
    [ "$(readlink "$ACT_GADGET/configs/b.1/function5")" = '../../../../usb_gadget/g1/functions/hid.mipad_mic' ]; then
  act_msg "${label}已加载。USB 麦克风接口已连接。请在 Mac 的 Mipad DP Touch → 设置 → 声音中开启自动开麦。"
 else
  act_msg "${label}已加载，未确认 USB 麦克风接口。请检查连接，触控可单独使用。"
 fi
}

act_status() {
 local previous reason ACT_LEGACY=0
 if act_module_current && act_auto_running; then
  if [ -e "$ACT_TYPEC/port0-partner" ]; then
   act_msg '正在自动启用。当前连接保持不变，拔线后会自动切换。'
  else
   act_msg '正在自动启用，请稍候，准备完成后即可接回 Mac。'
  fi
  return 0
 fi
 act_preflight status || return 1
 if [ "$ACT_LEGACY" = 1 ]; then
  if owned && [ -n "$(act_mount_root "$HAL")" ] && [ -n "$(act_mount_root "$DSO_TARGET")" ] &&
     _i_ours "$DSO_TARGET" "$DSO"; then
   case "$(interposer_hal_state)" in
    active:*) act_msg '此固件使用兼容模式，模块已加载。';;
    stopped) act_msg '此固件使用兼容模式，已准备，请接回 Mac。';;
    *) act_msg '此固件使用兼容模式，尚未确认加载。';;
   esac
  else
   act_msg '此固件仅支持兼容模式，未确认模块已加载。'
  fi
 elif act_loaded mic && act_mode_ready mic; then
  act_mic_status mic
 elif act_loaded inkmic && act_mode_ready inkmic; then
  act_mic_status inkmic
 elif act_prepared mic || act_prepared inkmic; then
  act_msg '触控和 USB 麦克风已准备。接回后可在 Mac 的 Mipad DP Touch → 设置 → 声音中开启自动开麦。'
 elif act_loaded ink && act_mode_ready ink; then
  act_msg '笔优先双接口已加载。笔靠近时拦截新增触点，移开笔并抬手后恢复。'
 elif act_prepared ink; then
  act_msg '笔优先双接口已准备，请接回 Mac。'
 elif act_loaded split && act_mode_ready split; then
  act_msg '当前版本的双接口模块已加载。'
 elif act_prepared split; then
  act_msg '双接口已准备，请接回 Mac。'
 elif act_prepared compat; then
  act_msg '兼容模式已准备，请接回 Mac。'
 elif act_loaded compat && act_mode_ready compat; then
  act_msg '兼容模式已加载。单按 F1–F6 需要普通双接口或笔优先模式。'
 elif [ -n "${STATE:-}" ] && [ -f "$STATE/auto-error" ] && [ ! -L "$STATE/auto-error" ] &&
      IFS= read -r reason < "$STATE/auto-error"; then
  act_msg "自动启用未完成。$reason"
 elif previous=$(act_upgrade_from); then
  act_msg "新包已安装，仍挂载旧版 ${previous}。请保持拔线并查看安装结果。"
 else
  act_msg '未确认模块已加载。请检查安装结果和 USB-C 连接。'
 fi
}

act_module_current() {
 [ "$MODDIR" = /data/adb/modules/mipad_dptouch_fullsplit_local ] &&
 [ ! -L "$MODDIR" ] && [ ! -e "$MODDIR/disable" ] && [ ! -e "$MODDIR/remove" ] && [ ! -e "$MODDIR/update" ] &&
 [ ! -d /data/adb/modules_update/mipad_dptouch_fullsplit_local ]
}

act_preflight() {
 act_module_current || {
  act_msg '模块尚未生效。若管理器显示「待更新」，请拔线后按原方式热重启。'; return 1;
 }
 [ "$(id -u)" = 0 ] && [ "$(id -Z)" = u:r:ksu:s0 ] &&
 [ "$(getenforce)" = Enforcing ] && [ "$(getprop sys.boot_completed)" = 1 ] &&
 global_check || { act_msg '系统环境未就绪，未修改。'; return 1; }
 if ! pen_split_profile_check; then
  [ "${1:-}" = status ] && profile_check || { act_msg '固件不匹配，未修改。'; return 1; }
  ACT_LEGACY=1
 fi
 [ -x "$PATCH" ] && (cd "$MODDIR" && sha256sum -c files.sha256 >/dev/null) || {
  act_msg '模块文件校验未通过，未修改。'; return 1;
 }
 local svid
 svid=$(entry) && [ ! -e "$STATE/off" ] && { [ -z "$svid" ] || owned; } || {
  act_msg '未确认本模块的手指触控配置，未修改。'; return 1;
 }
}

act_disconnected() {
 local entries udc
 entries=$(ls -1 "$ACT_TYPEC" 2>/dev/null) || return 1
 # The audited tablet has one Type-C port. Unknown topology is not "unplugged".
 [ "$entries" = port0 ] && [ -d "$ACT_TYPEC/port0" ] || return 1
 udc=$(cat "$ACT_GADGET/UDC" 2>/dev/null) || return 1
 [ -z "$udc" ] || return 1
 # Do not overwrite USB configuration or tear down a leftover split gadget
 # from shell. Factory HAL must have completed its own disconnect cleanup.
 [ -d "$ACT_GADGET/configs/b.1" ] && [ -d "$ACT_GADGET/functions" ] &&
 [ ! -e "$ACT_GADGET/configs/b.1/function3" ] && [ ! -L "$ACT_GADGET/configs/b.1/function3" ] &&
 [ ! -e "$ACT_GADGET/configs/b.1/function4" ] && [ ! -L "$ACT_GADGET/configs/b.1/function4" ] &&
 [ ! -e "$ACT_GADGET/configs/b.1/function5" ] && [ ! -L "$ACT_GADGET/configs/b.1/function5" ] &&
 [ ! -e "$ACT_GADGET/functions/hid.mipad_mic" ] && [ ! -L "$ACT_GADGET/functions/hid.mipad_mic" ] &&
 [ ! -e "$ACT_GADGET/functions/uac2.mipad_mic" ] && [ ! -L "$ACT_GADGET/functions/uac2.mipad_mic" ] &&
 [ ! -e "$ACT_GADGET/functions/hid.mipad_pen" ] && [ ! -L "$ACT_GADGET/functions/hid.mipad_pen" ]
}

# A state property by itself is not proof of identity or process exit.
act_snapshot() {
 local p started exe svc
 svc=$(getprop "init.svc.$ACT_NAME") || return 1
 p=$(pidof "$ACT_EXE" 2>/dev/null) || p=
 case "$svc:$p" in stopped:) printf '%s\n' stopped; return 0;; esac
 [ "$svc" = running ] || return 1
 case "$p" in ''|*[!0-9]*) return 1;; esac
 started=$(awk '{sub(/^.*\) /, ""); print $20}' "/proc/$p/stat" 2>/dev/null) || return 1
 case "$started" in ''|*[!0-9]*) return 1;; esac
 exe=$(_i_sha "/proc/$p/exe")
 case "$exe" in "$ACT_STOCK"|"$ACT_PATCHED") ;; *) return 1;; esac
 printf '%s:%s\n' "$p" "$started"
}

act_loaded() {
 local snapshot p digest span
 snapshot=$(act_snapshot) || return 1
 [ "$snapshot" != stopped ] || return 1
 p=${snapshot%%:*}
 digest=$(_i_sha "$(act_dso "$1")")
 [ -n "$digest" ] || return 1
 for span in $(awk '$2~/x/ && ($6=="/" || $6=="/odm/lib64/libanc_supermoon.so") {print $1; if (++n==12) exit}' "/proc/$p/maps" 2>/dev/null); do
  if [ "$(_i_sha "/proc/$p/map_files/$span")" = "$digest" ]; then
   [ "$(act_snapshot)" = "$snapshot" ]; return
  fi
 done
 return 1
}

act_mode_ready() {
 local digest
 digest=$(_i_sha "$(act_dso "$1")")
 [ -n "$digest" ] &&
 owned &&
 [ "$(cat "$STATE/pen-mode" 2>/dev/null)" = "$1" ] &&
 [ -n "$(act_mount_root "$HAL")" ] &&
 [ -n "$(act_mount_root "$DSO_TARGET")" ] &&
 [ "$(_i_sha "$HAL")" = "$ACT_PATCHED" ] &&
 [ "$(_i_sha "$DSO_TARGET")" = "$digest" ]
}

act_prepared() {
 [ "$(act_snapshot)" = stopped ] && act_mode_ready "$1"
}

# Only recognize a single bind from our tmpfs and verify its backing inode.
# The empty string means a positively identified unmounted target.
act_mount_root() {
 local info root ident
 info=$(awk -v t="$1" '$5==t {if (++n>1) exit 1; for(i=1;i<NF;i++) if($i=="-"){print $(i+1), $4; break}}' /proc/self/mountinfo) || return 1
 [ -n "$info" ] || return 0
 case "$info:$1" in
  "tmpfs /dso.so:$DSO_TARGET"|"tmpfs /act."*"/dso.so:$DSO_TARGET"|\
  "tmpfs /hal-patched:$HAL"|"tmpfs /act."*"/hal-patched:$HAL") ;;
  *) return 1;;
 esac
 root=${info#tmpfs }
 case "$root" in *[!a-zA-Z0-9/._-]*|*..*) return 1;; esac
 ident=$(_i_ident "$LIBDIR$root") && [ -n "$ident" ] &&
 [ -f "$LIBDIR$root" ] && [ ! -L "$LIBDIR$root" ] &&
 [ "$ident" = "$(_i_ident "$1")" ] || return 1
 printf '%s\n' "$LIBDIR$root"
}

# A successful lookup may legitimately be empty. Check its exit status
# separately and let command substitution strip the path's final newline.
act_mount_matches() {
 local actual
 actual=$(act_mount_root "$1") && [ "$actual" = "$2" ]
}

act_stage() {
 local src digest legacy new guard
 src=$(act_dso "$1") || return 1
 ACT_OLD_LIB=$(act_mount_root "$DSO_TARGET") && ACT_OLD_HAL=$(act_mount_root "$HAL") || return 1
 digest=$(_i_sha "$DSO_TARGET")
 legacy=$(_i_sha "$(act_dso compat)"); new=$(_i_sha "$(act_dso split)")
 guard=$(_i_sha "$(act_dso ink)")
 [ -n "$legacy" ] && [ -n "$new" ] && [ -n "$guard" ] && [ -n "$digest" ] || return 1
 if [ -n "$ACT_OLD_LIB" ]; then
  case "$digest" in
   "$legacy"|"$new"|"$guard") ;;
   *) [ -n "$ACT_OLD_HAL" ] && {
       act_previous_split "$digest" >/dev/null ||
       [ "$digest" = "$(_i_sha "$(act_dso mic)")" ] ||
       [ "$digest" = "$(_i_sha "$(act_dso inkmic)")" ]
      } || return 1;;
  esac
  ACT_OLD_LIB_SHA=$digest
 else
  [ "$digest" = "$ACT_STOCK_LIB" ] && ! _i_maps_original || return 1
 fi
 if [ -n "$ACT_OLD_HAL" ]; then
  [ "$(_i_sha "$HAL")" = "$ACT_PATCHED" ] || return 1
 else
  [ "$(_i_sha "$HAL")" = "$ACT_STOCK" ] || return 1
 fi
 [ ! -L "$LIBDIR" ] && mkdir -p "$LIBDIR" || return 1
 if mountpoint -q "$LIBDIR"; then
  [ "$(stat -f -c %T "$LIBDIR")" = tmpfs ] || return 1
 else
  mount -t tmpfs -o size=16m,mode=0755 tmpfs "$LIBDIR" || return 1
  ACT_OWN_TMPFS=1
  chcon u:object_r:mnt_vendor_file:s0 "$LIBDIR" || return 1
 fi
 # Unique, never overwrite a file that any process has mapped.
 ACT_STAGE=$(mktemp -d "$LIBDIR/act.XXXXXXXX") || return 1
 chmod 755 "$ACT_STAGE" && chcon u:object_r:mnt_vendor_file:s0 "$ACT_STAGE" &&
 cp "$src" "$ACT_STAGE/dso.so" && chmod 644 "$ACT_STAGE/dso.so" &&
 chcon u:object_r:vendor_file:s0 "$ACT_STAGE/dso.so" && _i_ours "$src" "$ACT_STAGE/dso.so" || return 1
 if [ -z "$ACT_OLD_HAL" ]; then
  "$PATCH" "$HAL" "$ACT_STAGE/hal-patched" "$DSO_TARGET" &&
  [ "$(_i_sha "$ACT_STAGE/hal-patched")" = "$ACT_PATCHED" ] &&
  chmod 755 "$ACT_STAGE/hal-patched" &&
  chcon u:object_r:hal_usb_dp_relay_default_exec:s0 "$ACT_STAGE/hal-patched" || return 1
 fi
}

act_stop() {
 local i=0 state
 act_disconnected && [ "$(act_snapshot)" = "$1" ] || return 1
 [ "$1" != stopped ] || return 0
 "$MIPAD_PLATFORM_BUSYBOX" timeout 3 /system/bin/setprop ctl.stop "$ACT_NAME" || return 1
 while [ "$i" -lt 35 ]; do
  act_disconnected || return 1
  state=$(act_snapshot) || state=
  [ "$state" != stopped ] || return 0
  [ -z "$state" ] || [ "$state" = "$1" ] || return 1
  sleep 0.2
  i=$((i+1))
 done
 return 1
}

act_install() {
 local svid hal_source
 ACT_STEP=复核旧挂载
 act_disconnected && [ "$(act_snapshot)" = stopped ] &&
 act_mount_matches "$HAL" "$ACT_OLD_HAL" &&
 act_mount_matches "$DSO_TARGET" "$ACT_OLD_LIB" || return 1
 if [ -n "$ACT_OLD_LIB" ]; then
  [ "$(_i_sha "$DSO_TARGET")" = "$ACT_OLD_LIB_SHA" ] || return 1
 fi
 if [ -n "$ACT_OLD_HAL" ]; then
  [ "$(_i_sha "$HAL")" = "$ACT_PATCHED" ] || return 1
 fi
 ACT_STEP=检查手指触控
 svid=$(entry) || return 1
 if [ -z "$svid" ]; then
  ACT_TOUCHED_SVID=1
  run_locked apply && owned || return 1
 else
  owned || return 1
 fi
 act_disconnected && [ "$(act_snapshot)" = stopped ] || return 1
 # Remove the patched entry point before changing its companion library.
 # A new factory start in the middle must not see a mismatched patched pair.
 ACT_STEP=移除旧服务挂载
 hal_source=$ACT_STAGE/hal-patched
 if [ -n "$ACT_OLD_HAL" ]; then
  umount "$HAL" || return 1
  ACT_REMOVED_HAL=1
  hal_source=$ACT_OLD_HAL
 fi
 [ "$(_i_sha "$HAL")" = "$ACT_STOCK" ] && act_disconnected &&
 [ "$(act_snapshot)" = stopped ] || return 1
 ACT_STEP=移除旧库挂载
 if [ -n "$ACT_OLD_LIB" ]; then
  umount "$DSO_TARGET" || return 1
  ACT_REMOVED_LIB=1
 fi
 ACT_STEP=检查原厂库占用
 [ "$(_i_sha "$DSO_TARGET")" = "$ACT_STOCK_LIB" ] && act_disconnected &&
 [ "$(act_snapshot)" = stopped ] && ! _i_maps_original || return 1
 ACT_STEP=挂载新库
 mount --bind "$ACT_STAGE/dso.so" "$DSO_TARGET" || return 1
 ACT_NEW_LIB=1
 act_disconnected && [ "$(act_snapshot)" = stopped ] || return 1
 ACT_STEP=挂载服务
 mount --bind "$hal_source" "$HAL" || return 1
 ACT_NEW_HAL=$hal_source
 ACT_STEP=核验新挂载
 act_disconnected && [ "$(act_snapshot)" = stopped ] &&
 [ "$(_i_sha "$HAL")" = "$ACT_PATCHED" ] && _i_ours "$DSO_TARGET" "$ACT_STAGE/dso.so"
}

act_restore() {
 # A replug may have caused init to launch already. Never claim restoration
 # by swapping files under an unverified running service.
 [ -n "${ACT_NEW_HAL:-}" ] ||
 [ "${ACT_NEW_LIB:-0}${ACT_REMOVED_HAL:-0}${ACT_REMOVED_LIB:-0}${ACT_TOUCHED_SVID:-0}" != 0000 ] || return 0
 act_disconnected && [ "$(act_snapshot)" = stopped ] || return 1
 if [ -n "${ACT_NEW_HAL:-}" ]; then
  act_mount_matches "$HAL" "$ACT_NEW_HAL" && umount "$HAL" || return 1
  ACT_NEW_HAL=
 fi
 if [ "${ACT_NEW_LIB:-0}" = 1 ]; then
  act_mount_matches "$DSO_TARGET" "$ACT_STAGE/dso.so" && umount "$DSO_TARGET" || return 1
  ACT_NEW_LIB=0
 fi
 if [ "${ACT_REMOVED_LIB:-0}" = 1 ]; then
  act_mount_matches "$DSO_TARGET" "" &&
  [ "$(_i_sha "$DSO_TARGET")" = "$ACT_STOCK_LIB" ] &&
  mount --bind "$ACT_OLD_LIB" "$DSO_TARGET" || return 1
  ACT_REMOVED_LIB=0
 fi
 if [ "${ACT_REMOVED_HAL:-0}" = 1 ]; then
  act_mount_matches "$HAL" "" &&
  [ "$(_i_sha "$HAL")" = "$ACT_STOCK" ] &&
  mount --bind "$ACT_OLD_HAL" "$HAL" || return 1
  ACT_REMOVED_HAL=0
 fi
 if [ "${ACT_TOUCHED_SVID:-0}" = 1 ]; then
  run_locked restore-none || return 1
  ACT_TOUCHED_SVID=0
 fi
 act_mount_matches "$HAL" "$ACT_OLD_HAL" &&
 act_mount_matches "$DSO_TARGET" "$ACT_OLD_LIB"
}

# Only an explicit WebUI choice changes this marker. All writers hold the
# activation lock. Creating an empty file is enough; never follow a link.
act_mic_preference() {
 local flag="$STATE/usb-mic-off"
 [ "$1" != auto ] || return 0
 [ ! -L "$flag" ] && { [ ! -e "$flag" ] || [ -f "$flag" ]; } || return 1
 case "$1" in
  on) rm -f "$flag";;
  off) [ -f "$flag" ] || (set -C; : > "$flag");;
  *) return 1;;
 esac
}

act_save_mode() {
 local tmp prior=on choice=${2:-auto}
 ACT_STEP=保存模式
 [ ! -L "$STATE/pen-mode" ] && { [ ! -e "$STATE/pen-mode" ] || [ -f "$STATE/pen-mode" ]; } || return 1
 tmp=$(mktemp "$STATE/.pen-mode.XXXXXXXX") || return 1
 [ ! -e "$STATE/usb-mic-off" ] || prior=off
 if printf '%s\n' "$1" > "$tmp" && act_mic_preference "$choice"; then
  if mv -f "$tmp" "$STATE/pen-mode"; then return 0; fi
  if [ "$choice" != auto ] && ! act_mic_preference "$prior"; then ACT_STEP=恢复麦克风偏好; fi
 fi
 rm -f "$tmp"
 return 1
}

act_cleanup() {
 local old dir
 if [ -n "${ACT_STAGE:-}" ] && [ -z "${ACT_NEW_HAL:-}" ] && [ "${ACT_NEW_LIB:-0}" = 0 ]; then
  rm -f "$ACT_STAGE/dso.so" "$ACT_STAGE/hal-patched" "$ACT_STAGE/hal-patched.tmp"
  rmdir "$ACT_STAGE" 2>/dev/null || :
 fi
 if [ "${ACT_OWN_TMPFS:-0}" = 1 ] && [ -z "${ACT_NEW_HAL:-}" ] && [ "${ACT_NEW_LIB:-0}" = 0 ]; then
  umount "$LIBDIR" 2>/dev/null || :
 fi
 if [ "${ACT_COMMITTED:-0}" = 1 ] && [ "${ACT_REMOVED_LIB:-0}" = 1 ]; then
  old=$ACT_OLD_LIB
  case "$old" in
   "$LIBDIR"/act.*/dso.so)
    # An older HAL path in that generation may still be bound.
    dir=${old%/*}
    rm -f "$old" && rmdir "$dir" 2>/dev/null || :;;
  esac
 fi
}

act_interrupted() {
 if [ "${ACT_COMMITTED:-0}" != 1 ]; then
  if act_restore; then act_msg '操作中断，未保留本轮的切换。';
  else act_msg '操作中断，回退未确认。请保持拔线。'; fi
 fi
 act_cleanup
 exit 1
}

# Called under the activation lock. Touch and USB input are independent.
# Cached test1 pages still send the four explicit combined-mode commands.
act_select() {
 local selected choice=auto mode
 case "$1" in
  touch) selected=split;;
  pen) selected=ink;;
  compat) selected=compat;;
  mic-on|mic-off)
   selected=$(act_saved_mode) || { act_msg '请先选择触控模式。'; return 1; }
   [ "$selected" != compat ] || { act_msg '兼容模式不提供 USB 麦克风。请先选择普通双接口或笔优先。'; return 1; }
   choice=${1#mic-};;
  split|ink) selected=$1; choice=off;;
  mic|inkmic) selected=$1; choice=on;;
  *) return 64;;
 esac
 mode=$(act_resolve_mode "$selected" "$choice") || return 1
 activate "$mode" "$choice"
}

activate() {
 local mode="$1" choice=${2:-auto} previous ACT_STEP=切换
 case "$mode" in split|ink|mic|inkmic|compat) ;; *) return 64;; esac
 act_preflight || return 1
 case "$mode" in
  mic|inkmic)
   act_mic_supported || {
    act_msg '此系统版本尚未验证 USB 麦克风，保留原模式。'; return 1;
   };;
 esac
 if act_loaded "$mode" && act_mode_ready "$mode"; then
  act_mic_preference "$choice" || { act_msg '无法保存 USB 麦克风偏好。'; return 1; }
  act_listen "$mode"
  act_msg '所选模式已加载。'; return 0
 fi
 act_disconnected || { act_msg '请拔掉平板 USB‑C 线，等 DP‑in 退出后再试。当前模式未变。'; return 1; }
 if act_prepared "$mode"; then
  act_mic_preference "$choice" || { act_msg '无法保存 USB 麦克风偏好。'; return 1; }
  act_listen "$mode"
  act_msg '已准备，请接回 Mac。'; return 0
 fi
 previous=$(act_snapshot) || { act_msg '无法确认 DP‑in 服务状态，未修改。'; return 1; }
 trap act_interrupted HUP INT TERM
 if ! act_stage "$mode"; then act_cleanup; act_msg '准备或挂载归属检查失败，未停止服务。'; return 1; fi
 # Staging can take time; immediately recheck the cable and process.
 if ! act_stop "$previous" || ! act_disconnected; then
  act_cleanup; act_msg '未确认服务已退出或线已重新接入，未切换模块。'; return 1
 fi
 if act_install "$mode" && act_disconnected && act_save_mode "$mode" "$choice"; then
  ACT_COMMITTED=1
  act_listen "$mode"
  act_cleanup; act_msg '已准备，请接回 Mac 并进入 DP-in。'; return 0
 fi
 if act_restore; then
  act_msg "切换失败（${ACT_STEP}），已恢复本轮改动前的覆盖。可接回 Mac 检查。"
 else
  act_msg "切换失败（${ACT_STEP}），回退未确认。请保持拔线，不要整机重启或重复操作。"
 fi
 act_cleanup
 return 1
}
