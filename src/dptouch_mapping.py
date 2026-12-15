"""Read-only DP-in input geometry. Normalized positions use a top-left origin.

Rotate raw tablet coordinates into the user's orientation first, then remove
centered bars. This module never reconfigures a display or applies an EDID.
"""
from dataclasses import dataclass
import math
import dptouch_viewport as VP


ROTATIONS = ('auto', 0, 90, 180, 270)
FITS = ('auto', 'full', 'fit')
FULL = (0., 0., 1., 1.)


def rotation(value):
    if type(value) is int and value in ROTATIONS:
        return value
    return 'auto'


def fit(value):
    return value if value in FITS else 'auto'


def system_angle(value):
    if type(value) in (int, float) and value in ROTATIONS:
        return int(value)
    return 0


@dataclass(frozen=True)
class PanelMap:
    angle: int = 0
    viewport: tuple = FULL
    mirrored: bool = False

    @property
    def identity(self):
        return self.angle == 0 and self.viewport == FULL

    @property
    def bars(self):
        return self.viewport != FULL

    def tilt(self, x, y):
        # AppKit tablet tilt and display coordinates both increase downwards.
        if self.angle == 90:
            return -y, x
        if self.angle == 180:
            return -x, -y
        if self.angle == 270:
            return y, -x
        return x, y

    def point(self, x, y):
        if self.angle == 90:
            x, y = 1 - y, x
        elif self.angle == 180:
            x, y = 1 - x, 1 - y
        elif self.angle == 270:
            x, y = y, 1 - x
        if self.bars:
            left, top, width, height = self.viewport
            # Include both image edges. Reject touches in the bars rather
            # than pinning them to the nearest menu or Dock item.
            if not (left - 1e-12 <= x <= left + width + 1e-12 and
                    top - 1e-12 <= y <= top + height + 1e-12):
                return None
            x, y = (x - left) / width, (y - top) / height
        return min(1., max(0., x)), min(1., max(0., y))

    def contacts(self, contacts):
        """Cancel the entire snapshot if any active finger is in a bar."""
        if self.identity:
            return contacts
        out = []
        for cid, x, y in contacts:
            point = self.point(x, y)
            if point is None:
                return None
            out.append((cid, *point))
        return tuple(out)


class Contact:
    """Retain *raw* axes between callbacks; never mix them with rotated ones.

    If a contact starts outside the picture or crosses a bar, do not start a
    new click when that same contact later moves into the picture.
    """
    def __init__(self):
        self.x = self.y = None
        self.inside = False
        self.blocked = False
        self.down = False

    def move(self, mapping, x=None, y=None):
        if x is not None:
            self.x = x
        if y is not None:
            self.y = y
        if self.x is None or self.y is None:
            return None
        point = mapping.point(self.x, self.y)
        self.inside = point is not None
        if self.down and not self.inside:
            self.blocked = True
        return None if self.blocked else point

    def tip(self, down):
        self.down = bool(down)
        if not down:
            self.blocked = False
        elif not self.inside:
            self.blocked = True
        return not self.blocked


def for_target(target, cfg):
    rect = target.get('rect')
    if (not target.get('panel') or not target.get('takeover') or target.get('kind') == 'auto'
            or not rect or len(rect) != 4):
        return PanelMap()
    w, h = rect[2:]
    if not all(isinstance(i, (int, float)) and math.isfinite(i) and i > 0 for i in (w, h)):
        return PanelMap()
    angle = rotation(cfg.get('panel_rotation'))
    if angle == 'auto':
        angle = system_angle(target.get('rotation'))
    policy = fit(cfg.get('panel_fit'))
    mirrored = target.get('mirrored') is True
    if policy == 'auto' and mirrored:
        measured = VP.lookup(cfg.get('mirror_viewports'), VP.surface(target, angle))
        if measured is not None:
            return PanelMap(angle, measured, True)
    view = FULL
    if policy == 'fit' or (policy == 'auto' and mirrored):
        # A verified MI DISPLAY has a 3408 x 2272 panel. Desktop bounds,
        # including the mirror primary, are already in the final orientation.
        panel_aspect = 2 / 3 if angle in (90, 270) else 3 / 2
        scale = (w / h) / panel_aspect
        if scale < .999:
            view = ((1 - scale) / 2, 0., scale, 1.)
        elif scale > 1.001:
            view = (0., (1 - 1 / scale) / 2, 1., 1 / scale)
    return PanelMap(angle, view, mirrored)
