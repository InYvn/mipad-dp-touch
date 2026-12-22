"""Small adapter for one built-in controller. No host, discovery or code loader."""
from pathlib import Path

import product

STANDALONE = True
owner = None
binding = None
_test_root = None


def dp_layout():
    return binding.layout() if binding is not None else None


def data_dir(plugin_id):
    if plugin_id != product.BRAND.lower() or plugin_id not in ('touchport', 'touchcanvas'):
        raise PermissionError("此应用没有该数据目录的访问入口。")
    base = Path.home()/'Library'/'Application Support' if _test_root is None else _test_root
    root = base/product.BRAND
    root.mkdir(exist_ok=True, parents=True, mode=0o700)
    if root.is_symlink() or not root.is_dir():
        raise PermissionError("需要独立的应用数据目录。")
    return str(root)


def pen_pressure(event):
    """Only inspect events already delivered to the drawing view by AppKit."""
    import Quartz as Q
    try:
        if (event.type() == Q.kCGEventTabletPointer or
                event.subtype() == Q.kCGEventMouseSubtypeTabletPoint):
            value = float(event.pressure())
            if 0 <= value <= 1:
                return value
    except (AttributeError, TypeError, ValueError, OverflowError):
        pass
    return None


def ink_text(controller, action='open'):
    if (product.BRAND not in ('TouchInk', 'TouchStage') or owner is None
            or controller is not owner.controller):
        return '当前窗口没有选中的笔迹。'
    return product.request(owner, controller, action)


def page_navigation(controller, action):
    if product.BRAND != 'TouchStage' or owner is None or controller is not owner.controller:
        return {'ok': False, 'reason': '请先回到讲者窗口。'}
    return owner.gestures.request(action)
