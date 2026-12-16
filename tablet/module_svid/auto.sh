#!/system/bin/sh
# Sourced only by service.sh. Keep the original working directory and script
# open while waiting. An uninstall, disable or newer installation cancels us.
auto_current() {
 act_module_current && [ . -ef "$MODDIR" ] && [ ./service.sh -ef /proc/self/fd/8 ] &&
 [ ! -e "$STATE/off" ]
}

# Called with the activation lock. Preserve the old firmware's SVID and
# compatibility path, but never use it as a fallback for a failed upgrade.
auto_legacy() {
 local rc=0
 auto_current && ! pen_split_profile_check &&
 (cd "$MODDIR" && sha256sum -c files.sha256 >/dev/null) || return 1
 profile_check || {
  diag_fail
  act_msg '未匹配已验证的平板和固件，已保留系统原状。'
  return 1
 }
 act_disconnected || return 75
 run_locked apply || return 1
 interposer_reconcile || rc=$?
 case "$rc" in
  0) act_msg '兼容模块已加载。';;
  2) act_msg '兼容模式尚未确认加载。';;
  3) act_msg '原厂库正在使用，未覆盖。';;
  *) act_msg '未匹配双接口配置，未切换模块。'; return 1;;
 esac
}

auto_remember_error() {
 local tmp
 tmp=$(mktemp "$STATE/.auto-error.XXXXXXXX") || return 1
 if printf '%s\n' "$1" > "$tmp" && mv -f "$tmp" "$STATE/auto-error"; then return 0; fi
 rm -f "$tmp"
 return 1
}

auto_timeout() {
 auto_current && act_preflight || return 1
 auto_remember_error '未确认 USB-C 断开或 DP-in 服务就绪。请先检查连接和固件。'
}

# Retry only before a transaction, while the cable, gadget or factory
# service is still settling. Do not retry any failed switch or rollback.
auto_try() {
 local mode=split ACT_MESSAGE=
 auto_current || return 1
 if ! pen_split_profile_check; then
  auto_legacy
  return $?
 fi
 act_preflight || return 1
 rm -f "$STATE/auto-error" || return 1
 if [ -s "$STATE/pen-mode" ]; then
  mode=$(cat "$STATE/pen-mode") || return 1
  case "$mode" in
   split|ink|compat) ;;
   *) auto_remember_error '无法确认上次选择的模式，请手动选择。'; return 1;;
  esac
 fi
 if act_mode_ready "$mode"; then
  if act_loaded "$mode"; then act_msg '当前版本已加载。'; return 0; fi
  if [ "$(act_snapshot)" = stopped ]; then act_msg '已准备，请接回 Mac。'; return 0; fi
 fi
 act_disconnected || return 75
 act_snapshot >/dev/null || return 75
 if activate "$mode"; then return 0; fi
 auto_remember_error "${ACT_MESSAGE:-请检查模块状态。}"
 return 1
}

auto_wait() {
 local rc n=0
 while auto_current; do
  if [ -e "$ACT_TYPEC/port0-partner" ]; then
   # While plugged in, only check for removal. No writes, HAL polling,
   # repeated hashes, or activation lock while waiting for the user.
   n=0
   sleep 1
   continue
  fi
  # Allow the factory service to finish cleaning up a disconnected gadget.
  # An unknown topology is never permission to touch the live mounts.
  if [ "$n" -ge 60 ]; then
   with_activation_lock auto_timeout || :
   return 1
  fi
  n=$((n+1))
  sleep 0.5
  auto_current || return 0
  act_disconnected || continue
  rc=0
  with_activation_lock auto_try || rc=$?
  [ "$rc" = 75 ] || return "$rc"
 done
}

auto_after_boot() {
 local rc=0 n=0
 while [ "$(getprop sys.boot_completed)" != 1 ]; do
  auto_current && [ "$n" -lt 120 ] || return 1
  n=$((n+1))
  sleep 1
 done
 auto_current || return 0
 with_activation_lock auto_try || rc=$?
 [ "$rc" = 75 ] || return "$rc"
 if [ -e "$ACT_TYPEC/port0-partner" ]; then
  act_msg '已安排自动启用。当前连接保持不变，拔线后将自动切换。'
 else
  act_msg '正在等待 DP-in 服务就绪，随后自动启用。'
 fi
 # KernelSU hot install waits for its script. Do not block the installer
 # or hold its output pipe open while the cable remains connected.
 if [ "${1:-}" = detached ]; then
  auto_wait
 else
  auto_wait </dev/null >/dev/null 2>&1 &
 fi
}

auto_start() {
 # An installer can run before boot completion. Never spend the hot-install
 # script's 30 s budget waiting for Android to finish booting.
 if [ "$(getprop sys.boot_completed)" != 1 ]; then
  act_msg '正在等待系统启动完成，随后自动启用。'
  auto_after_boot detached </dev/null >/dev/null 2>&1 &
  return 0
 fi
 auto_after_boot
}
