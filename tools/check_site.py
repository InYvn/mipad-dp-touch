#!/usr/bin/env python3
"""Check the local static site, including relative assets and fragments, without a server."""
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit
import re

DOCS = Path(__file__).resolve().parents[1] / 'docs'


class Page(HTMLParser):
    def __init__(self, source):
        super().__init__()
        self.ids = set()
        self.links = []
        self.file = source
        self.feed(source.read_text(encoding='utf-8'))
        self.close()

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if 'id' in values:
            target = values['id']
            assert target and target not in self.ids, (self.file, 'duplicate or empty id', target)
            self.ids.add(target)
        if tag == 'img':
            assert 'alt' in values, (self.file, 'missing alt', values.get('src'))
        if tag == 'video':
            assert values.get('preload') == 'none' and not values.get('src'), self.file
        for name in ('href', 'src', 'data-src', 'poster', 'data-poster'):
            if name in values:
                self.links.append(values[name])
        for name in ('aria-controls', 'aria-labelledby', 'for'):
            self.links.extend('#' + ident for ident in values.get(name, '').split())
        for source in values.get('srcset', '').split(','):
            if source.strip():
                self.links.append(source.strip().split()[0])
        if values.get('property') == 'og:image':
            self.links.append(Path(urlsplit(values['content']).path).relative_to('/mipad-dp-touch').as_posix())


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
    for name in re.findall(r'url\(["\x27]?([^"\x27)]+)', (DOCS/'site.css').read_text(encoding='utf-8')):
        if not name.startswith('data:'):
            assert (DOCS/name).is_file(), name
    print(f'PASS: {len(pages)} pages, {total} local links, labels, assets and anchors')


if __name__ == '__main__':
    check()
