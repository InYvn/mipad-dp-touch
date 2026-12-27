#!/usr/bin/env python3
"""Check the local static site, including relative assets and fragments, without a server."""
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
from urllib.parse import unquote, urlsplit
import re

DOCS = Path(__file__).resolve().parents[1] / 'docs'


class Page(HTMLParser):
    def __init__(self, source):
        super().__init__()
        self.ids = set()
        self.links = []
        self.chapter_icons = {}
        self._chapter_nav = False
        self._chapter = None
        self.file = source
        self.feed(source.read_text(encoding='utf-8'))
        self.close()

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == 'nav' and 'chapter-nav' in values.get('class', '').split():
            self._chapter_nav = True
        if self._chapter_nav and tag == 'a' and values.get('href', '').startswith('#'):
            self._chapter = values['href'][1:]
            self.chapter_icons[self._chapter] = 0
        if self._chapter and tag == 'svg':
            assert values.get('aria-hidden') == 'true' and values.get('viewbox') == '0 0 24 24', self._chapter
            self.chapter_icons[self._chapter] += 1
        if 'id' in values:
            target = values['id']
            assert target and target not in self.ids, (self.file, 'duplicate or empty id', target)
            self.ids.add(target)
        if tag == 'img':
            assert 'alt' in values, (self.file, 'missing alt', values.get('src'))
        if tag == 'video':
            assert values.get('preload') == 'none' and not values.get('src'), self.file
        for name in ('href', 'src', 'data-src', 'poster', 'data-poster', 'data-dark'):
            if name in values:
                self.links.append(values[name])
        for name in ('aria-controls', 'aria-labelledby', 'for'):
            self.links.extend('#' + ident for ident in values.get(name, '').split())
        for source in values.get('srcset', '').split(','):
            if source.strip():
                self.links.append(source.strip().split()[0])
        if values.get('property') == 'og:image':
            self.links.append(Path(urlsplit(values['content']).path).relative_to('/mipad-dp-touch').as_posix())

    def handle_endtag(self, tag):
        if tag == 'a':
            self._chapter = None
        elif tag == 'nav':
            self._chapter_nav = False


def check_screens(guide):
    """Guard against missing sections, stale images and mismatched README links."""
    readme = Page(DOCS.parent / 'README.md')
    links = re.findall(r'https://inyvn\.github\.io/mipad-dp-touch/settings\.html#([\w-]+)',
                       readme.file.read_text(encoding='utf-8'))
    required = {'device', 'extensions', 'general', 'appearance', 'display', 'sound', 'touch',
                'pen-input', 'keyboard', 'permissions', 'bridge', 'privacy'}
    assert required <= set(links) <= guide.ids, (required - set(links), set(links) - guide.ids)
    assert required - {'privacy'} <= guide.chapter_icons.keys(), 'missing chapter link'
    for chapter, count in guide.chapter_icons.items():
        assert count == 1, ('missing or duplicate settings icon', chapter)

    assets = DOCS / 'assets'
    manifest = json.loads((assets / 'settings-manifest.json').read_text(encoding='utf-8'))
    assert (DOCS.parent / manifest['renderer']).is_file()
    expected = {'overview', 'plugins', 'general', 'appearance', 'display', 'sound', 'touch',
                'gestures', 'professional', 'keyboard', 'permissions', 'runtime'}
    seen = set()
    for row in manifest['images']:
        key = row['page'], row['theme']
        assert key not in seen, key
        seen.add(key)
        file = row['file']
        data = (assets / file).read_bytes()
        assert len(data) == row['bytes'] and hashlib.sha256(data).hexdigest() == row['sha256'], file
        assert data[8:12] == b'WEBP' and row['dimensions'] == [1960, 1456], file
        assert f'docs/assets/{file}' in readme.links, ('README', file)
        if key[0] in expected:
            assert f'assets/{file}' in guide.links, ('settings.html', file)
    for page in expected | {name for name, _ in seen}:
        assert (page, 'light') in seen and (page, 'dark') in seen, page
    for path in readme.links:
        if path.startswith('docs/'):
            assert (DOCS.parent / urlsplit(path).path).is_file(), path
    print(f'PASS: {len(seen)} guide and README screenshots, hashes and section links')


