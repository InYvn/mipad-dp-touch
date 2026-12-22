#!/usr/bin/env python3
"""Build a single, offline macOS application from an independent plugin checkout."""
import argparse
import ast
import hashlib
import importlib.metadata
import json
import os
import platform
import plistlib
import re
import shutil
import subprocess
import sys
import sysconfig
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE/'shared' if (HERE/'shared/LICENSE').is_file() else HERE.parent
RUNTIME = HERE/'runtime'
APPS = {'TouchInk', 'TouchPort', 'TouchProof', 'TouchMeasure','TouchStage',
        'TouchTrace', 'TouchView', 'TouchCanvas', 'TouchKeys', 'TouchBar'}
ORIGINAL = {'TouchKeys':'menubar.py','TouchBar':'touchbar.py'}
INK = {'TouchInk','TouchStage'}
AX = {'TouchKeys','TouchBar','TouchPort'}
DENY = {'dptouch', 'dptouch_plugin', 'dptouch_hid', 'dptouch_engine', 'dptouch_display',
        'dptouch_canvas_touch', 'dptouch_pro_pen', 'ServiceManagement'}
ENGINE = ('dptouch_ink_text', 'dptouch_ink_text_ui', 'dptouch_surface_ui')


def run(*args, cwd=None, **kwargs):
    return subprocess.run([str(arg) for arg in args],check=True,cwd=cwd,**kwargs)


def copy(file, to):
    if file.is_symlink() or not file.is_file():
        raise ValueError('Expected a regular file: '+str(file))
    shutil.copyfile(file, to/file.name)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def configuration(repo):
    profile = json.loads((repo/'standalone/app.json').read_text())
    brand = profile['brand']
    if brand not in APPS or profile['role'] not in ('', 'pair', 'layout', 'overlay'):
        raise ValueError('Unknown standalone target')
    folder = repo if brand == 'TouchCanvas' else repo/'plugin'
    meta = json.loads((folder/'plugin.json').read_text())
    if (meta['id'] != brand.lower() or meta['entry'] != meta['id']+'_plugin'
            or not re.fullmatch(r'\d+\.\d+\.\d+',meta['version']) or meta['api'] != 1):
        raise ValueError('Plugin identity or version mismatch')
    profile['version'] = meta['version']
    return profile, folder, meta['entry']


def prepare(repo, workspace):
    """Stage only reviewed source modules. No import from installed extensions."""
    cfg, folder, entry = configuration(repo)
    b = cfg['brand']
    src = workspace/'src'
    src.mkdir(parents=True)
    if b in ORIGINAL:
        for name in (['touchbar'] if b=='TouchBar' else ['touchkeys','menubar','focuswatch','imeswitch']):
            copy(repo/'src'/(name+'.py'), src)
        return src/ORIGINAL[b]
    dirs = folder/entry
    if dirs.is_symlink() or not (dirs/'__init__.py').is_file():
        raise ValueError('Missing built-in controller')
    (src/entry).mkdir()
    for module in dirs.glob('*.py'):
        if not module.stem.isidentifier():
            raise ValueError('Invalid module path')
        copy(module, src/entry)
    if b == 'TouchStage':
        copy(dirs/'practice.pdf', src/entry)
    # Apply only the app-specific UI delta. The published plugin archive is
    # never unpacked or overwritten. Git rejects path traversal and stale hunks.
    diff = repo/'standalone/display.patch'
    names = {entry+'/'+p.name for p in dirs.glob('*.py')}
    allowed = {str(p.relative_to(src)) for p in src.rglob('*')}
    for line in diff.read_text().splitlines():
        if line.startswith(('+++ ','--- ')) and line[6:] not in names:
            raise ValueError('Unexpected adaptation target: '+line)
    run('git','apply','--whitespace=error',diff,cwd=src,env={
        **os.environ, 'GIT_CEILING_DIRECTORIES':str(workspace.resolve())})
    if {str(p.relative_to(src)) for p in src.rglob('*')} != allowed or any(p.is_symlink() for p in src.rglob('*')):
        raise ValueError('Adaptation changed package contents')
    for name in ['application','dptouch_sdk','displays']:
        copy(RUNTIME/(name+'.py'),src)
    if b == 'TouchStage':
        copy(RUNTIME/'gestures.py',src)
    if b == 'TouchPort':
        copy(RUNTIME/'permission.py',src)
    if b in INK:
        for name in ENGINE:
            copy(ROOT/'src'/(name+'.py'),src)
    if b == 'TouchView':
        copy(ROOT/'src/dptouch_window_feed.py',src)
    constants = ''.join(f'{k.upper()} = {cfg[k]!r}\n' for k in
                       ('brand','name','role','version','action','detail','prompt','access'))
    check = (repo/'standalone/check.py').read_text() if cfg['role'] else ''
    if b in INK:
        check = 'from dptouch_ink_text_ui import request\n'+check
    (src/'product.py').write_text(constants+'\n'+check)
    main = src/'start.py'
    main.write_text(f'import application\nfrom {entry} import create\napplication.main(create)\n')
    return main


