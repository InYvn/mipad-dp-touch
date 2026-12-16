"""Short, interruptible AppKit navigation transitions.

Only presentation layers move. AppKit owns geometry, focus, and all the live
controls, even when a second selection arrives before the first one settles.
"""
import math

import AppKit as A
import Quartz as Q
import objc

from dptouch_motion import DUR


# Timing shared with the existing onboarding and gesture artwork.
_TRAVEL = DUR["page"] - DUR["stagger"]
_LOCAL = DUR["state"]
_FADE = DUR["press"]
_PREFIX = "dpt.navigation."


def enabled(view):
    from dptouch_window import reduce_motion
    window = view.window()
    return bool(window and window.isVisible() and not window.isMiniaturized() and not reduce_motion())


def _curve():
    return Q.CAMediaTimingFunction.functionWithControlPoints____(.22, .68, .24, 1.0)


def _animate(layer, key, start, end, duration, additive=False):
    animation = Q.CABasicAnimation.animationWithKeyPath_(key)
    animation.setFromValue_(start)
    animation.setToValue_(end)
    animation.setAdditive_(additive)
    animation.setDuration_(duration)
    animation.setTimingFunction_(_curve())
    layer.addAnimation_forKey_(animation, _PREFIX+key)


def _clear(layer, recursive=False):
    # Core Animation always stores CATransition under "transition", even with
    # a custom key. Tag it so that AppKit's own transitions remain untouched.
    if layer is None:
        return
    for key in layer.animationKeys() or ():
        if key == "transition":
            animation = layer.animationForKey_(key)
            if animation is None or not animation.valueForKey_("dptNavigation"):
                continue
        elif not str(key).startswith(_PREFIX):
            continue
        layer.removeAnimationForKey_(key)
    if recursive:
        for child in layer.sublayers() or ():
            _clear(child, True)


def stop(view, recursive=False):
    if view is not None:
        _clear(view.layer(), recursive)


def observe(owner):
    center = A.NSNotificationCenter.defaultCenter()
    for name in (A.NSWindowWillCloseNotification, A.NSWindowWillMiniaturizeNotification):
        center.addObserver_selector_name_object_(owner, "stopNavigation:", name, owner.win)
    A.NSWorkspace.sharedWorkspace().notificationCenter().addObserver_selector_name_object_(
        owner, "stopNavigation:", A.NSWorkspaceAccessibilityDisplayOptionsDidChangeNotification, None)


def _fade(view, duration=_FADE):
    """Let the compositor dissolve the previous subtree without a CPU readback."""
    view.setWantsLayer_(True)
    layer = view.layer()
    transition = Q.CATransition.animation()
    transition.setValue_forKey_(True, "dptNavigation")
    transition.setType_(Q.kCATransitionFade)
    transition.setDuration_(duration)
    transition.setTimingFunction_(_curve())
    layer.addAnimation_forKey_(transition, _PREFIX+"change")


def enter(view, dx=0, dy=0, duration=_LOCAL, opacity=.56):
    """The view is already at its final position and clickable."""
    view.setWantsLayer_(True)
    layer = view.layer()
    if dx:
        _animate(layer, "position.x", dx, 0., duration, True)
    if dy:
        _animate(layer, "position.y", dy, 0., duration, True)
    if opacity < 1.:
        _animate(layer, "opacity", opacity, 1., min(duration, _FADE*1.4))


class MDPSelection(A.NSView):
    """The moving highlight under a row of real, unmoving NSButtons."""

    def hitTest_(self, point):
        return None

    def drawRect_(self, dirty):
        from dptouch_window import _line, _is_dark, rgba
        import dptouch_settings_art as art
        dark = _is_dark()
        if self.kind == "tab":
            path = A.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(self.bounds(), 9., 9.)
            (rgba(.32, .32, .34) if dark else A.NSColor.whiteColor()).setFill()
            path.fill()
            _line().setStroke()
            path.setLineWidth_(1.)
            path.stroke()
        else:
            w, h = self.bounds().size
            if self.kind == "side":
                art.fill(art.wash(art.tint(self.tint_key), .15 if dark else .094), 0, 0, w, h, 11)
            else:
                art.fill(art.wash(art.tint("brand"), .14 if dark else .09), 0, 0, w, h, 10)


def marker(parent, selected, first, kind, view_class=MDPSelection):
    view = view_class.alloc().initWithFrame_(selected.frame())
    view.kind = kind
    view.tint_key = getattr(selected, "key", None)
    view.setIdentifier_("line")
    view.setAccessibilityElement_(False)
    view.setWantsLayer_(True)
    parent.addSubview_positioned_relativeTo_(view, A.NSWindowBelow, first)
    return view


def current(view):
    if view is None:
        return None
    layer = view.layer()
    presented = layer.presentationLayer() if layer else None
    return presented.frame() if presented is not None else view.frame()


def _samples(layer, key, values, duration, additive=False):
    a = Q.CAKeyframeAnimation.animationWithKeyPath_(key)
    a.setValues_(values)
    a.setAdditive_(additive)
    a.setDuration_(duration)
    layer.addAnimation_forKey_(a, _PREFIX+key)


