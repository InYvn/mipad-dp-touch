#!/usr/bin/env python3
"""Exercise the install hook and verify the retained runtime manifest."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import zipfile


def check_installer(root):
    script = r'''
rm() { :; }  # Do not touch the host's /data/adb.
set_perm_recursive() { :; }
set_perm() { :; }
ui_print() { printf '%s\n' "$*"; }
getprop() { printf 'unexpected install-time getprop: %s\n' "$*" >&2; return 1; }
sha256sum() { printf 'unexpected install-time sha256sum\n' >&2; return 1; }
. "$MODPATH/customize.sh"
printf 'hot_install=%s\n' "${MODULE_HOT_INSTALL_REQUEST:-false}"
printf 'hot_run=%s\n' "${MODULE_HOT_RUN_SCRIPT:-none}"
'''
    for hot in ('false', 'true'):
        env = dict(os.environ, MODPATH=str(root), KSU_HAS_HOT_INSTALL=hot)
        env.pop('MODULE_HOT_INSTALL_REQUEST', None)
        env.pop('MODULE_HOT_RUN_SCRIPT', None)
        result = subprocess.run(['/bin/sh', '-c', script], env=env,
                                capture_output=True, text=True, check=True, timeout=5)
        if result.stderr or '未审计' in result.stdout:
            raise AssertionError('Installer consulted the device profile:\n' + result.stdout + result.stderr)
        if f'hot_install={hot}' not in result.stdout.splitlines():
            raise AssertionError('Installer changed the hot install request:\n' + result.stdout)
        script_name = 'service.sh' if hot == 'true' else 'none'
        if f'hot_run={script_name}' not in result.stdout.splitlines():
            raise AssertionError('Incorrect live install entry point:\n' + result.stdout)


def check(package):
    sha = shutil.which('sha256sum') or shutil.which('shasum')
    if not sha:
        raise RuntimeError('sha256sum or shasum is required')
    command = [sha] if Path(sha).name == 'sha256sum' else [sha, '-a', '256']
    with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(package) as archive:
        root = Path(tmp)
        archive.extractall(root)
        check_installer(root)
        (root / 'customize.sh').unlink()
        subprocess.run([*command, '-c', 'files.sha256'], cwd=root, check=True)
        manifest = (root / 'files.sha256').read_text(encoding='ascii').splitlines()
        listed = [line.split('  ', 1)[1] for line in manifest]
        installed = set(archive.namelist()) - {'files.sha256', 'customize.sh'}
        if not {'service.sh', 'auto.sh', 'activation.sh'} <= installed:
            raise AssertionError('Missing automatic activation scripts')
        if len(listed) != len(installed) or set(listed) != installed:
            raise AssertionError('Runtime manifest must cover every retained member exactly once')
        for name in ('lib/fullsplit-pen-split.so', 'lib/fullsplit-pen-guard.so', 'lib/fullsplit-v4.so'):
            lib = root / name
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
