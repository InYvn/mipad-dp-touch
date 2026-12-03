"""TouchCanvas's UI-independent library and versioned JSON storage.

Coordinates and brush widths are in page points, with the origin at the top
left. View state (zoom, horizontal pan, vertical pan) belongs to each page;
pan is expressed in the caller's view points. Library takes an explicit storage
directory. Edits are in memory until the caller invokes save().
"""

import json
import math
import os
import re
import tempfile
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Sequence

PAPERS = ('blank', 'ruled', 'grid', 'dots')
SIZES = {'a4': (595.28, 841.89), 'letter': (612, 792)}
PAGE_SIZES = ('free', *SIZES)
FREE_MAX = 4096
BRUSHES = ('fountain', 'ballpoint', 'highlighter', 'pencil', 'eraser')

_VERSION = 1
_FILE = 'library.json'
_MAX_BYTES = 64 * 1024 * 1024
_MAX_NOTES = 512  # Includes trash.
_MAX_PAGES = 256  # Per note.
_MAX_STROKES = 10000  # Per page.
_MAX_POINTS = 32768  # Per stroke or eraser gesture.
_MAX_TITLE = 256
_MAX_COORD = 1_000_000
_DEFAULT_VIEW = (1.0, 0.0, 0.0)
_HISTORY = 50
_HEX_COLOR = re.compile(r'#[0-9a-fA-F]{6}')
_ID = re.compile(r'[0-9a-f]{32}')


def _resample(samples, step):
    """Walk the polyline at a fixed arc-length step so smoothing sees uniform spacing."""
    out = [samples[0]]
    for a, b in zip(samples, samples[1:]):
        distance = math.hypot(b.x - a.x, b.y - a.y)
        count = max(1, int(distance / step))
        for index in range(1, count + 1):
            t = index / count
            out.append(Sample(a.x + (b.x - a.x) * t, a.y + (b.y - a.y) * t,
                              a.pressure + (b.pressure - a.pressure) * t,
                              a.tx + (b.tx - a.tx) * t, a.ty + (b.ty - a.ty) * t))
    return out


def _blur(samples, sigma):
    """Gaussian blur along the stroke: a quantized staircase becomes a line."""
    radius = max(1, int(sigma * 3))
    kernel = [math.exp(-0.5 * (offset / sigma) ** 2) for offset in range(-radius, radius + 1)]
    total = sum(kernel)
    last = len(samples) - 1
    out = []
    for index in range(len(samples)):
        x = y = pressure = tx = ty = 0.0
        for offset, weight in zip(range(-radius, radius + 1), kernel):
            k = min(last, max(0, index + offset))     # clamp keeps the ends anchored
            sample = samples[k]
            x += sample.x * weight
            y += sample.y * weight
            pressure += sample.pressure * weight
            tx += sample.tx * weight
            ty += sample.ty * weight
        out.append(Sample(x / total, y / total,
                          max(0.0, min(1.0, pressure / total)),
                          max(-1.0, min(1.0, tx / total)),
                          max(-1.0, min(1.0, ty / total))))
    return out


