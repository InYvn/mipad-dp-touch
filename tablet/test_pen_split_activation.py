#!/usr/bin/env python3
"""Execute the activation state machine against deterministic device stand-ins."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
HARNESS = r'''
. "$1"
act_preflight() { [ "$CASE" != bad ]; }
act_loaded() { { [ "$CASE" = active ] || [ "$CASE" = drifted ]; } && [ "$1" = split ]; }
act_mode_ready() { [ "$CASE" = active ]; }
act_prepared() { [ "$CASE" = already ]; }
act_snapshot() { [ "$CASE" != absent ] && printf '42:170\n' || return 1; }
act_disconnected() {
    case "$CASE" in connected|unknown) return 1;; race) [ "$stopped" = 0 ];; esac
}
act_stage() { echo "stage:$1"; [ "$CASE" != staging ]; }
act_stop() { echo "stop:$1"; stopped=1; [ "$CASE" != timeout ]; }
act_install() { echo "install:$1"; [ "$CASE" != mount ] && [ "$CASE" != rollback ]; }
act_restore() { echo restore; [ "$CASE" != rollback ]; }
act_cleanup() { echo cleanup; }
act_save_mode() { echo "remember:$1"; [ "$CASE" != save ]; }
stopped=0
activate "$MODE"
'''

# Hot install updates the module directory first. Keep the previous file
# mounted in this fixture until the real staging checks have accepted it.
HOT_UPDATE = r'''
set -eu
. "$1"
MODDIR=$2; LIBDIR=$2/mnt; HAL=$2/hal; DSO_TARGET=$2/dso
mkdir -p "$MODDIR/lib" "$LIBDIR"
printf candidate >"$MODDIR/lib/fullsplit-pen-split.so"
act_preflight() { return 0; }
act_loaded() { [ "$CASE" = current ] && [ "$1" = split ]; }
act_mode_ready() { [ "$CASE" = current ]; }
act_prepared() { return 1; }
act_mount_root() {
 [ "$CASE" != foreign ] || return 1
 if [ "$1" = "$HAL" ]; then
  if [ "$CASE" != unpaired ]; then echo "$LIBDIR/hal-patched"; fi
 else
  echo "$LIBDIR/dso.so"
 fi
}
_i_sha() {
 case "$1" in
  "$HAL") if [ "$CASE" = wrong_hal ]; then echo unexpected; else echo "$ACT_PATCHED"; fi;;
  "$DSO_TARGET") echo "$DIGEST";;
  "$MODDIR/lib/fullsplit-pen-split.so") echo new;;
  "$MODDIR/lib/fullsplit-pen-guard.so") echo guard;;
  "$MODDIR/lib/fullsplit-v4.so") echo legacy;;
  *) return 1;;
 esac
}
mountpoint() { return 0; }
stat() { echo tmpfs; }
chcon() { :; }
mount() { exit 74; }
umount() { exit 74; }
_i_ours() { cmp "$1" "$2"; }
act_status
if [ "$CASE" != current ]; then
 act_stage split || exit 3
 [ "$ACT_OLD_LIB_SHA" = "$DIGEST" ]
 cmp "$ACT_STAGE/dso.so" "$MODDIR/lib/fullsplit-pen-split.so"
 echo staged
fi
'''

# Run the actual mount/restore implementation with a simulated namespace.
MOUNTS = r'''
set -u
. "$1"
HAL=/target/hal; DSO_TARGET=/target/dso; ACT_STAGE=/stage
ACT_OLD_HAL=/previous/hal-patched; ACT_OLD_LIB=/previous/dso.so; ACT_OLD_LIB_SHA=mounted
hal="$ACT_OLD_HAL"; lib="$ACT_OLD_LIB"
entry() { echo 123; }
owned() { return 0; }
act_disconnected() { return 0; }
act_snapshot() { echo stopped; }
act_mount_root() {
 # Like the real function, a verified path has a trailing newline.
 # A failed lookup must never be confused with a verified absent mount.
 [ "$CASE" != unknown_mount ] || return 1
 if [ "$1" = "$HAL" ]; then
  if [ -n "$hal" ]; then printf '%s\n' "$hal"; fi
 else
  if [ "$CASE" = moved_lib ]; then echo /other/dso.so
  elif [ -n "$lib" ]; then printf '%s\n' "$lib"; fi
 fi
}
_i_sha() { case "$1" in
 "$HAL") if [ "$CASE" = changed_hal ]; then echo unexpected; elif [ -n "$hal" ]; then echo "$ACT_PATCHED"; else echo "$ACT_STOCK"; fi;;
 "$DSO_TARGET") if [ "$CASE" = changed_lib ]; then echo unexpected; elif [ -z "$lib" ]; then echo "$ACT_STOCK_LIB"; else echo mounted; fi;;
 *) return 1;;
 esac; }
_i_ours() { [ "$lib" = "$2" ]; }
_i_maps_original() { return 1; }
umount() { case "$1" in
 "$HAL") echo unmount:hal; hal=;;
 "$DSO_TARGET") [ -z "$hal" ] || exit 77; echo unmount:dso; lib=;;
 *) exit 77;;
 esac; }
mount() { [ "$1" = --bind ] || exit 77; case "$3" in
 "$HAL") [ -n "$lib" ] || exit 77; echo "hal:$2"; hal=$2;;
 "$DSO_TARGET") [ -z "$hal" ] || exit 77; echo "dso:$2";
   [ "$CASE" != fail_bind ] || [ "$2" != /stage/dso.so ] || return 1; lib=$2;;
 *) exit 77;;
 esac; }
if act_install split; then
 [ "$hal:$lib" = "$ACT_OLD_HAL:/stage/dso.so" ] || exit 1
 if [ "$CASE" = restore_after_install ]; then
  act_restore && [ "$hal:$lib" = "$ACT_OLD_HAL:$ACT_OLD_LIB" ] || exit 1
 else
  [ "$CASE" = success ] || exit 1
 fi
elif [ "$CASE" = changed_hal ] || [ "$CASE" = changed_lib ] || [ "$CASE" = unknown_mount ] || [ "$CASE" = moved_lib ]; then
 [ "$hal:$lib" = "$ACT_OLD_HAL:$ACT_OLD_LIB" ] || exit 1
else
 [ "$CASE" = fail_bind ] && act_restore && [ "$hal:$lib" = "$ACT_OLD_HAL:$ACT_OLD_LIB" ] || exit 1
fi
'''


class ActivationTests(unittest.TestCase):
    def test_read_only_status_during_startup_and_on_legacy_firmware(self):
        script = r'''
set -eu
. "$1/activation.sh"
MODDIR=$1; ACT_TYPEC=$2; STATE=$2; PATCH=$1/bin/hal-patch
HAL=hal; DSO_TARGET=target; DSO=compat
act_module_current() { [ "$CASE" != staged ]; }
act_auto_running() { case "$CASE" in boot|cable) return 0;; *) return 1;; esac; }
id() { if [ "$1" = -u ]; then echo 0; else echo u:r:ksu:s0; fi; }
getenforce() { echo Enforcing; }
getprop() { echo 1; }
global_check() { return 0; }
pen_split_profile_check() { return 1; }
profile_check() { [ "$CASE" != unknown ]; }
sha256sum() { return 0; }
entry() { echo 42; }
owned() { return 0; }
act_mount_root() { echo "ours/$1"; }
_i_ours() { [ "$CASE" != other ]; }
interposer_hal_state() { echo "$CASE"; }
act_status
'''
        for case, code, message in (
            ('boot', 0, '正在自动启用，请稍候'), ('cable', 0, '拔线后会自动切换'),
            ('staged', 1, '待更新'), ('unknown', 1, '固件不匹配'),
            ('stopped', 0, '兼容模式，已准备'), ('active:12', 0, '兼容模式，模块已加载'),
            ('pending:12', 0, '尚未确认加载'), ('other', 0, '未确认模块已加载'),
        ):
            with self.subTest(case=case), tempfile.TemporaryDirectory() as folder:
                if case == 'cable':
                    (Path(folder) / 'port0-partner').touch()
                before = list(Path(folder).iterdir())
                result = subprocess.run(['/bin/sh', '-c', script, 'test', str(HERE / 'module_svid'), folder],
                                        env=dict(os.environ, CASE=case), capture_output=True, text=True, timeout=3)
                self.assertEqual(result.returncode, code, result.stdout + result.stderr)
                self.assertIn(message, result.stdout)
                self.assertEqual(list(Path(folder).iterdir()), before)

    def check(self, case, mode, success, ops, msg=None):
        env = dict(os.environ, CASE=case, MODE=mode)
        result = subprocess.run(['/bin/sh', '-c', HARNESS, 'test',
                                 str(HERE / 'module_svid' / 'activation.sh')],
                                env=env, capture_output=True, text=True, timeout=3)
        self.assertEqual(result.returncode == 0, success, result.stdout + result.stderr)
        actual = [line for line in result.stdout.splitlines() if line.isascii()]
        self.assertEqual(actual, ops, result.stdout + result.stderr)
        if msg:
            self.assertIn(msg, result.stdout + result.stderr)

    def test_preflight_rejection_does_not_write(self):
        self.check('bad', 'split', False, [])

    def test_hot_update_from_verified_split_versions(self):
        release = '1c124937e8315228c8dfb96f01485a29266838aa38d78285c2c1ef3d22ec8ae4'
        for case, digest, rc, message in (
            ('old', release, 0, '仍挂载旧版 2.4.1'),
            ('old', '7aeec2a0fa149894e64271192e023c033d6608a74d7ad889a6cdbe99e7e30f36', 0, '仍挂载旧版 2.4.0'),
            ('old', 'ebf4f2345e5d8397afdad65fad75b5ba428a61651bcbe3d90f1077ec1a88b2aa', 0, '5f87fcf'),
            ('old', '640611aea891fd69f595334b291accfdff662e8b8f2892e0315c256c37f1721d', 0, 'bc02b2a'),
            ('old', '034b11a3aa82c95d8aafc3c0fdb246201c522e00960cd8da50f33e5ea0e07f13', 0, '2.4.2-test1'),
            ('current', 'new', 0, '当前版本的双接口模块已加载'),
            ('unknown', release[:-1] + '5', 3, '未确认模块已加载'),
            ('unpaired', release, 3, '未确认模块已加载'),
            ('wrong_hal', release, 3, '未确认模块已加载'),
            ('foreign', release, 3, '未确认模块已加载'),
        ):
            with self.subTest(case=case, digest=digest), tempfile.TemporaryDirectory() as folder:
                cmd = ['/bin/sh', '-c', HOT_UPDATE, 'test', str(HERE / 'module_svid/activation.sh'), folder]
                result = subprocess.run(cmd, env=dict(os.environ, CASE=case, DIGEST=digest),
                                        capture_output=True, text=True, timeout=3)
                self.assertEqual(result.returncode, rc, result.stdout + result.stderr)
                self.assertIn(message, result.stdout)
                self.assertEqual('staged' in result.stdout, case == 'old')
                self.assertEqual(bool(list((Path(folder) / 'mnt').iterdir())), case == 'old')

    def test_connected_or_unknown_does_not_write(self):
        for case in ('connected', 'unknown'):
            self.check(case, 'split', False, [])
            self.check(case, 'ink', False, [])

    def test_active_is_idempotent(self):
        self.check('active', 'split', True, [], '已加载')

    def test_active_mapping_with_drifted_config_is_not_already_applied(self):
        self.check('drifted', 'split', True, ['stage:split', 'stop:42:170', 'install:split', 'remember:split', 'cleanup'], '请接回')

    def test_unknown_process_is_not_stopped(self):
        self.check('absent', 'split', False, [])

    def test_staging_failure_does_not_stop(self):
        self.check('staging', 'split', False, ['stage:split', 'cleanup'])

    def test_stop_timeout_does_not_change_mounts(self):
        self.check('timeout', 'split', False, ['stage:split', 'stop:42:170', 'cleanup'])

    def test_replug_does_not_switch_mounts(self):
        self.check('race', 'split', False, ['stage:split', 'stop:42:170', 'cleanup'])

    def test_install_failure_restores_previous_mounts(self):
        self.check('mount', 'split', False, ['stage:split', 'stop:42:170', 'install:split', 'restore', 'cleanup'])

    def test_rollback_failure_is_not_reported_as_restored(self):
        self.check('rollback', 'split', False, ['stage:split', 'stop:42:170', 'install:split', 'restore', 'cleanup'], '回退未确认')

    def test_preparation_does_not_claim_loaded(self):
        self.check('ok', 'split', True, ['stage:split', 'stop:42:170', 'install:split', 'remember:split', 'cleanup'], '请接回')

    def test_compat_is_explicit_and_reuses_transaction(self):
        self.check('ok', 'compat', True, ['stage:compat', 'stop:42:170', 'install:compat', 'remember:compat', 'cleanup'])

    def test_ink_opt_in_and_rollback(self):
        self.check('ok', 'ink', True, ['stage:ink', 'stop:42:170', 'install:ink', 'remember:ink', 'cleanup'])
        self.check('save', 'ink', False, ['stage:ink', 'stop:42:170', 'install:ink', 'remember:ink', 'restore', 'cleanup'])
        self.check('ok', 'ink-extra', False, [])

    def test_already_prepared_is_idempotent(self):
        self.check('already', 'split', True, [], '请接回')

    def test_preference_write_failure_restores_mounts(self):
        self.check('save', 'split', False, ['stage:split', 'stop:42:170', 'install:split', 'remember:split', 'restore', 'cleanup'])

    def test_actual_cable_gate(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            typec, gadget = base / 'typec', base / 'g1'
            (typec / 'port0').mkdir(parents=True)
            (gadget / 'configs/b.1').mkdir(parents=True)
            (gadget / 'functions').mkdir()
            udc = gadget / 'UDC'
            udc.write_text('\n')
            script = '. "$1"; ACT_TYPEC=$2; ACT_GADGET=$3; act_disconnected'
            command = ['/bin/sh', '-c', script, 'test', str(HERE / 'module_svid/activation.sh'), str(typec), str(gadget)]
            probe = lambda: subprocess.run(command, capture_output=True, timeout=3).returncode
            self.assertEqual(probe(), 0)
            partner = typec / 'port0-partner'
            partner.mkdir()
            self.assertNotEqual(probe(), 0)
            partner.rmdir()
            udc.write_text('cc500000.dwc3\n')
            self.assertNotEqual(probe(), 0)
            udc.write_text('\n')
            link = gadget / 'configs/b.1/function3'
            link.symlink_to('nonexistent')
            self.assertNotEqual(probe(), 0)
            link.unlink()
            udc.unlink()
            self.assertNotEqual(probe(), 0)

    def test_actual_mount_order_and_restore(self):
        for case, expected in (
            ('unknown_mount', []),
            ('moved_lib', []),
            ('changed_hal', []),
            ('changed_lib', []),
            ('success', ['unmount:hal', 'unmount:dso', 'dso:/stage/dso.so', 'hal:/previous/hal-patched']),
            ('fail_bind', ['unmount:hal', 'unmount:dso', 'dso:/stage/dso.so', 'dso:/previous/dso.so', 'hal:/previous/hal-patched']),
            ('restore_after_install', ['unmount:hal', 'unmount:dso', 'dso:/stage/dso.so', 'hal:/previous/hal-patched',
                                       'unmount:hal', 'unmount:dso', 'dso:/previous/dso.so', 'hal:/previous/hal-patched']),
        ):
            with self.subTest(case=case):
                result = subprocess.run(['/bin/sh', '-c', MOUNTS, 'test', str(HERE / 'module_svid' / 'activation.sh')],
                                        env=dict(os.environ, CASE=case), capture_output=True, text=True, timeout=3)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual(result.stdout.splitlines(), expected)

    def test_real_mount_lookup_distinguishes_missing_from_unverified(self):
        # Use the production mountinfo parser and its actual printf output.
        # Supply only a fake /proc/self/mountinfo and inode lookup.
        script = r'''
set -eu
. "$1"
LIBDIR=$2; DSO_TARGET=/target/dso; HAL=/target/hal
awk() { command awk "$1" "$2" "$3" "$LIBDIR/mountinfo"; }
_i_ident() { printf '%s\n' '42:50'; }
for target in "$DSO_TARGET" "$HAL"; do
 if [ "$target" = "$HAL" ]; then name=hal-patched; else name=dso.so; fi
 root=/act.01234567/$name
 path=$LIBDIR$root
 line="5 1 0:42 $root $target rw - tmpfs tmpfs rw"
 : > "$path"
 : > "$LIBDIR/mountinfo"
 act_mount_matches "$target" ""
 if act_mount_matches "$target" "$path"; then exit 1; fi
 printf '%s\n' "$line" > "$LIBDIR/mountinfo"
 act_mount_matches "$target" "$path"
 if act_mount_matches "$target" ""; then exit 2; fi
 if act_mount_matches "$target" "$path.other"; then exit 3; fi
 printf '%s\n' "$line" >> "$LIBDIR/mountinfo"
 if act_mount_matches "$target" ""; then exit 4; fi
 if act_mount_matches "$target" "$path"; then exit 5; fi
 printf '5 1 0:42 /foreign %s rw - tmpfs tmpfs rw\n' "$target" > "$LIBDIR/mountinfo"
 if act_mount_matches "$target" ""; then exit 6; fi
done
'''
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / 'act.01234567').mkdir()
            result = subprocess.run(['/bin/sh', '-c', script, 'test',
                                     str(HERE / 'module_svid/activation.sh'), folder],
                                    capture_output=True, text=True, timeout=3)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_uninstall_handles_owned_busy_library_and_preserves_the_pair_on_failure(self):
        uninstall = (HERE / 'module_svid/uninstall.sh').read_text()
        start = uninstall.index('remove_overlays() {')
        body = uninstall[start:uninstall.index('\nwith_activation_lock remove_overlays', start)]
        script = r'''
. "$1"
HAL=/target/hal; DSO_TARGET=/target/dso; STATE=/test-only
mounted_hal=/previous/hal-patched; mounted_dso=/previous/dso.so
global_check() { return 0; }
act_disconnected() { return 0; }
act_mount_root() { case "$1" in "$HAL") printf '%s' "$mounted_hal";; "$DSO_TARGET") printf '%s' "$mounted_dso";; *) return 1;; esac; }
fail() { printf '%s\n' "$*" >&2; return 1; }
umount() {
 case "$*" in
  "$HAL") echo unmount:hal; mounted_hal=;;
  "$DSO_TARGET") echo busy:dso; return 1;;
  "-l $DSO_TARGET") [ -z "$mounted_hal" ] || return 77; echo detach:dso;
   [ "$1" = -l ] && [ "$MODE" != denied ] || return 1; mounted_dso=;;
  *) return 77;;
 esac
}
mount() {
 [ "$*" = "--bind /previous/hal-patched $HAL" ] && [ "$mounted_dso" = /previous/dso.so ] || return 77
 echo restore:hal; mounted_hal=/previous/hal-patched
}
run_locked() { [ "$1" = restore-none ] && [ -z "$mounted_hal$mounted_dso" ] || return 77; echo restore:svid; }
rm() { echo clear:state; }
'''
        for mode, rc, final in (
            ('busy', 0, ['restore:svid', 'clear:state']),
            ('denied', 1, ['restore:hal']),
        ):
            with self.subTest(mode=mode):
                result = subprocess.run(['/bin/sh', '-c', script + body + '\nremove_overlays\n',
                                         'test', str(HERE / 'module_svid/activation.sh')],
                                        env=dict(os.environ, MODE=mode),
                                        capture_output=True, text=True, timeout=3)
                self.assertEqual(result.returncode, rc, result.stdout + result.stderr)
                self.assertEqual(result.stdout.splitlines(),
                                 ['unmount:hal', 'busy:dso', 'detach:dso', *final])


if __name__ == '__main__':
    unittest.main()
