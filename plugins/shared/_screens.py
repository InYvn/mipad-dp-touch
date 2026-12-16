"""Resolve (controls/original, tablet) from one verified DP-in snapshot.

The tablet ID comes from the host. A tablet can own the menu bar, so the
other display must then be unique. Never pick by name, position or list order.
"""


def _rect(rect):
    return (isinstance(rect,(list,tuple)) and len(rect)==4 and
            all(type(v) in (int,float) and -100000<=v<=100000 for v in rect)
            and min(rect[2:])>=1)


def _valid(screen):
    if not isinstance(screen,dict):
        return False
    frame,visible = screen.get("frame"),screen.get("visible")
    return (type(screen.get("id")) is int and screen["id"]>0 and
            type(screen.get("rotation")) in (int,float) and screen["rotation"] in (0,90,180,270)
            and _rect(frame) and _rect(visible) and
            all(frame[i]<=visible[i] and visible[i]+visible[i+2]<=frame[i]+frame[i+2]
                for i in (0,1)))


def resolve(layout, *, two_only=True, pen=False, minimum=(1,1), tablet_minimum=None):
    """Return the ordered pair and an empty string, or None and a user hint."""
    if not isinstance(layout,dict):
        return None,"请连接小米平板，开启触控并使用扩展显示。"
    if layout.get("mirrored") is True:
        return None,"请在系统显示器设置中改用扩展显示。"
    if not pen and "pen_area" in layout:
        return None,"请先退出数位板模式。"
    invalid = None,"无法确认两块屏幕的位置，请检查显示器排列。"
    screens = layout.get("screens")
    if (layout.get("mirrored") is not False or
            any(type(layout.get(k)) is not int for k in ("primary","tablet","drawing")) or
            layout["drawing"]!=layout["tablet"] or not isinstance(screens,(list,tuple))
            or not all(_valid(s) for s in screens)):
        return invalid
    by_id = {s["id"]:s for s in screens}
    main,pad = by_id.get(layout["primary"]),by_id.get(layout["tablet"])
    if (len(by_id)!=len(screens) or not pad or not main or pad.get("builtin") is not False
            or tuple(main["frame"][:2])!=(0,0)):
        return invalid
    if len(screens)<2:
        return None,"请再连接一块屏幕，并使用扩展显示。"
    if len(screens)>2 and (two_only or main is pad):
        return None,"请只保留小米平板和另一块扩展显示器。"
    control = main if main is not pad else next(s for s in screens if s is not pad)
    a,b = control["frame"],pad["frame"]
    if all(max(a[i],b[i]) < min(a[i]+a[i+2],b[i]+b[i+2]) for i in (0,1)):
        return invalid
    for screen,label,(w,h) in ((control,"另一屏",minimum),(pad,"平板",tablet_minimum or minimum)):
        if screen["visible"][2]<w or screen["visible"][3]<h:
            return None,f"{label}可用区域至少需要 {w:g} × {h:g} 点。"
    return (control,pad),""
