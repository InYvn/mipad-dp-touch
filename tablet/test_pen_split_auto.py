#!/usr/bin/env python3
"""Run the real boot/hot-install dispatcher without touching a live device."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

HERE = Path(__file__).resolve().parent / 'module_svid'

# Simulate stock firmware or a known bind pair in an isolated directory.
# Run the actual auto dispatcher, staging, transaction, rollback and save.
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
printf microphone > "$MODDIR/lib/fullsplit-pen-mic.so"
printf protectedmic > "$MODDIR/lib/fullsplit-pen-guard-mic.so"
printf compat > "$MODDIR/lib/fullsplit-v4.so"
saved=split; desired=mic
case "$CASE" in
 ink|old_guard) saved=ink; desired=inkmic;;
 old_mic) saved=mic; desired=mic;;
 old_inkmic) saved=inkmic; desired=inkmic;;
 mic|inkmic) saved=$CASE; desired=$CASE;;
 from_mic|from_inkmic) touch "$STATE/usb-mic-off"; desired=split;;
 disabled_ink) saved=ink; desired=ink; touch "$STATE/usb-mic-off";;
esac
if [ "$CASE" = stock ]; then
 hal=; lib=
 PATCH=mock_patch
 mock_patch() { printf patched > "$2"; }
else
 echo "$saved" > "$STATE/pen-mode"
fi
act_preflight() { return 0; }
auto_current() { return 0; }
act_disconnected() { return 0; }
act_snapshot() { echo stopped; }
pen_split_profile_check() { return 0; }
getprop() {
 if [ "$1" = ro.build.version.incremental ]; then echo OS4.0.100.1.XBMCNXM; else echo 1; fi
}
entry() { if owned; then echo 123; fi; }
owned() { [ "$CASE" != stock ] || [ -e "$STATE/applied" ]; }
run_locked() { [ "$1" = apply ] && touch "$STATE/applied"; }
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
   elif [ "$lib" = "$prior/dso.so" ] && { [ "$CASE" = from_ink ] || [ "$CASE" = old_guard ]; }; then echo guard
   elif [ "$lib" = "$prior/dso.so" ] && [ "$CASE" = old_mic ]; then echo 1d2c508fb897d58d2aa3ac522914229b5f11bd29ec105b89caebc37522c862f7
   elif [ "$lib" = "$prior/dso.so" ] && [ "$CASE" = old_inkmic ]; then echo ec3eacb5a57ca817b4b628675cb41638e96993d7c6700512bac52d6a758c2e0a
   elif [ "$lib" = "$prior/dso.so" ] && [ "$CASE" = from_mic ]; then echo microphone
   elif [ "$lib" = "$prior/dso.so" ] && [ "$CASE" = from_inkmic ]; then echo protectedmic
   elif [ "$lib" = "$prior/dso.so" ] && { [ "$CASE" = ink ] || [ "$CASE" = old_split ]; }; then echo candidate
   elif [ "$lib" = "$prior/dso.so" ]; then echo 1c124937e8315228c8dfb96f01485a29266838aa38d78285c2c1ef3d22ec8ae4
   else cat "$lib"; fi;;
  "$MODDIR"/lib/*) cat "$1";;
  "$LIBDIR"/act.*/hal-patched) [ "$(cat "$1")" = patched ] && echo "$ACT_PATCHED";;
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
if [ "$CASE" = stock ]; then
 [ "$hal" != "$prior/hal-patched" ] && [ -f "$hal" ] && [ -e "$STATE/applied" ] || exit 97
else
 [ "$hal" = "$prior/hal-patched" ] && [ -f "$hal" ] || exit 88
fi
if [ "$CASE" = fail ]; then
 [ "$rc" = 1 ] && [ "$lib" = "$prior/dso.so" ] && [ -f "$lib" ] || exit 89
 [ "$(cat "$STATE/pen-mode")" = "$saved" ] && [ ! -e "$STATE/usb-mic-off" ] || exit 96
 grep -q '挂载新库.*已恢复' "$STATE/auto-error" || exit 90
else
 [ "$rc" = 0 ] && [ "$lib" != "$prior/dso.so" ] && act_prepared "$desired" || exit 91
 cmp "$lib" "$(act_dso "$desired")"
 if [ "$desired" = ink ]; then act_status | grep -q '笔优先双接口已准备' || exit 94; fi
 case "$desired" in mic|inkmic) act_status | grep -q 'USB 麦克风已准备' || exit 95;; esac
 [ "$CASE" = stock ] || [ ! -e "$prior/dso.so" ] || exit 92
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
getprop() {
 if [ "$1" = ro.build.version.incremental ]; then
  case "$CASE" in
   other_*) echo unknown;;
   *) echo OS4.0.100.1.XBMCNXM;;
  esac
 elif [ -e booting ]; then echo 0; else echo 1; fi
}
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
act_mode_ready() { [ "$1" = mic ] && { [ "$CASE" = active ] || [ "$CASE" = prepared ]; }; }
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
   later_off) touch "$STATE/usb-mic-off";;
   cleanup) touch cleaning;;
  esac
 elif [ -e cleaning ] && [ "$CASE" = cleanup ]; then trace cleaned; rm cleaning; fi
}
case "$CASE" in
 compat) echo compat > "$STATE/pen-mode";;
 ink|other_ink) echo ink > "$STATE/pen-mode";;
 other_inkmic) echo inkmic > "$STATE/pen-mode";;
 other_mic) echo mic > "$STATE/pen-mode";;
 disabled) echo split > "$STATE/pen-mode"; touch "$STATE/usb-mic-off";;
 disabled_ink) echo ink > "$STATE/pen-mode"; touch "$STATE/usb-mic-off";;
 stale) echo inkmic > "$STATE/pen-mode"; touch "$STATE/usb-mic-off";;
 broken_flag) ln -s absent "$STATE/usb-mic-off";;
 invalid_link) ln -s absent "$STATE/pen-mode";;
 empty) touch "$STATE/pen-mode";;
 invalid) echo unknown > "$STATE/pen-mode";;
 active|prepared) echo mic > "$STATE/pen-mode";;
 upgrade|cable) echo split > "$STATE/pen-mode";;
 boot|boot_cable) touch booting;;
 starting|unknown_hal) touch starting;;
 pending) touch update;;
 dirty) touch cleaning;;
esac
case "$CASE" in
 cable|boot_cable|disable|remove|update|staged|off|replaced|manual|later_off|cleanup|active|legacy_plugged) touch typec/port0-partner;;
esac
rc=0
auto_start || rc=$?
wait
[ ! -e locked ] || exit 94
if [ -e "$STATE/auto-error" ]; then cat "$STATE/auto-error"; fi
exit "$rc"
'''


# Exercise the real selector, activation gates, persistent files and reboot
# resolver. The fixture only replaces the physical service and mount calls.
PREFERENCES = r'''
set -eu
. "$1/activation.sh"
. "$1/auto.sh"
STATE=$2
FW=OS4.0.100.1.XBMCNXM
getprop() { if [ "$1" = ro.build.version.incremental ]; then echo "$FW"; else echo 1; fi; }
act_preflight() { return 0; }
auto_current() { return 0; }
pen_split_profile_check() { return 0; }
act_snapshot() { echo stopped; }
act_disconnected() { [ ! -e "$STATE/connected" ]; }
act_mode_ready() { [ "$(act_saved_mode)" = "$1" ] && [ -e "$STATE/pen-mode" ]; }
act_loaded() { ! act_disconnected && act_mode_ready "$1"; }
act_stage() { :; }
act_stop() { :; }
act_install() { [ ! -e "$STATE/fail" ]; }
act_cleanup() { :; }
act_restore() { echo restored >> "$STATE/restored"; }
mv() {
 if [ -e "$STATE/bad-save" ] && [ "$3" = "$STATE/pen-mode" ]; then return 1; fi
 command mv "$@"
}
expect() {
 [ "$(act_saved_mode)" = "$1" ] || exit 80
 if [ "$2" = off ]; then [ -f "$STATE/usb-mic-off" ] || exit 81
 else [ ! -e "$STATE/usb-mic-off" ] || exit 82; fi
}
select_mode() (act_select "$1")
reboot() (auto_try)
reboot
expect mic on
select_mode pen
expect inkmic on
touch "$STATE/connected"
if select_mode mic-off; then exit 83; fi
expect inkmic on
rm -f "$STATE/connected"
touch "$STATE/fail"
if select_mode mic-off; then exit 84; fi
expect inkmic on
rm -f "$STATE/fail"
touch "$STATE/bad-save"
if select_mode mic-off; then exit 85; fi
expect inkmic on
rm -f "$STATE/bad-save"
select_mode mic-off
expect ink off
select_mode touch
reboot
expect split off
select_mode pen
reboot
expect ink off
select_mode compat
reboot
expect compat off
if select_mode mic-on; then exit 86; fi
expect compat off
select_mode pen
expect ink off
FW=unknown
if select_mode mic-on; then exit 87; fi
expect ink off
FW=OS4.0.100.1.XBMCNXM
touch "$STATE/bad-save"
if select_mode mic-on; then exit 88; fi
expect ink off
rm -f "$STATE/bad-save"
select_mode mic-on
reboot
expect inkmic on
select_mode touch
expect mic on
# Old WebUI commands specify both preferences explicitly.
select_mode ink
reboot
expect ink off
select_mode mic
expect mic on
select_mode split
expect split off
select_mode inkmic
expect inkmic on
# An explicit opt-out is remembered even when an older module left
# the same non-mic library prepared and no new mount is necessary.
echo split > "$STATE/pen-mode"
select_mode mic-off
reboot
expect split off
select_mode mic-on
expect mic on
if select_mode invalid; then exit 89; fi
expect mic on
[ "$(wc -l < "$STATE/restored")" -eq 3 ] || exit 90
'''


class AutoActivationTests(unittest.TestCase):
    def test_preferences_are_independent_and_only_saved_after_success(self):
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run(['/bin/sh', '-c', PREFERENCES, 'test', str(HERE), directory],
                                    capture_output=True, text=True, timeout=8)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertFalse(list(Path(directory).glob('.pen-mode.*')))

    def test_real_upgrade_transaction_or_recovery(self):
        for case in ('stock', 'old_split', 'old_guard', 'old_mic', 'old_inkmic', 'success', 'fail', 'ink', 'from_ink',
                     'mic', 'inkmic', 'from_mic', 'from_inkmic', 'disabled_ink'):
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
                             case in ('invalid', 'invalid_link', 'empty', 'failure', 'dirty', 'unknown_hal'))

    def test_first_install_and_upgrade(self):
        for case in ('fresh', 'upgrade'):
            self.run_case(case, ['activate:mic'], message='已准备')
        self.run_case('boot', ['booted', 'activate:mic'])
        self.run_case('boot_cable', ['booted', 'waiting', 'activate:mic'])

    def test_other_split_firmware_never_adds_a_microphone(self):
        for case in ('other_fresh', 'other_mic'):
            self.run_case(case, ['activate:split'])
        for case in ('other_ink', 'other_inkmic'):
            self.run_case(case, ['activate:ink'])

    def test_remember_disabled_interface(self):
        for case in ('disabled', 'broken_flag'):
            self.run_case(case, ['activate:split'])
        for case in ('disabled_ink', 'stale'):
            self.run_case(case, ['activate:ink'])
        self.run_case('later_off', ['waiting', 'activate:split'])

    def test_unplug_and_cleanup(self):
        self.run_case('cable', ['waiting', 'activate:mic'], message='已安排自动启用')
        self.run_case('cleanup', ['waiting', 'cleaned', 'activate:mic'])
        self.run_case('dirty', [])

    def test_wait_for_factory_startup_but_never_modify_an_unknown_service(self):
        self.run_case('starting', ['settled', 'activate:mic'])
        self.run_case('unknown_hal', [])

    def test_manual_preference_is_read_again_after_waiting(self):
        self.run_case('compat', ['activate:compat'])
        self.run_case('ink', ['activate:inkmic'])
        self.run_case('manual', ['waiting', 'activate:compat'])
        for case in ('invalid', 'empty', 'invalid_link'):
            self.run_case(case, [], 1, '无法确认上次选择')

    def test_current_or_staged_module_does_nothing(self):
        self.run_case('active', [], message='已加载')
        self.run_case('prepared', [], message='已准备')
        self.run_case('pending', [])

    def test_cancelled_waiters_never_switch(self):
        for case in ('disable', 'remove', 'update', 'staged', 'off', 'replaced'):
            self.run_case(case, ['waiting'])

    def test_rejections_and_rollback_are_not_retried(self):
        self.run_case('rejected', [], 1)
        self.run_case('failure', ['activate:mic'], 1, '回退未确认')

    def test_previous_firmware_retains_compatibility_path(self):
        self.run_case('legacy', ['svid:apply', 'legacy'])
        self.run_case('legacy_plugged', ['waiting', 'svid:apply', 'legacy'])
        self.run_case('unsupported', ['unsupported'], 1, '已保留系统原状')


if __name__ == '__main__':
    unittest.main()