def audit(src, brand):
    forbid = set(DENY)
    if brand not in AX:
        forbid.update({'ApplicationServices','HIServices'})
    if brand not in INK:
        forbid.update(ENGINE)
    if brand != 'TouchView':
        forbid.add('dptouch_window_feed')
    for f in src.rglob('*.py'):
        text = f.read_text()
        compile(text, f.name, 'exec')
        for node in ast.walk(ast.parse(text)):
            names = []
            if isinstance(node,ast.Import):
                names = [i.name for i in node.names]
            elif isinstance(node,ast.ImportFrom) and node.module:
                names = [node.module]
            for module in names:
                if module.split('.')[0] in forbid:
                    raise ValueError(f'Unexpected import {module} in {f.name}')
        for token in ('CGRequestScreenCaptureAccess', 'CGRequestListenEventAccess',
                      'CGEventTapCreate', 'addGlobalMonitorForEvents', 'tccutil',
                      'IOHIDManager', 'AXValueAttribute', 'key %r', 'TouchKeys.log'):
            if token in text:
                raise ValueError(f'Unexpected {token} in {f.name}')
    return forbid


def native(brand, workspace):
    flags = ['clang','-arch','arm64','-Wall','-Wextra','-Werror','-O2','-fobjc-arc']
    frameworks = ['Foundation','CoreGraphics']
    if brand in INK:
        source, name = 'ink-text.m','ink-text'
        flags += ['-mmacosx-version-min=13.0']
        frameworks += ['Vision']
    elif brand == 'TouchView':
        source, name = 'window-feed.m','libDPTWindowFeed.dylib'
        flags += ['-mmacosx-version-min=15.2','-DDPT_WINDOW_ONLY=1','-dynamiclib',
                  '-install_name','@rpath/'+name]
        frameworks += ['AppKit','QuartzCore','ScreenCaptureKit','CoreMedia','CoreVideo','VideoToolbox']
    else:
        return []
    file = workspace/name
    for f in frameworks:
        flags += ['-framework',f]
    run(*flags,ROOT/'tools/native'/source,'-o',file)
    if brand in INK:
        run(file,'selftest')
    return ['--add-binary',str(file)+':.']


def icon(repo, brand, workspace):
    if brand in ORIGINAL:
        (workspace/'tools').mkdir()
        copy(repo/'tools/make_icon.py',workspace/'tools')
        run(sys.executable,'-B',workspace/'tools/make_icon.py',cwd=workspace)
    else:
        run(sys.executable,'-B',HERE/'icons.py',brand,workspace,cwd=workspace)
    return workspace/'AppIcon.icns'


def licenses(repo,brand,target):
    sections = []
    for name,f in [(brand,repo/'LICENSE'),('Standalone runtime',ROOT/'LICENSE'),
                   ('Python',Path(sysconfig.get_path('stdlib'))/'LICENSE.txt')]:
        if f.is_file():
            sections.append(name+'\n\n'+f.read_text())
    for pkg in ['pyobjc-core', 'pyobjc-framework-Cocoa','pyobjc-framework-Quartz',
                'pyobjc-framework-CoreText','pyinstaller']+(['pyobjc-framework-ApplicationServices'] if brand in AX else []):
        d = importlib.metadata.distribution(pkg)
        for path in d.files or ():
            if path.name.lower().startswith(('license','copying')):
                sections.append(pkg+' '+d.version+'\n\n'+Path(d.locate_file(path)).read_text(errors='replace'))
                break
    target.write_text('\n\n'.join(sections))


