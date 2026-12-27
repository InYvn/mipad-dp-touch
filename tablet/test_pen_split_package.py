#!/usr/bin/env python3
"""Exercise the install hook and verify the retained runtime manifest."""
import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import zipfile


def check_installer(root):
    script = r'''
rm() { :; }  # Do not touch the host's /data/adb.
set_perm_recursive() { :; }
set_perm() { printf 'perm=%s %s\n' "${1##*/}" "$4"; }
ui_print() { printf '%s\n' "$*"; }
getprop() { printf 'unexpected install-time getprop: %s\n' "$*" >&2; return 1; }
sha256sum() { printf 'unexpected install-time sha256sum\n' >&2; return 1; }
. "$MODPATH/customize.sh"
printf 'hot_install=%s\n' "${MODULE_HOT_INSTALL_REQUEST:-false}"
printf 'hot_run=%s\n' "${MODULE_HOT_RUN_SCRIPT:-none}"
'''
    for hot in (None, 'false', 'true'):
        env = dict(os.environ, MODPATH=str(root))
        env.pop('KSU_HAS_HOT_INSTALL', None)
        if hot is not None:
            env['KSU_HAS_HOT_INSTALL'] = hot
        env.pop('MODULE_HOT_INSTALL_REQUEST', None)
        env.pop('MODULE_HOT_RUN_SCRIPT', None)
        result = subprocess.run(['/bin/sh', '-c', script], env=env,
                                capture_output=True, text=True, check=True, timeout=5)
        if result.stderr or '未审计' in result.stdout:
            raise AssertionError('Installer consulted the device profile:\n' + result.stdout + result.stderr)
        expected = {'hot_install=true', 'hot_run=service.sh',
                    'perm=service.sh 0755', 'perm=action.sh 0755',
                    'perm=uninstall.sh 0755', 'perm=hal-patch 0755'}
        if (root / 'mic.sh').exists():
            expected.update({'perm=mic.sh 0755', 'perm=usb-writer 0755'})
            if (root / 'bin/usb-listener').exists():
                expected.add('perm=usb-listener 0755')
            if '自动提供 USB 麦克风' not in result.stdout or 'USB 麦克风默认关闭' in result.stdout:
                raise AssertionError('Installer must explain automatic USB input and Mac opt-in')
        if not expected.issubset(result.stdout.splitlines()) or '无需打开模块页' not in result.stdout:
            raise AssertionError('Missing live activation request or executable:\n' + result.stdout)
        if ('已请求热安装' in result.stdout) != (hot == 'true'):
            raise AssertionError('Do not promise hot installation on legacy managers')


def check_action(root):
    # Do not enter the Android-specific namespace setup on the build host.
    script = (root / 'action.sh').read_text()
    dispatch = script[script.index('\ncase "${1:'):]
    hooks = r'''
set -eu
act_status() { echo status; }
with_activation_lock() { printf '%s %s\n' "$1" "$2"; }
'''
    modes = ['split', 'ink', 'compat']
    handler = 'activate'
    if (root / 'mic.sh').exists():
        handler = 'act_select'
        modes += ['mic', 'inkmic', 'touch', 'pen', 'mic-on', 'mic-off']
    variants = [([mode], 0, f'{handler} {mode}') for mode in modes]
    for argv, code, expected in (*variants, ([], 0, 'status'), (['status'], 0, 'status'),
                                 (['other'], 64, ''), (['mic-on-extra'], 64, '')):
        result = subprocess.run(['/bin/sh', '-c', hooks + dispatch, 'test', *argv],
                                capture_output=True, text=True, timeout=3)
        if result.returncode != code or result.stdout.strip() != expected:
            raise AssertionError('Unexpected manager action: ' + repr(argv) + result.stdout + result.stderr)


