#!/usr/bin/env python3
"""Run the real boot/hot-install dispatcher without touching a live device."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

HERE = Path(__file__).resolve().parent / 'module_svid'

# Simulate an in-use 2.4.1 bind pair in an isolated directory. Run the
# actual auto dispatcher, staging, transaction, rollback and mode save.
UPGRADE = r'''
set -eu
. "$1/activation.sh"
. "$1/auto.sh"
MODDIR=$2; STATE=$2/state; LIBDIR=$2/mnt
HAL=$2/hal; DSO_TARGET=$2/dso
mkdir -p "$MODDIR/lib" "$STATE" "$LIBDIR/act.old"
prior=$LIBDIR/act.old
hal=$prior/hal-patched; lib=$prior/dso.so
printf patched > "$hal"
printf previous > "$lib"
printf candidate > "$MODDIR/lib/fullsplit-pen-split.so"
printf guard > "$MODDIR/lib/fullsplit-pen-guard.so"
printf compat > "$MODDIR/lib/fullsplit-v4.so"
desired=split
if [ "$CASE" = ink ]; then desired=ink; fi
echo "$desired" > "$STATE/pen-mode"
act_preflight() { return 0; }
auto_current() { return 0; }
act_disconnected() { return 0; }
act_snapshot() { echo stopped; }
pen_split_profile_check() { return 0; }
getprop() { echo 1; }
entry() { echo 123; }
owned() { return 0; }
with_activation_lock() { "$@"; }
mountpoint() { return 0; }
stat() { echo tmpfs; }
chcon() { :; }
_i_maps_original() { return 1; }
_i_sha() {
 case "$1" in
  "$HAL") if [ -n "$hal" ]; then echo "$ACT_PATCHED"; else echo "$ACT_STOCK"; fi;;
  "$DSO_TARGET")
   if [ -z "$lib" ]; then echo "$ACT_STOCK_LIB"
   elif [ "$lib" = "$prior/dso.so" ] && [ "$CASE" = from_ink ]; then echo guard
   elif [ "$lib" = "$prior/dso.so" ] && [ "$CASE" = ink ]; then echo candidate
   elif [ "$lib" = "$prior/dso.so" ]; then echo 1c124937e8315228c8dfb96f01485a29266838aa38d78285c2c1ef3d22ec8ae4
   else cat "$lib"; fi;;
  "$MODDIR"/lib/*) cat "$1";;
  *) return 1;;
 esac
}
_i_ours() {
 if [ "$1" = "$DSO_TARGET" ]; then cmp "$lib" "$2"; else cmp "$1" "$2"; fi
}
act_mount_root() {
 case "$1" in
  "$HAL") if [ -n "$hal" ]; then printf '%s\n' "$hal"; fi;;
  "$DSO_TARGET") if [ -n "$lib" ]; then printf '%s\n' "$lib"; fi;;
  *) exit 81;;
 esac
}
umount() {
 case "$1" in
  "$HAL") hal=;;
  "$DSO_TARGET") [ -z "$hal" ] || exit 82; lib=;;
  *) exit 83;;
 esac
}
mount() {
 [ "$1" = --bind ] && [ -f "$2" ] || exit 84
 case "$3" in
  "$HAL") [ -n "$lib" ] || exit 85; hal=$2;;
  "$DSO_TARGET")
   [ -z "$hal" ] || exit 86
   if [ "$CASE" = fail ] && [ "$2" != "$prior/dso.so" ]; then return 1; fi
   lib=$2;;
  *) exit 87;;
 esac
}
rc=0
auto_start || rc=$?
[ "$hal" = "$prior/hal-patched" ] && [ -f "$hal" ] || exit 88
if [ "$CASE" = fail ]; then
 [ "$rc" = 1 ] && [ "$lib" = "$prior/dso.so" ] && [ -f "$lib" ] || exit 89
 grep -q '挂载新库.*已恢复' "$STATE/auto-error" || exit 90
else
 [ "$rc" = 0 ] && [ "$lib" != "$prior/dso.so" ] && act_prepared "$desired" || exit 91
 cmp "$lib" "$(act_dso "$desired")"
 if [ "$desired" = ink ]; then act_status | grep -q '笔优先双接口已准备' || exit 94; fi
 [ ! -e "$prior/dso.so" ] || exit 92
fi
'''

HARNESS = r'''
set -eu
. "$1/activation.sh"
. "$2/auto.sh"
MODDIR=$2; STATE=$2/state; ACT_TYPEC=$2/typec
cd "$MODDIR"
mkdir "$STATE" "$ACT_TYPEC"
touch service.sh
ln service.sh original-script
trace() { printf '%s\n' "$*" >> "$STATE/trace"; }
getprop() { if [ -e booting ]; then echo 0; else echo 1; fi; }
act_module_current() {
 [ ! -e disable ] && [ ! -e remove ] && [ ! -e update ] && [ ! -e staged ]
}
pen_split_profile_check() { case "$CASE" in legacy|legacy_plugged|unsupported) return 1;; esac; return 0; }
profile_check() { [ "$CASE" != unsupported ]; }
diag_fail() { trace unsupported; }
sha256sum() { return 0; }
run_locked() { trace "svid:$1"; }
interposer_reconcile() { trace legacy; }
act_preflight() { [ "$CASE" != rejected ]; }
act_disconnected() { [ ! -e typec/port0-partner ] && [ ! -e cleaning ]; }
act_mode_ready() { [ "$CASE" = active ] || [ "$CASE" = prepared ]; }
act_loaded() { [ "$CASE" = active ]; }
act_snapshot() { [ ! -e starting ] || return 1; echo stopped; }
with_activation_lock() (
 [ ! -e locked ] || exit 91
 touch locked
 trap 'rm -f locked' EXIT
 "$@"
)
activate() {
 [ -e locked ] && act_disconnected || exit 92
 trace "activate:$1"
 if [ "$CASE" = failure ]; then act_msg '切换失败，回退未确认。'; return 1; fi
 act_msg '已准备，请接回 Mac。'
}
sleep() {
 [ ! -e locked ] || exit 93
 if [ -e booting ]; then rm booting; trace booted; return 0; fi
 if [ -e starting ] && [ "$CASE" = starting ]; then rm starting; trace settled; return 0; fi
 if [ -e typec/port0-partner ]; then
  trace waiting
  rm typec/port0-partner
  case "$CASE" in
   disable|remove|update|staged) touch "$CASE";;
   off) touch "$STATE/off";;
   replaced) rm service.sh; touch service.sh;;
   manual) echo compat > "$STATE/pen-mode";;
   cleanup) touch cleaning;;
  esac
 elif [ -e cleaning ] && [ "$CASE" = cleanup ]; then trace cleaned; rm cleaning; fi
}
case "$CASE" in
 compat) echo compat > "$STATE/pen-mode";;
 ink) echo ink > "$STATE/pen-mode";;
 invalid) echo unknown > "$STATE/pen-mode";;
 active|prepared|upgrade) echo split > "$STATE/pen-mode";;
 boot|boot_cable) touch booting;;
 starting|unknown_hal) touch starting;;
 pending) touch update;;
 dirty) touch cleaning;;
esac
case "$CASE" in
 cable|boot_cable|disable|remove|update|staged|off|replaced|manual|cleanup|active|legacy_plugged) touch typec/port0-partner;;
esac
rc=0
auto_start || rc=$?
wait
[ ! -e locked ] || exit 94
if [ -e "$STATE/auto-error" ]; then cat "$STATE/auto-error"; fi
exit "$rc"
'''


class AutoActivationTests(unittest.TestCase):
    def test_real_upgrade_transaction_or_recovery(self):
        for case in ('success', 'fail', 'ink', 'from_ink'):
            with self.subTest(case=case), tempfile.TemporaryDirectory() as directory:
                result = subprocess.run(['/bin/sh', '-c', UPGRADE, 'test', str(HERE), directory],
                                        env=dict(os.environ, CASE=case), capture_output=True,
                                        text=True, timeout=4)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def run_case(self, case, events, rc=0, message=None):
        with self.subTest(case=case), tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            # macOS lacks /proc. Model the open script inode with a hard link.
            source = (HERE / 'auto.sh').read_text()
            self.assertIn('/proc/self/fd/8', source)
            (root / 'auto.sh').write_text(source.replace('/proc/self/fd/8', './original-script'))
            result = subprocess.run(['/bin/sh', '-c', HARNESS, 'test', str(HERE), directory],
                                    env=dict(os.environ, CASE=case), capture_output=True,
                                    text=True, timeout=4)
            trace = root / 'state' / 'trace'
            self.assertEqual(result.returncode, rc, result.stdout + result.stderr)
            self.assertEqual(trace.read_text().splitlines() if trace.exists() else [], events,
                             result.stdout + result.stderr)
            if message:
                self.assertIn(message, result.stdout)
            self.assertEqual((root / 'state/auto-error').exists(),
                             case in ('invalid', 'failure', 'dirty', 'unknown_hal'))

    def test_first_install_and_upgrade(self):
        for case in ('fresh', 'upgrade'):
            self.run_case(case, ['activate:split'], message='已准备')
        self.run_case('boot', ['booted', 'activate:split'])
        self.run_case('boot_cable', ['booted', 'waiting', 'activate:split'])

    def test_unplug_and_cleanup(self):
        self.run_case('cable', ['waiting', 'activate:split'], message='已安排自动启用')
        self.run_case('cleanup', ['waiting', 'cleaned', 'activate:split'])
        self.run_case('dirty', [])

    def test_wait_for_factory_startup_but_never_modify_an_unknown_service(self):
        self.run_case('starting', ['settled', 'activate:split'])
        self.run_case('unknown_hal', [])

    def test_manual_preference_is_read_again_after_waiting(self):
        self.run_case('compat', ['activate:compat'])
        self.run_case('ink', ['activate:ink'])
        self.run_case('manual', ['waiting', 'activate:compat'])
        self.run_case('invalid', [], 1, '无法确认上次选择')

    def test_current_or_staged_module_does_nothing(self):
        self.run_case('active', [], message='已加载')
        self.run_case('prepared', [], message='已准备')
        self.run_case('pending', [])

    def test_cancelled_waiters_never_switch(self):
        for case in ('disable', 'remove', 'update', 'staged', 'off', 'replaced'):
            self.run_case(case, ['waiting'])

    def test_rejections_and_rollback_are_not_retried(self):
        self.run_case('rejected', [], 1)
        self.run_case('failure', ['activate:split'], 1, '回退未确认')

    def test_previous_firmware_retains_compatibility_path(self):
        self.run_case('legacy', ['svid:apply', 'legacy'])
        self.run_case('legacy_plugged', ['waiting', 'svid:apply', 'legacy'])
        self.run_case('unsupported', ['unsupported'], 1, '已保留系统原状')


if __name__ == '__main__':
    unittest.main()