def package(repo,workspace,main,sign_keys=False):
    cfg = configuration(repo)[0]
    b, v = cfg['brand'],cfg['version']
    ident = 'io.github.inyvn.'+b.lower()
    out = workspace/'bundle'
    args = [sys.executable, '-m', 'PyInstaller','--windowed','--clean','--noconfirm',
            '--log-level','WARN','--target-arch','arm64','--osx-bundle-identifier',ident,
            '--name',b,'--icon',icon(repo,b,workspace),
            '--distpath',out,'--workpath',workspace/'freeze','--specpath',workspace,
            '--hidden-import','AppKit','--hidden-import','objc','--hidden-import','Quartz',
            '--hidden-import','Foundation','--hidden-import','concurrent.futures.thread']
    if b in AX:
        args += ['--hidden-import','ApplicationServices']
    if b == 'TouchStage':
        args += ['--add-data',str(main.parent/'touchstage_plugin/practice.pdf')+':touchstage_plugin']
    args += native(b,workspace)
    for name in sorted(audit(main.parent,b) | {'numpy','matplotlib','tkinter','test','unittest','pydoc'}):
        args += ['--exclude-module',name]
    env = dict(os.environ, PYTHONNOUSERSITE='1', PYINSTALLER_CONFIG_DIR=str(workspace/'cache'))
    env.pop('PYTHONPATH',None)
    run(*args, main,cwd=main.parent, env=env)
    app = out/(b+'.app')
    root = app/'Contents'
    pl = root/'Info.plist'
    info = plistlib.loads(pl.read_bytes())
    info.update(CFBundleIdentifier=ident, CFBundleName=b, CFBundleDisplayName=b,
                CFBundleShortVersionString=v,CFBundleVersion=v,
                CFBundleDevelopmentRegion='zh_CN',CFBundleLocalizations=['zh-Hans'],
                LSMinimumSystemVersion='13.0', LSApplicationCategoryType='public.app-category.productivity',
                LSUIElement=(b=='TouchBar'), NSHighResolutionCapable=True,
                NSQuitAlwaysKeepsWindows=False, NSSupportsAutomaticTermination=False,
                NSSupportsSuddenTermination=False)
    for key in list(info):
        if key.endswith('UsageDescription'):
            raise RuntimeError('Review unexpected access metadata: '+key)
    pl.write_bytes(plistlib.dumps(info))
    licenses(repo,b,root/'Resources/Notices.txt')
    (root/'Resources/Permissions.txt').write_text(cfg['access']+'\n')
    sign = ['--sign','-']
    if sign_keys and b=='TouchKeys':
        sign = ['--sign','TouchKeys Local Signing','--keychain',
                Path.home()/'Library/Keychains/touchkeys-signing.keychain-db']
    run('codesign','--force','--deep','--timestamp=none',*sign,app)
    run('codesign','--verify','--deep','--strict',app)
    return app


def verify_bundle(app, cfg):
    from PyInstaller.archive.readers import CArchiveReader
    brand = cfg['brand']
    contents = app/'Contents'
    executable = contents/'MacOS'/brand
    info = plistlib.loads((contents/'Info.plist').read_bytes())
    if (info['CFBundleIdentifier'] != 'io.github.inyvn.'+brand.lower()
            or info['CFBundleShortVersionString'] != cfg['version']
            or info['CFBundleExecutable'] != brand or info['CFBundleVersion'] != cfg['version']):
        raise ValueError('Unexpected application metadata')
    archive = CArchiveReader(str(executable)).open_embedded_archive('PYZ.pyz')
    names = {name.split('.')[0] for name in archive.toc}
    deny = set(DENY)
    profiles = {'ApplicationServices':AX, 'permission':{'TouchPort'}, 'gestures':{'TouchStage'},
                'dptouch_window_feed':{'TouchView'}, 'dptouch_ink_text':INK,
                'dptouch_ink_text_ui':INK,'dptouch_surface_ui':INK}
    for name, allowed in profiles.items():
        if (name in names) != (brand in allowed):
            raise ValueError('Module policy mismatch: '+name)
    modules = {name for name in names if name.endswith('_plugin')}
    if names & deny or modules != ({brand.lower()+'_plugin'} if brand not in ORIGINAL else set()):
        raise ValueError(f'Unexpected built-in modules: {names & deny}, {modules}')
    for name, allowed in {'ink-text':INK,'libDPTWindowFeed.dylib':{'TouchView'},'vedid':set()}.items():
        node = contents/'Frameworks'/name
        if node.is_file() != (brand in allowed) or node.is_symlink():
            raise ValueError('Unexpected native component: '+name)
    for path in app.rglob('*'):
        if path.is_symlink() and not path.resolve(strict=True).is_relative_to(app.resolve()):
            raise ValueError('Nonportable link: '+str(path))
        if path.name in ('.git','.env','.DS_Store','library.json','state.json') or path.suffix in (
                '.log','.dmg','.key','.p12','.pem','.py'):
            raise ValueError('Unexpected resource: '+str(path))
    run('codesign','--verify','--deep','--strict',app)
    run(executable,'--selftest',cwd=app.parent,timeout=45)


