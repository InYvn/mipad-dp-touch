#!/usr/bin/env python3
"""Export a buildable, application-specific copy of this kit, without a host checkout."""
import argparse
from pathlib import Path
import json

import build


def files(brand):
    common = ['standalone/build.py','standalone/requirements.txt','LICENSE']
    if brand not in build.ORIGINAL:
        common += ['standalone/icons.py']
        common += [f'standalone/runtime/{name}.py' for name in ('application','displays','dptouch_sdk')]
    if brand == 'TouchStage':
        common += ['standalone/runtime/gestures.py']
    if brand == 'TouchPort':
        common += ['standalone/runtime/permission.py']
    if brand in build.INK:
        common += ['tools/native/ink-text.m']+[f'src/{name}.py' for name in build.ENGINE]
    if brand == 'TouchView':
        common += ['tools/native/window-feed.m','src/dptouch_window_feed.py']
    if brand in build.INK or brand == 'TouchView':
        common += ['tools/native/LICENSE']
    return {Path(name).relative_to('standalone') if name.startswith('standalone/')
            else Path('shared')/name: build.ROOT/name for name in common}


def sync(repo,check):
    brand = build.configuration(repo)[0]['brand']
    app = repo/'standalone'
    if app.is_symlink() or app.resolve() == build.HERE:
        raise ValueError('Expected a separate application checkout')
    lock = app/'kit.json'
    old = json.loads(lock.read_text())['files'] if lock.exists() else {}
    sources = files(brand)
    hashes = {str(p):build.sha(src) for p,src in sources.items()}
    stale = set(old)-hashes.keys()
    if stale:
        raise ValueError(f'Review obsolete files first: {stale}')
    dirty = []
    for relative,source in sources.items():
        dest = app/relative
        if dest.is_symlink() or not dest.resolve().is_relative_to(app.resolve()):
            raise ValueError('Invalid kit path')
        if dest.exists():
            digest = build.sha(dest)
            if digest == hashes[str(relative)]:
                continue
            if digest != old.get(str(relative)):
                raise ValueError(f'Preserve and review local changes in {dest}')
        dirty.append((source,dest))
    expected = json.dumps(dict(brand=brand,files=hashes),indent=2,sort_keys=True)+'\n'
    if check:
        if dirty or not lock.is_file() or lock.read_text()!=expected:
            raise ValueError(f'{brand} build kit differs')
    else:
        if lock.is_symlink():
            raise ValueError('Invalid kit lock')
        for source,dest in dirty:
            dest.parent.mkdir(exist_ok=True,parents=True)
            dest.write_bytes(source.read_bytes())
        lock.write_text(expected)
    print(brand,'verified' if check else 'synced',len(sources),'files')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check',action='store_true')
    parser.add_argument('repo',nargs='+',type=Path)
    args=parser.parse_args()
    for repo in args.repo:
        sync(repo.resolve(),args.check)