def check(package):
    sha = shutil.which('sha256sum') or shutil.which('shasum')
    if not sha:
        raise RuntimeError('sha256sum or shasum is required')
    command = [sha] if Path(sha).name == 'sha256sum' else [sha, '-a', '256']
    with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(package) as archive:
        root = Path(tmp)
        archive.extractall(root)
        props = dict(line.split('=', 1) for line in (root / 'module.prop').read_text().splitlines())
        if props['id'] != 'mipad_dptouch_fullsplit_local':
            raise AssertionError('Existing installations must be upgradable in place')
        if re.fullmatch(r'\d+\.\d+\.\d+', props['version']):
            major, minor, patch = map(int, props['version'].split('.'))
            if int(props['versionCode']) != major*10000 + minor*100 + patch:
                raise AssertionError('Version code must follow the release version')
        desc = props['description']
        if (not all(word in desc for word in ('DP-in', 'Mac', '触控', '笔', '悬浮键盘')) or
                re.search(r'test\d|\d+\.\d+\.\d+|热重启|待更新|上次选择|拔线', desc)):
            raise AssertionError('The module summary must describe the product, not an update')
        check_installer(root)
        check_action(root)
        (root / 'customize.sh').unlink()
        subprocess.run([*command, '-c', 'files.sha256'], cwd=root, check=True)
        manifest = (root / 'files.sha256').read_text(encoding='ascii').splitlines()
        listed = [line.split('  ', 1)[1] for line in manifest]
        installed = set(archive.namelist()) - {'files.sha256', 'customize.sh'}
        if not {'service.sh', 'auto.sh', 'activation.sh'} <= installed:
            raise AssertionError('Missing automatic activation scripts')
        if len(listed) != len(installed) or set(listed) != installed:
            raise AssertionError('Runtime manifest must cover every retained member exactly once')
        if int(props["versionCode"]) >= 20601:
            assert {'bin/classes.dex', 'bin/usb-listener', 'lib/libmic-source.so'} <= installed
            assert not any(k.endswith('.apk') or k.endswith('/adb') for k in installed)
            for name in ('bin/classes.dex', 'bin/usb-listener', 'lib/libmic-source.so'):
                blob = archive.read(name)
                assert b'/data/local/tmp' not in blob and b'/system/bin/su' not in blob
                expected = 0o755 if name == 'bin/usb-listener' else 0o644
                assert (archive.getinfo(name).external_attr >> 16) & 0o777 == expected
            assert b'AAudio' not in archive.read('bin/usb-listener')
            assert b'AAudio' in archive.read('lib/libmic-source.so')
            assert b'LMicSession;' in archive.read('bin/classes.dex')
            assert b'hid.mipad_mic' in archive.read('bin/usb-listener')
            assert b'usb-listener' in archive.read('activation.sh')
        if 'mic.sh' in installed:
            for name in ('bin/usb-writer', 'mic.sh', 'lib/fullsplit-pen-mic.so', 'lib/fullsplit-pen-guard-mic.so'):
                expected = 0o644 if name.endswith('.so') else 0o755
                assert (archive.getinfo(name).external_attr >> 16) & 0o777 == expected
                data = (root / name).read_bytes()
                if name.endswith('.so'):
                    assert b'MipadUsbMic\0' in data and b'MipadPenSplit\0' in data
                    assert (b'MipadPenGuard\0' in data) == ('-guard-' in name)
                assert b'AAudio' not in data
        for name in ('lib/fullsplit-pen-split.so', 'lib/fullsplit-pen-guard.so', 'lib/fullsplit-v4.so'):
            lib = root / name
            assert b'MipadUsbMic\0' not in lib.read_bytes()
            if (b'MipadPenGuard\0' in lib.read_bytes()) != name.endswith('-guard.so'):
                raise AssertionError('Pen priority must be confined to the opt-in build')
            lib.unlink()
            result = subprocess.run([*command, '-c', 'files.sha256'], cwd=root, capture_output=True)
            if not result.returncode:
                raise AssertionError('Manifest accepted a missing runtime DSO')
            archive.extract(name, root)
    print('PASS: no activation from staging, hot installation runs service.sh, '
          'installer cleanup accepted, missing runtime DSO rejected')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('package', type=Path)
    check(parser.parse_args().package)