def check_downloads(pages):
    """Keep public downloads on the last stable pair even during preview development."""
    repo = 'https://github.com/InYvn/mipad-dp-touch/releases/'
    changelog = (DOCS.parent / 'CHANGELOG.md').read_text(encoding='utf-8')
    version = re.search(r'^## (\d+\.\d+\.\d+) — ', changelog, re.M).group(1)
    tag = f'v{version}'
    downloads = {f'{repo}download/{tag}/Mipad-DP-Touch-{version}.dmg',
                 f'{repo}download/{tag}/mipad-dp-touch-module-{tag}.zip'}
    for name in ('index.html', 'tutorial.html'):
        links = pages[DOCS / name].links
        assets = {link for link in links if link.startswith(repo + 'download/')}
        assert assets == downloads, (name, assets, downloads)
    readme = (DOCS.parent / 'README.md').read_text(encoding='utf-8')
    for link in downloads | {repo + 'tag/' + tag}:
        assert link in readme, ('README.md', link)
    assert repo + 'tag/' + tag in pages[DOCS / 'index.html'].links, tag
    print(f'PASS: {tag} release, Mac DMG and tablet ZIP links')


def check_standalone(pages):
    """Each independent DMG link must match its release and checksum filename."""
    url = 'https://github.com/InYvn/mipad-dp-touch/blob/main/docs/standalone-apps.md'
    for name in ('index.html', 'settings.html'):
        assert url in pages[DOCS / name].links, name
    guide = (DOCS / 'standalone-apps.md').read_text(encoding='utf-8')
    sums = 'standalone-SHA256SUMS.txt'
    assert f']({sums})' in guide
    expected = {'TouchKeys', 'TouchBar', 'TouchCanvas', 'TouchInk', 'TouchPort',
                'TouchProof', 'TouchMeasure', 'TouchStage', 'TouchTrace', 'TouchView'}
    found = set()
    for line in (DOCS / sums).read_text(encoding='utf-8').splitlines():
        match = re.fullmatch(r'[0-9a-f]{64}  (Touch[A-Za-z]+)-(\d+\.\d+\.\d+)\.dmg', line)
        assert match, line
        app, version = match.groups()
        assert app not in found, app
        found.add(app)
        base = f'https://github.com/InYvn/{app}/releases/'
        assert guide.count(f']({base}tag/v{version})') == 1, app
        assert guide.count(f']({base}download/v{version}/{app}-{version}.dmg)') == 1, app
    assert found == expected and guide.count('.dmg)') == len(expected), found
    print(f'PASS: {len(found)} standalone release links, DMG versions and checksum entries')


def check():
    pages = {f: Page(f) for f in DOCS.glob('*.html')}
    movies = [url for url in pages[DOCS/'index.html'].links if url.startswith('assets/film/one-cable-')]
    # Both the primary button and the native-player fallback open the full film.
    assert movies == ['assets/film/one-cable-76.mp4'] * 2, movies
    total = 0
    for file, page in pages.items():
        assert 'main-content' in page.ids, file
        for href in page.links:
            url = urlsplit(href)
            if url.scheme or url.netloc:
                continue
            assert not url.path.startswith('/'), (file, 'absolute site link', href)
            dest = (file.parent / unquote(url.path)).resolve() if url.path else file
            assert dest.is_relative_to(DOCS) and dest.is_file() and dest.stat().st_size, (file, href)
            if url.fragment and dest in pages:
                assert unquote(url.fragment) in pages[dest].ids, (file, href)
            total += 1
    for css in DOCS.glob('*.css'):
        for name in re.findall(r'url\(["\x27]?([^"\x27)]+)', css.read_text(encoding='utf-8')):
            if not name.startswith('data:'):
                assert (DOCS/name).is_file(), name
    check_screens(pages[DOCS / 'settings.html'])
    check_downloads(pages)
    check_standalone(pages)
    print(f'PASS: {len(pages)} pages, {total} local links, labels, assets and anchors')


if __name__ == '__main__':
    check()