def instructions(cfg):
    b,v = cfg['brand'],cfg['version']
    tips = {
        'TouchPort': '单屏可分屏，两块扩展屏可跨屏移动。请先选屏，再选择要移动的应用。',
        'TouchCanvas': '从左上角切换鼠标和数位笔，笔记会自动保存。旧版插件笔记保持在原位置。',
        'TouchKeys': '按菜单栏键盘图标显示键盘。跟随输入框默认关闭。先退出旧版并停用同类插件，避免重复输入。',
        'TouchBar': '从菜单栏工具栏图标打开授权选项。如只需系统音量按钮，可以不授权。',
        'TouchInk': '选择屏幕后才能批注。点「穿透」可直接操作下方窗口。退出前请保存笔迹。',
        'TouchView': '实时镜像需要 macOS 15.2 或更高版本。较早系统可使用内置练习。',
    }
    tip = tips.get(b,'')
    if cfg['role']=='pair':
        tip += '单屏可练习或预览，双屏使用两块独立的扩展显示器。'
    if cfg['role']:
        tip += '支持普通显示器，无需修改主屏。按 ⌘1 显示窗口，按 ⌘2 重新选屏。'
    return f"""\
{b} {v} · {cfg['name']}

安装
适用于 Apple 芯片 Mac，macOS 13 或更高版本。
把 {b}.app 拖进「应用程序」，推出此镜像，再从「应用程序」打开。
可独立使用，无需安装 Mipad DP Touch、平板模块或 Python。
独立版使用 macOS 已提供的鼠标、触控板或笔事件，不包含平板触控驱动。

使用
{tip}

访问权限
{cfg['access']}
独立版与宿主的授权分开。若系统提示，请只为当前 App 打开所需权限。
本应用不需要输入监控、完全磁盘访问或管理员常驻服务。

首次打开
此构建使用本地签名，未经 Apple 公证。请在以下官方发布页核对文件名和 SHA-256。
仅在确认来源和校验值后，若系统拦截未知开发者，可在「系统设置 → 隐私与安全性」中查看本次打开选项。
若提示损坏、存在恶意软件或校验不一致，请停止安装。无需关闭系统安全功能。

https://github.com/InYvn/{b}/releases/tag/v{v}
"""


def tree(app):
    return {str(p.relative_to(app)): ('link',os.readlink(p)) if p.is_symlink()
            else ('file',sha(p),p.stat().st_mode & 0o111)
            for p in app.rglob('*') if p.is_file() or p.is_symlink()}


def verify_image(path, cfg, expected):
    run('hdiutil','verify','-quiet',path)
    # Mount on the system volume, independent of the build volume/filesystem.
    mount = Path(tempfile.mkdtemp(prefix='verify-'+cfg['brand']+'-'))
    try:
        run('hdiutil','attach',path,'-nobrowse','-readonly','-mountpoint',mount,stdout=subprocess.DEVNULL)
    except Exception:
        mount.rmdir()
        raise
    try:
        app = mount/(cfg['brand']+'.app')
        if (os.readlink(mount/'应用程序') != '/Applications'
                or (mount/'安装与权限.txt').read_text() != instructions(cfg)
                or {p.name for p in mount.iterdir() if not p.name.startswith('.')} !=
                   {app.name,'应用程序','安装与权限.txt'} or tree(app) != expected):
            raise ValueError('Disk image differs from the verified app')
        verify_bundle(app,cfg)
    finally:
        run('hdiutil','detach','-quiet',mount)
        mount.rmdir()


def image(app, cfg, out, workspace):
    verify_bundle(app,cfg)
    b, version = cfg['brand'], cfg['version']
    stage = workspace/'volume'
    stage.mkdir()
    run('ditto', '--norsrc', '--noextattr', app,stage/app.name)
    (stage/'应用程序').symlink_to('/Applications')
    (stage/'安装与权限.txt').write_text(instructions(cfg))
    name = f'{b}-{version}.dmg'
    path = workspace/name
    run('hdiutil','create','-quiet','-fs','HFS+','-volname',b,
        '-srcfolder',stage,'-format','ULMO',path)
    verify_image(path,cfg,tree(app))
    out.mkdir(exist_ok=True,parents=True)
    dest = out/name
    if dest.is_symlink():
        raise ValueError('Refusing to replace an output symlink')
    # Only expose a new image once all checks have passed.
    os.replace(path, dest)
    print(sha(dest),name,dest.stat().st_size,flush=True)
    return dest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('repo',type=Path,nargs='?',default=HERE.parent)
    parser.add_argument('--out',type=Path)
    parser.add_argument('--touchkeys-local-signing',action='store_true',
                        help='Use the existing dedicated TouchKeys identity if available')
    args = parser.parse_args()
    repo = args.repo.resolve()
    cfg = configuration(repo)[0]
    out = (args.out or repo/'dist').resolve()
    if platform.system() != 'Darwin' or platform.machine() != 'arm64':
        parser.error('Build on an Apple Silicon Mac with native Python 3.12')
    out.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.build-'+cfg['brand']+'-',dir=out) as t:
        workspace = Path(t)
        entry = prepare(repo,workspace)
        app = package(repo,workspace,entry,args.touchkeys_local_signing)
        image(app,cfg,out,workspace)


if __name__=='__main__':
    main()