def travel(view, origin):
    """Continue from the presentation frame, including an interrupted stretch."""
    if origin is None:
        return
    frame = view.frame()
    layer = view.layer()
    _clear(layer)
    if view.kind == "side":
        distance = origin.origin.y-frame.origin.y
        # Large jumps shouldn't sweep over unrelated group headings.
        short = abs(distance) <= frame.size.height*2.3
        dy = distance if short else math.copysign(23., distance)
        enter(view, dy=dy, opacity=1. if short else .28)
        return
    span = frame.size.width
    offset = origin.origin.x-frame.origin.x
    delta = origin.size.width-span
    if abs(offset)+abs(delta) < .1:
        return
    duration = _TRAVEL if view.kind == "tab" else _LOCAL
    # A little extra width at take-off, then a precise, monotonic landing.
    # Account for NSView-backed layers' leading-edge anchor.
    grow = min(10., abs(offset+delta/2)*.085)
    anchor = layer.anchorPoint().x
    offsets, scales = [], []
    for i in range(33):
        t = i/32.
        rest = (1.-t)**3 * (1.+1.55*t)
        width = delta*rest + grow*4*rest*(1.-rest)
        offsets.append((offset+delta/2)*rest + (anchor-.5)*width)
        scales.append(1.+width/span)
    _samples(layer, "position.x", offsets, duration, True)
    _samples(layer, "transform.scale.x", scales, duration)


def container(parent, frame, name):
    """Children retain their design coordinates. Clip just the changing region."""
    host = A.NSView.alloc().initWithFrame_(frame)
    host.setIdentifier_(name)
    host.setBoundsOrigin_(frame.origin)
    host.setWantsLayer_(True)
    host.layer().setMasksToBounds_(True)
    parent.addSubview_(host)
    return host


class Change:
    """Capture the old selection before replacing the controls, then animate once."""

    def __init__(self, owner, old, new):
        from dptouch_window import TOP_TABS, PAGES, top_destination
        self.host = owner._page_viewport
        deck = self.host.superview()
        self.moving = enabled(self.host)
        stop(deck)
        stop(self.host)
        self.dx = self.dy = 0.
        self.tab = self.side = None
        before, after = top_destination(old[0]), top_destination(new[0])
        if not self.moving:
            stop(owner.c.get("tab_selection"))
            stop(owner.c.get("side_selection"))
        elif before != after:
            tabs = [key for key, _, _ in TOP_TABS]
            self.tab = current(owner.c["tab_selection"])
            self.dx = 25. if tabs.index(after) > tabs.index(before) else -25.
            # Cross-fade the departing sidebar with the page. Toolbar and
            # footer are siblings of this layer and stay perfectly still.
            _fade(deck)
        elif after == "settings":
            pages = [key for key, _, _ in PAGES]
            self.side = current(owner.c.get("side_selection"))
            if new[0] in pages and old[0] in pages:
                # AppKit y grows upwards. The next row arrives from below.
                self.dy = -14. if pages.index(new[0]) > pages.index(old[0]) else 14.
            _fade(self.host)
        else:
            deeper = new[1] or new[0].startswith("plugin:")
            self.dx = 19. if deeper else -19.
            _fade(self.host)
        self.host.setSubviews_([])

    def finish(self, owner):
        if not self.moving:
            return
        if self.tab is not None:
            enter(self.host, dx=self.dx, duration=_TRAVEL, opacity=.82)
            travel(owner.c["tab_selection"], self.tab)
            if "side_selection" in owner.c:
                enter(owner._side_host, dx=10, duration=_TRAVEL, opacity=.68)
        elif self.side is not None and "side_selection" in owner.c:
            # Keep the scroll view within the stationary viewport's clip.
            enter(owner.c["settings_scroll"], dy=self.dy, opacity=.82)
            travel(owner.c["side_selection"], self.side)
            arrow = getattr(owner.c.get("nav_"+owner.page), "glyph", None)
            if arrow is not None:
                enter(arrow, dx=-4, opacity=.32)
        else:
            enter(self.host, dx=self.dx, opacity=.82)


def begin(owner, animate):
    old = getattr(owner, "_rendered_page", None)
    new = (owner.page, bool(getattr(owner, "_quick_active", False)))
    host = getattr(owner, "_page_viewport", None)
    if (not animate or old is None or old == new or owner._onboarding is not None or
            host is None or host.superview() is None):
        return None
    return Change(owner, old, new)


def section(host, old, new):
    if host is None or old == new:
        return
    stop(host)
    if enabled(host):
        _fade(host)
        enter(host, dx=15. if new > old else -15., opacity=.82)

def dissolve(view, duration=_FADE):
    if enabled(view):
        _fade(view, duration)


def settle(views, dx=0, dy=-7):
    """A small content change inside a page. No delays or per-view timers."""
    shown = [v for v in views if v is not None and not v.isHidden()]
    if shown and enabled(shown[0]):
        for view in shown:
            enter(view, dx, dy, duration=_LOCAL*.9, opacity=.38)


class MDPSwitchThumb(A.NSView):
    """Presentation only. The parent checkbox keeps its native input and AX state."""

    painted = False

    def isFlipped(self):
        return True

    def hitTest_(self, point):
        return None

    def drawRect_(self, dirty):
        import dptouch_settings_art as art
        r = self.bounds().size.height/2
        art.dot(art.rgb(0, .08), r, r+.5, r-1.3)
        art.dot(art.rgb(0xFFFFFF, 1 if self.superview().isEnabled() else .64), r, r, r-2)
        self.painted = True

    @objc.python_method
    def sync(self):
        button = self.superview()
        if button is None:
            return
        w, h = button.bounds().size
        target = w-h if button.state() else 0.
        if self.frame().origin.x == target:
            return
        previous = current(self).origin.x
        self.setFrameOrigin_((target, 0))
        _clear(self.layer())
        if self.painted and enabled(self):
            _animate(self.layer(), "position.x", previous-target, 0., DUR["press"]*1.4, True)
