"""Read-only layout shared by the DP-in extensions.

Every coordinate is in logical points. frame/visible are AppKit (bottom left),
work is the menu-bar and Dock-safe AX rectangle (top left). Snapshot equality
is deliberately sensitive to the physical tablet even while mirroring.
"""
import math


def _rect(values):
    if not isinstance(values, (tuple, list)) or len(values) != 4:
        return None
    if not all(type(v) in (float, int) and -100000 <= v <= 100000 for v in values):
        return None
    return tuple(values) if min(values[2:]) >= 1 else None


def _contains(outer, inner):
    return all(outer[i] <= inner[i] and inner[i] + inner[i+2] <= outer[i] + outer[i+2]
               for i in (0, 1))


def resolve(infos, screens, primary):
    """Return None on ambiguity, sleep, incomplete enumeration or transition."""
    from dptouch_display import match_kind
    if not infos or not screens:
        return None
    ids = [d.get("id") for d in infos]
    entries = [s.get("id") for s in screens]
    if (any(type(i) is not int or i <= 0 for i in [*ids, *entries, primary])
            or len(set(ids)) != len(ids) or len(set(entries)) != len(entries)
            or primary not in entries or not set(entries).issubset(ids)
            or any(d.get("sleeping") or d.get("mirror_unknown") for d in infos)):
        return None
    tablets = [d for d in infos if not d.get("builtin") and match_kind(d) == "known"]
    if len(tablets) != 1:
        return None
    tablet = tablets[0]
    pid = tablet["id"]
    mirrored = bool(tablet.get("mirrored"))
    if mirrored:
        # There is one drawable screen in the supported mirror arrangement.
        if (len(ids) != 2 or entries != [primary] or pid == primary
                or tablet.get("mirror_of") != primary or
                not all(d.get("mirrored") and (d["id"] == pid or not d.get("mirror_of")) for d in infos)):
            return None
    elif (set(entries) != set(ids) or any(d.get("mirrored") or d.get("mirror_of") for d in infos)):
        return None
    main = _rect(next(s for s in screens if s["id"] == primary).get("frame"))
    if not main or main[:2] != (0, 0):
        return None
    result = []
    for s in sorted(screens, key=lambda s: s["id"]):
        d = next(d for d in infos if d["id"] == s["id"])
        frame, visible, bounds = _rect(s.get("frame")), _rect(s.get("visible")), _rect(d.get("bounds"))
        if not frame or not visible or not bounds or not _contains(frame, visible):
            return None
        x, y, w, h = frame
        if any(abs(a-b) > 1 for a, b in zip((x, main[3]-y-h, w, h), bounds)):
            return None
        x, y, w, h = visible
        work = (math.ceil(x), math.ceil(main[3]-y-h),
                math.floor(x+w) - math.ceil(x), math.floor(main[3]-y) - math.ceil(main[3]-y-h))
        if min(work[2:]) < 1:
            return None
        result.append(dict(id=s["id"], name=str(d.get("name") or "显示器")[:96],
                           builtin=bool(d.get("builtin")), frame=frame, visible=visible, work=work,
                           rotation=d.get("rotation", 0)))
    return dict(tablet=pid, drawing=primary if mirrored else pid, primary=primary,
                mirrored=mirrored, rotation=tablet.get("rotation", 0), screens=result)


def _pen_surface(layout, panel, engine):
    """Expose just the drawing geometry, never the pen, host or chosen Mac origin."""
    if not layout or getattr(panel, "picker", None) is not None:
        return None
    if getattr(panel, "routing", False) is not True:
        return layout
    plan = engine.active_digitizer()
    if not plan or plan is not panel.plan or layout["mirrored"]:
        return None
    d = plan.source.layout
    frames = {s["id"]: (s["frame"], s["rotation"]) for s in layout["screens"]}
    primary = d.tablet if plan.source.tablet_primary else d.primary
    if (d.tablet != layout["tablet"] or primary != layout["primary"] or
            frames != {d.primary: (plan.source.drawing_frame(), d.rotations[0]),
                       d.tablet: (plan.source.tablet_frame, d.rotations[1])}):
        return None
    return dict(layout, pen_area=dict(view=plan.guide, size=plan.region[2:],
                                      turn=(d.rotations[1]-plan.source.angle) % 360,
                                      crop=plan.crop, session=panel.session))


def current(host):
    if not host or not host.enabled or getattr(host, "_quitting", False):
        return None
    if (getattr(host, "_pen_guide_window", None) is not None or
            host.mirror_preview.phase not in ("idle", "kept")):
        return None
    try:
        from AppKit import NSScreen
        import Quartz as Q
        import dptouch_display as DP
        infos = DP.input_displays()
        if not infos:
            return None
        err, online, count = Q.CGGetOnlineDisplayList(32, None, None)
        if err or count != len(infos) or set(online) != {d["id"] for d in infos}:
            return None
        if any(Q.CGDisplayIsAsleep(i) for i in online):
            return None
        def rect(frame):
            return (*frame.origin, *frame.size)
        screens = [dict(id=int(s.deviceDescription()["NSScreenNumber"]),
                        frame=rect(s.frame()), visible=rect(s.visibleFrame())) for s in NSScreen.screens()]
        layout = resolve(infos, screens, int(Q.CGMainDisplayID()))
        return _pen_surface(layout, getattr(host, "_digitizer_ui", None), getattr(host, "engine", None))
    except Exception:
        return None