def estimate_step(samples):
    """Rough sample spacing in page units: the panel's grid shows up here."""
    gaps = sorted(math.hypot(b.x - a.x, b.y - a.y) for a, b in zip(samples, samples[1:]))
    gaps = [gap for gap in gaps if gap > 0.01]
    if not gaps:
        return 0.0
    return gaps[len(gaps) // 2]


def smooth_samples(samples, sigma=7.0, spacing=1.2, step=1.0):
    """Turn a quantized touch polyline into a stroke that reads as a curve.

    Touch panels report coordinates on a coarse grid, so a captured drag is a
    staircase. Resampling at a fixed step, then blurring along the stroke,
    averages the steps into a diagonal; decimation keeps the point count (and
    the file) small. Endpoints stay put so the ink starts and ends where the
    finger did.
    """
    samples = list(samples)
    if len(samples) < 3:
        return samples
    points = _resample(samples, max(0.5, step))
    if sigma > 0 and len(points) > 3:
        points = _blur(points, sigma)
    kept = [points[0]]
    for sample in points[1:-1]:
        last = kept[-1]
        if math.hypot(sample.x - last.x, sample.y - last.y) >= spacing:
            kept.append(sample)
    if len(kept) > 1 and points[-1] is not kept[-1]:
        kept.append(points[-1])
    return kept


class LibraryFormatError(ValueError):
    """A stored library cannot be safely interpreted as TouchCanvas data."""


@dataclass(frozen=True)
class Sample:
    x: float
    y: float
    pressure: float = 1.0
    tx: float = 0.0
    ty: float = 0.0

    def __post_init__(self):
        _number(self.x, -_MAX_COORD, _MAX_COORD, 'x')
        _number(self.y, -_MAX_COORD, _MAX_COORD, 'y')
        _number(self.pressure, 0, 1, 'pressure')
        _number(self.tx, -90, 90, 'tx')
        _number(self.ty, -90, 90, 'ty')


@dataclass(frozen=True)
class Stroke:
    tool: str
    color: str
    width: float
    points: Sequence[Sample]
    smooth: bool = False          # drawn as a spline (finger strokes)
    opacity: float = 1.0

    def __post_init__(self):
        _choice(self.tool, BRUSHES[:-1], 'ink tool')
        _number(self.opacity, .05, 1, 'opacity')
        if not isinstance(self.smooth, bool):
            raise ValueError('smooth must be a boolean')
        if not isinstance(self.color, str) or not _HEX_COLOR.fullmatch(self.color):
            raise ValueError('color must be #RRGGBB')
        _number(self.width, 0, _MAX_COORD, 'width')
        if not self.width:
            raise ValueError('stroke width must be positive')
        if not isinstance(self.points, Sequence) or not 1 <= len(self.points) <= _MAX_POINTS:
            raise ValueError(f'a stroke needs 1–{_MAX_POINTS} samples')
        points = tuple(self.points)
        if not all(isinstance(point, Sample) for point in points):
            raise ValueError('stroke points must be Sample objects')
        object.__setattr__(self, 'points', points)


@dataclass
class Page:
    id: str
    paper: str = 'blank'
    size: str = 'a4'
    strokes: list[Stroke] = field(default_factory=list)
    view: tuple[float, float, float] = _DEFAULT_VIEW
    # Ink history is page-local, session-only and deliberately not persisted.
    undo_stack: list = field(default_factory=list, repr=False, compare=False)
    redo_stack: list = field(default_factory=list, repr=False, compare=False)
    free_dimensions: tuple[float, float] = SIZES['a4']

    @property
    def dimensions(self):
        return self.free_dimensions if self.size == 'free' else SIZES[self.size]


@dataclass
class Note:
    id: str
    title: str
    pages: list[Page]
    page_index: int = 0
    modified: float = 0


def _number(value, low, high, label):
    # Bound first so that very large integers never reach isfinite().
    if type(value) not in (int, float) or not low <= value <= high or not math.isfinite(value):
        raise ValueError(f'{label} must be a finite number between {low} and {high}')
    return value


def _choice(value, choices, label):
    if not isinstance(value, str) or value not in choices:
        raise ValueError(f'unknown {label}: {value!r}')
    return value


def _title(value):
    if not isinstance(value, str):
        raise ValueError('title must be text')
    value = value.strip() or '未命名'
    if len(value) > _MAX_TITLE:
        raise ValueError(f'title must be at most {_MAX_TITLE} characters')
    value.encode('utf-8')  # Reject unpaired surrogates before writing JSON.
    return value


def _view(zoom, pan_x, pan_y):
    return (_number(zoom, 0.1, 16, 'zoom'),
            _number(pan_x, -_MAX_COORD, _MAX_COORD, 'pan_x'),
            _number(pan_y, -_MAX_COORD, _MAX_COORD, 'pan_y'))


def _id(value, seen):
    if not isinstance(value, str) or not _ID.fullmatch(value) or value in seen:
        raise ValueError('invalid or duplicate ID')
    seen.add(value)
    return value


def _array(value, minimum, maximum, label):
    if not isinstance(value, list) or not minimum <= len(value) <= maximum:
        raise ValueError(f'{label} must contain {minimum} to {maximum} entries')
    return value


def _index(value, length):
    if type(value) is not int or not 0 <= value < length:
        raise IndexError('page index out of range')
    return value


def _new_id():
    return uuid.uuid4().hex


def _copy_page(page):
    return Page(_new_id(), page.paper, page.size, list(page.strokes), page.view,
                free_dimensions=page.free_dimensions)


def _xy(point):
    """Accept a Sample or any (x, y) sequence."""
    try:
        return float(point.x), float(point.y)
    except AttributeError:
        return float(point[0]), float(point[1])


def _point_segment(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    length = dx * dx + dy * dy
    if not length:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / length))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def _orientation(ax, ay, bx, by, cx, cy):
    return (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)


