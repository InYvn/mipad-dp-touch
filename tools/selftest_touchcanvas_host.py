#!/usr/bin/env python3
"""Package TouchCanvas as the host's plugin ZIP and load it like the App does.

    <venv>/bin/python tools/selftest_touchcanvas_host.py

Uses a temporary DPTOUCH_PLUGINS_DIR: never touches the user's installed plugins.
"""
import json
import os
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'plugins' / 'touchcanvas'
sys.path.insert(0, str(ROOT / 'src'))

import dptouch_plugin as PLUG

failures = []


def check(name, condition, detail=''):
    if not condition:
        failures.append(name)
        print('  ✗ %s%s' % (name, (' — ' + detail) if detail else ''))


def build_zip(target):
    with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(SRC.rglob('*')):
            if (path.is_dir() or '__pycache__' in path.parts or 'tests' in path.parts
                    or path.name.startswith('selftest')):
                continue
            archive.write(path, path.relative_to(SRC).as_posix())
    return target


def main():
    host_version = '2.3.1'
    with tempfile.TemporaryDirectory() as folder:
        os.environ['DPTOUCH_PLUGINS_DIR'] = folder
        package = build_zip(Path(folder) / 'touchcanvas.zip')
        names = zipfile.ZipFile(package).namelist()
        check('清单在包里', 'plugin.json' in names)
        check('入口模块在包里', 'touchcanvas_plugin/__init__.py' in names)
        check('开发自检不随包发布', 'selftest.py' not in names)

        rec = PLUG.install_from_zip(package, 'local', host_version, pid='touchcanvas')
        manifest = json.loads((SRC / 'plugin.json').read_text(encoding='utf-8'))
        check('宿主安装成功', rec.get('version') == manifest['version'], json.dumps(rec, ensure_ascii=False))
        check('宿主能发现插件', 'touchcanvas' in PLUG.local_plugins())
        data = Path(PLUG.plugin_root('touchcanvas')) / 'data'
        data.mkdir(exist_ok=True)
        sentinel = data / 'upgrade-sentinel'
        sentinel.write_bytes(b'existing notes')
        PLUG.install_from_zip(package, 'local', host_version, pid='touchcanvas')
        check('重装保留插件数据', sentinel.exists() and sentinel.read_bytes() == b'existing notes')
        meta = PLUG.get('touchcanvas')
        raw = json.loads((Path(PLUG.plugin_root('touchcanvas')) / rec['version'] /
                          'plugin.json').read_text(encoding='utf-8'))
        check('清单字段完整', meta['name'] == 'TouchCanvas' and raw['api'] == 1
              and raw['min_host'] == '2.2.7')

        module = PLUG.load('touchcanvas')
        check('入口导入', getattr(module, 'VERSION', None) == manifest['version'])
        controller = module.create(log=lambda message: None)
        check('create 返回控制器', hasattr(controller, 'toggle') and hasattr(controller, 'close'))
        check('数据目录独立', 'touchcanvas' in str(controller.root))
        controller.build()
        check('窗口标题', 'TouchCanvas' in controller.win.title())
        controller.close()
        print('  ✓ 打包、安装、发现、加载、建窗')

    for leftover in ('DPTOUCH_PLUGINS_DIR',):
        os.environ.pop(leftover, None)
    print('\n失败 %d' % len(failures))
    return 1 if failures else 0


if __name__ == '__main__':
    raise SystemExit(main())
