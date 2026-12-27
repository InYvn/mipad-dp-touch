#!/usr/bin/env python3
"""Build a local KernelSU ZIP from module_svid, a fresh DSO, and verified v2.2.5 fallback."""
import argparse
import hashlib
from pathlib import Path
import re
import stat
import struct
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
BASE_SHA = '03aef66fff78f290250ad0cbc7b1d5a7aee5c14353e628a2799b5f7bb44c67be'
PATCH_SHA = '6ad15e8129fcd9a98809b7bf31821c685be5aa8898ecdc51d65e73fa2dc6a613'
LEGACY_SHA = '4a7eda77814e38c4fbd82cd414061049f5e84466c7bd614c26c9d163e920fc57'
SOURCE = ('action.sh', 'activation.sh', 'auto.sh', 'bin/hal-patch', 'common.sh', 'customize.sh', 'interposer.sh',
          'module.prop', 'profile.sh', 'service.sh', 'skip_mount', 'uninstall.sh', 'mic.sh',
          'webroot/index.html', 'webroot/ui.js')
INSTALL_ONLY = {'customize.sh'}  # KernelSU removes it after installation.


def sha(data):
    return hashlib.sha256(data).hexdigest()


def require_arm64_dso(data):
    if (len(data) < 64 or data[:6] != b'\x7fELF\x02\x01' or
            struct.unpack_from('<HH', data, 16) != (3, 183)):
        raise ValueError('Expected an ELF64 AArch64 shared object')


def module_files(dso, legacy):
    """Expected runtime and installer, shared with the complete kit verifier."""
    if sha(legacy) != LEGACY_SHA:
        raise ValueError('Unexpected legacy v4 DSO')
    candidate = dso.read_bytes()
    require_arm64_dso(candidate)
    if candidate == legacy or b'MipadPenSplit\0' not in candidate or b'MipadPenGuard\0' in candidate:
        raise ValueError('Candidate is not a split build')
    guard = dso.with_name('fullsplit-pen-guard.so').read_bytes()
    require_arm64_dso(guard)
    if b'MipadPenGuard\0' not in guard or b'MipadPenSplit\0' not in guard:
        raise ValueError('Expected the separate pen-priority split build')
    contents = {name: (HERE / 'module_svid' / name).read_bytes() for name in SOURCE}
    if sha(contents['bin/hal-patch']) != PATCH_SHA:
        raise ValueError('Unexpected change to the v2.2.5 HAL patcher')
    versions = re.findall(rb'^version=([^\n]*)$', contents['module.prop'], re.M)
    if len(versions) != 1 or not re.fullmatch(rb'\d+\.\d+\.\d+(?:-test\d+)?', versions[0]):
        raise ValueError('Expected exactly one version X.Y.Z or X.Y.Z-testN')
    contents['lib/fullsplit-v4.so'] = legacy
    contents['lib/fullsplit-pen-split.so'] = candidate
    contents['lib/fullsplit-pen-guard.so'] = guard
    for name, guarded in (('fullsplit-pen-mic.so', False), ('fullsplit-pen-guard-mic.so', True)):
        data = dso.with_name(name).read_bytes()
        require_arm64_dso(data)
        if (b'MipadUsbMic\0' not in data or b'MipadPenSplit\0' not in data or b'hid.mipad_mic' not in data or
                (b'MipadPenGuard\0' in data) != guarded):
            raise ValueError('Wrong USB microphone build for ' + name)
        contents['lib/' + name] = data
    if b'MipadUsbMic\0' in candidate or b'MipadUsbMic\0' in guard:
        raise ValueError('HID-only fallback libraries must not expose USB audio')
    writer = dso.with_name('usb-writer').read_bytes()
    require_arm64_dso(writer)  # Android position-independent executable
    if b'Playback Rate\0' not in writer or b'AAudio' in writer or b'UAC2_Gadget' not in writer:
        raise ValueError('Expected only the UAC2 playback sink')
    contents['bin/usb-writer'] = writer
    listener = dso.with_name('usb-listener').read_bytes()
    require_arm64_dso(listener)
    if b'hid.mipad_mic' not in listener or b'AAudio' in listener or b'/system/bin/su' in listener:
        raise ValueError('Expected the fixed USB HID control listener')
    contents['bin/usb-listener'] = listener
    source = dso.with_name('libmic-source.so').read_bytes()
    require_arm64_dso(source)
    if b'Java_MicSession_send' not in source or b'AAudio' not in source:
        raise ValueError('Missing local microphone source')
    contents['lib/libmic-source.so'] = source
    dex = dso.with_name('classes.dex').read_bytes()
    if (not dex.startswith(b'dex\n') or b'LMicSession;' not in dex or b'LSessionPolicy;' not in dex
            or b'/system/bin/su' in dex or b'/data/local/tmp' in dex):
        raise ValueError('Expected a module-local session without a shell escalation or staging path')
    contents['bin/classes.dex'] = dex
    contents['files.sha256'] = ''.join(f'{sha(data)}  {name}\n' for name, data in
                                      sorted(contents.items()) if name not in INSTALL_ONLY).encode('ascii')
    return versions[0].decode(), contents


def verify_archive(archive, contents):
    if (archive.namelist() != sorted(contents) or
            any(archive.read(k) != v for k, v in contents.items())):
        raise ValueError('Module ZIP does not match this build')
    for member in archive.infolist():
        if member.external_attr >> 16 != file_mode(member.filename):
            raise ValueError('Wrong file type or permissions for ' + member.filename)


def file_mode(name):
    return stat.S_IFREG | (0o755 if name.endswith('.sh') or
                          name in {'bin/hal-patch', 'bin/usb-writer', 'bin/usb-listener'} else 0o644)


def package(base, dso, directory):
    base_bytes = base.read_bytes()
    if sha(base_bytes) != BASE_SHA:
        raise ValueError('Wrong v2.2.5 rollback ZIP')
    with zipfile.ZipFile(base) as archive:
        legacy = archive.read('lib/fullsplit-v4.so')
    version, contents = module_files(dso, legacy)
    directory.mkdir(parents=True, exist_ok=True)
    output = directory / f'mipad-dp-touch-module-v{version}.zip'
    with tempfile.NamedTemporaryFile(suffix='.zip', dir=directory, delete=False) as file:
        staged = Path(file.name)
    try:
        with zipfile.ZipFile(staged, 'w') as archive:
            for name, data in sorted(contents.items()):
                entry = zipfile.ZipInfo(name, (2026, 12, 2, 0, 0, 0))
                entry.create_system = 3
                entry.external_attr = file_mode(name) << 16
                archive.writestr(entry, data, zipfile.ZIP_DEFLATED, compresslevel=9)
        with zipfile.ZipFile(staged) as archive:
            verify_archive(archive, contents)
        staged.chmod(0o644)
        staged.replace(output)
    finally:
        staged.unlink(missing_ok=True)
    print(f'{sha(output.read_bytes())}  {output}')
    return output


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base', type=Path, required=True)
    parser.add_argument('--dso', type=Path, required=True)
    parser.add_argument('--output-dir', type=Path, default=HERE / 'dist')
    args = parser.parse_args()
    package(args.base, args.dso, args.output_dir)