def _crosses(a, b, c, d):
    ab_c, ab_d = _orientation(*a, *b, *c), _orientation(*a, *b, *d)
    cd_a, cd_b = _orientation(*c, *d, *a), _orientation(*c, *d, *b)
    return (ab_c > 0) != (ab_d > 0) and (cd_a > 0) != (cd_b > 0) and \
        ab_c != 0 and ab_d != 0 and cd_a != 0 and cd_b != 0


def _segment_distance(a, b, c, d):
    if _crosses(a, b, c, d):
        return 0.0
    return min(_point_segment(*a, *c, *d), _point_segment(*b, *c, *d),
               _point_segment(*c, *a, *b), _point_segment(*d, *a, *b))


def _box(points):
    xs = [x for x, _ in points]
    ys = [y for _, y in points]
    return min(xs), min(ys), max(xs), max(ys)


def _stroke_hit(stroke, path, path_box, radius):
    threshold = radius + stroke.width / 2
    ink = [_xy(point) for point in stroke.points]
    left, top, right, bottom = _box(ink)
    px0, py0, px1, py1 = path_box
    if (right + threshold < px0 or px1 + threshold < left or
            bottom + threshold < py0 or py1 + threshold < top):
        return False
    ink_segments = list(zip(ink, ink[1:])) or [(ink[0], ink[0])]
    eraser_segments = list(zip(path, path[1:])) or [(path[0], path[0])]
    for a, b in ink_segments:
        for c, d in eraser_segments:
            if _segment_distance(a, b, c, d) <= threshold:
                return True
    return False


def _point_data(point):
    return [point.x, point.y, point.pressure, point.tx, point.ty]


def _note_data(note):
    return {
        'id': note.id, 'title': note.title, 'page_index': note.page_index,
        **({'modified': note.modified} if note.modified else {}),
        'pages': [
            {'id': page.id, 'paper': page.paper, 'size': page.size,
             **({'free_dimensions': list(page.free_dimensions)} if page.size == 'free' else {}),
             'view': list(page.view), 'strokes': [
                 {'tool': s.tool, 'color': s.color, 'width': s.width,
                  **({'smooth': True} if s.smooth else {}),
                  **({'opacity': s.opacity} if s.opacity != 1 else {}),
                  'points': [_point_data(point) for point in s.points]}
                 for s in page.strokes]}
            for page in note.pages],
    }


def _read_note(data, ids):
    ident = _id(data['id'], ids)
    pages = []
    for raw in _array(data['pages'], 1, _MAX_PAGES, 'pages'):
        strokes = []
        for stroke in _array(raw['strokes'], 0, _MAX_STROKES, 'strokes'):
            points = [Sample(*_array(point, 5, 5, 'sample'))
                      for point in _array(stroke['points'], 1, _MAX_POINTS, 'samples')]
            strokes.append(Stroke(stroke['tool'], stroke['color'], stroke['width'], points,
                                  bool(stroke.get('smooth', False)), stroke.get('opacity', 1)))
        size = _choice(raw['size'], PAGE_SIZES, 'size')
        dims = (tuple(_number(v, 1, FREE_MAX, 'free page dimension') for v in
                      _array(raw['free_dimensions'], 2, 2, 'free page size'))
                if size == 'free' else SIZES['a4'])
        pages.append(Page(_id(raw['id'], ids), _choice(raw['paper'], PAPERS, 'paper'),
                          size, strokes, _view(*_array(raw['view'], 3, 3, 'view')),
                          free_dimensions=dims))
    return Note(ident, _title(data['title']), pages, _index(data['page_index'], len(pages)),
                _number(data.get('modified', 0), 0, 253402300799, 'modified'))


def _decode(payload):
    try:
        data = json.loads(payload.decode('utf-8'))
        if type(data['version']) is not int or data['version'] != _VERSION:
            raise LibraryFormatError(f"unsupported library version: {data['version']!r}")
        ids = set()
        notes = [_read_note(note, ids) for note in _array(data['notes'], 1, _MAX_NOTES, 'notes')]
        trash = []
        for entry in _array(data['trash'], 0, _MAX_NOTES - len(notes), 'trash'):
            trash.append((_index(entry['index'], _MAX_NOTES), _read_note(entry['note'], ids)))
        active = data['active_note']
        if not any(note.id == active for note in notes):
            raise ValueError('active note must exist')
        return notes, active, trash
    except LibraryFormatError:
        raise
    except (KeyError, TypeError, ValueError, IndexError, RecursionError) as exc:
        raise LibraryFormatError(f'invalid TouchCanvas library: {exc}') from exc


def _read_bytes(path):
    with path.open('rb') as source:
        payload = source.read(_MAX_BYTES + 1)
    if len(payload) > _MAX_BYTES:
        raise LibraryFormatError('library exceeds the storage size limit')
    return payload


def _atomic_write(path, payload):
    fd, name = tempfile.mkstemp(prefix=f'.{path.name}.', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as out:
            out.write(payload)
            out.flush()
            os.fsync(out.fileno())
        os.replace(name, path)
    finally:
        try:
            os.unlink(name)
        except FileNotFoundError:
            pass


class Library:
    """A single writer's in-memory notes, selection and ink."""

    def __init__(self, root):
        self.root = Path(root)
        self.path = self.root / _FILE
        try:
            self.notes, self._active, self._trash = _decode(_read_bytes(self.path))
        except FileNotFoundError:
            self.notes = []
            self._trash = []
            self.create()

    @property
    def note(self):
        return next(note for note in self.notes if note.id == self._active)

    @property
    def page_index(self):
        return self.note.page_index

    @property
    def page(self):
        note = self.note
        return note.pages[note.page_index]

    @property
    def view(self):
        return self.page.view

    def _check_note_capacity(self):
        if len(self.notes) + len(self._trash) >= _MAX_NOTES:
            raise ValueError('note limit reached')

    def create(self, title=None):
        self._check_note_capacity()
        note = Note(_new_id(), _title('未命名' if title is None else title), [Page(_new_id())],
                    modified=time.time())
        self.notes.append(note)
        self._active = note.id
        return note

    def select(self, note_id):
        for note in self.notes:
            if note.id == note_id:
                self._active = note.id
                return note
        raise KeyError(note_id)

    def rename(self, title):
        value = _title(title)
        note = self.note
        if note.title == value:
            return False
        note.title = value
        self._mark_edit()
        return True

    def duplicate(self):
        self._check_note_capacity()
        source = self.note
        suffix = ' Copy'
        note = Note(_new_id(), source.title[:_MAX_TITLE - len(suffix)] + suffix,
                    [_copy_page(page) for page in source.pages], source.page_index, time.time())
        self.notes.append(note)
        self._active = note.id
        return note

    def delete(self):
        """Move the active note to trash; keep at least one active note."""
        note = self.note
        index = self.notes.index(note)
        if len(self.notes) == 1:
            self.create()  # Check capacity before touching the old note.
        self.notes.pop(index)
        self._trash.append((index, note))
        self._active = self.notes[min(index, len(self.notes) - 1)].id
        return True

    def restore_last_deleted(self):
        if not self._trash:
            return None
        index, note = self._trash.pop()
        self.notes.insert(index, note)
        self._active = note.id
        return note

    def _insert_page(self, index, page):
        note = self.note
        if len(note.pages) >= _MAX_PAGES:
            raise ValueError('page limit reached')
        note.pages.insert(index, page)
        note.page_index = index
        self._mark_edit()
        return page

    def add_page(self):
        page = Page(_new_id(), self.page.paper, self.page.size,
                    free_dimensions=self.page.free_dimensions)
        return self._insert_page(len(self.note.pages), page)

    def duplicate_page(self):
        return self._insert_page(self.page_index + 1, _copy_page(self.page))

    def delete_page(self):
        note = self.note
        if len(note.pages) == 1:
            return False
        note.pages.pop(note.page_index)
        note.page_index = min(note.page_index, len(note.pages) - 1)
        self._mark_edit()
        return True

    def select_page(self, index):
        note = self.note
        note.page_index = _index(index, len(note.pages))
        return self.page

    def set_paper(self, paper):
        value = _choice(paper, PAPERS, 'paper')
        if self.page.paper == value:
            return False
        self.page.paper = value
        self._mark_edit()
        return True

    def set_size(self, size, dimensions=None):
        value = _choice(size, PAGE_SIZES, 'size')
        if self.page.size == value:
            return False
        if value == 'free':
            w, h = dimensions or self.page.dimensions
            for stroke in self.page.strokes:
                padding = stroke.width / 2
                w = max(w, max(p.x for p in stroke.points) + padding)
                h = max(h, max(p.y for p in stroke.points) + padding)
            self.page.free_dimensions = self._free_size(w, h)
        self.page.size = value
        self._mark_edit()
        return True

    @staticmethod
    def _free_size(width, height):
        return tuple(max(1, min(FREE_MAX, math.ceil(v))) for v in (width, height))

    def grow_free_page(self, width, height):
        page = self.page
        if page.size != 'free':
            return False
        old = page.free_dimensions
        new = self._free_size(max(old[0], width), max(old[1], height))
        if new == old:
            return False
        page.free_dimensions = new
        return True

    def _mark_edit(self):
        self.note.modified = time.time()

    def set_view(self, zoom, pan_x, pan_y):
        value = _view(zoom, pan_x, pan_y)
        if self.page.view == value:
            return False
        self.page.view = value
        return True

    def add_stroke(self, stroke):
        if not isinstance(stroke, Stroke):
            raise ValueError('expected a Stroke')
        strokes = self.page.strokes
        if len(strokes) >= _MAX_STROKES:
            raise ValueError('stroke limit reached')
        strokes.append(stroke)
        self._record(('add', stroke))
        return True

    # ---------------- 撤销 / 重做（按页、不落盘） ----------------

    def _record(self, operation):
        self._mark_edit()
        page = self.page
        page.undo_stack.append(operation)
        if len(page.undo_stack) > _HISTORY:
            del page.undo_stack[0]
        page.redo_stack.clear()

    @property
    def can_undo(self):
        return bool(self.note and self.page.undo_stack)

    @property
    def can_redo(self):
        return bool(self.note and self.page.redo_stack)

    @staticmethod
    def _drop(strokes, stroke):
        for index, candidate in enumerate(strokes):
            if candidate is stroke:
                del strokes[index]
                return True
        return False

    def undo(self):
        page = self.page
        if not page.undo_stack:
            return False
        operation = page.undo_stack.pop()
        kind, data = operation
        if kind == 'add':
            if not self._drop(page.strokes, data):
                return False
        else:
            for index, stroke in sorted(data, key=lambda item: item[0]):
                page.strokes.insert(index, stroke)
        page.redo_stack.append(operation)
        self._mark_edit()
        return True

    def redo(self):
        page = self.page
        if not page.redo_stack:
            return False
        operation = page.redo_stack.pop()
        kind, data = operation
        if kind == 'add':
            page.strokes.append(data)
        else:
            for _, stroke in data:
                if not self._drop(page.strokes, stroke):
                    return False
        page.undo_stack.append(operation)
        self._mark_edit()
        return True

    def begin_erase(self):
        """Snapshot for an eraser gesture that must undo as a single edit."""
        return list(self.page.strokes)

    def end_erase(self, snapshot):
        """Record everything an eraser gesture removed since ``snapshot``."""
        remaining = {id(stroke) for stroke in self.page.strokes}
        removed = [(index, stroke) for index, stroke in enumerate(snapshot)
                   if id(stroke) not in remaining]
        if not removed:
            return False
        page = self.page
        page.undo_stack.append(('erase', removed))
        self._mark_edit()
        if len(page.undo_stack) > _HISTORY:
            del page.undo_stack[0]
        page.redo_stack.clear()
        return True

    def erase_hits(self, path, radius, record=True):
        """Erase whole strokes touched by the eraser path.

        With ``record`` false the caller owns history (see begin/end_erase).
        """
        points = [_xy(point) for point in path]
        _number(radius, 0, _MAX_COORD, 'radius')
        if not points:
            return False
        box = _box(points)
        removed = []
        for index, stroke in enumerate(self.page.strokes):
            if _stroke_hit(stroke, points, box, radius):
                removed.append((index, stroke))
        if not removed:
            return False
        for _, stroke in removed:
            self._drop(self.page.strokes, stroke)
        if record:
            self._record(('erase', removed))
        return True

    def save(self):
        data = {'version': _VERSION, 'active_note': self._active,
                'notes': [_note_data(note) for note in self.notes],
                'trash': [{'index': index, 'note': _note_data(note)} for index, note in self._trash]}
        payload = json.dumps(data, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode('utf-8')
        if len(payload) > _MAX_BYTES:
            raise ValueError('library exceeds the storage size limit')
        _decode(payload)  # Do not replace a valid library with invalid in-memory data.
        self.root.mkdir(parents=True, exist_ok=True)
        _atomic_write(self.path, payload)
