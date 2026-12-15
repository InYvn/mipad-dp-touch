#!/usr/bin/env python3
"""Exercise the native navigation, not the HTML reference."""
import sys
from pathlib import Path

import AppKit as A

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import dptouch_window as W
import dptouch_mirror as MIRROR
from dptouch_brightness import BrightnessProbe


class App:
    cfg = {}
    enabled = False
    mirror_preview = MIRROR.Preview()
    brightness_probe = BrightnessProbe()

    def target_choices(self):
        return [('auto', '自动')]

    def autostart_status(self):
        return {'enabled': False, 'needs_approval': False, 'mechanism': 'test'}

    def log(self, msg):
        print(msg)


A.NSApplication.sharedApplication()
w = W.SettingsWindow.alloc().initWithApp_appName_version_(App(), 'Mipad DP Touch', 'test')
w._relayout = lambda **kw: (w.c.clear(), [v.removeFromSuperview() for v in list(w.win.contentView().subviews())], w._layout())
assert w.c.get('tab_device') is not None, 'missing top-level device navigation'


def click(key):
    b = w.c[key]
    assert A.NSApp.sendAction_to_from_(b.action(), b.target(), b), key


click('tab_extensions')
assert w.page == 'plugins' and 'market_scroll' in w.c


def _labels(view):
    for sub in view.subviews():
        if isinstance(sub, A.NSTextField):
            yield sub
        yield from _labels(sub)


# 分组标题必须完整: NSTextField 的 cell 内边距会把最后一个汉字截掉过。
_group_titles = {'已安装', '可探索的插件', '第三方工具'}
_seen_groups = set()
for _lab in _labels(w.win.contentView()):
    _text = _lab.stringValue()
    if _text in _group_titles:
        _seen_groups.add(_text)
        _need = float(_lab.attributedStringValue().size().width)
        assert _lab.frame().size.width >= _need + 8, (
            'group title clipped: %r frame=%g need=%g'
            % (_text, _lab.frame().size.width, _need))
assert {'已安装', '第三方工具'} <= _seen_groups, _seen_groups
click('extension_filter_2')
assert getattr(w, '_extension_filter') == 2
assert 'mk_dpinwindow_main' in w.c and 'mk_touchcanvas_main' not in w.c
click('extension_filter_0')
assert 'mk_touchcanvas_main' in w.c
click('tab_settings')
assert w.page == 'general'
for page in ('appearance', 'display', 'touch', 'gestures', 'permissions', 'runtime'):
    click('nav_' + page)
    assert w.page == page
    if page == 'display':
        assert not w.c['dp_brightness_check'].isEnabled()
        assert not w.c['dp_dim'].isEnabled() and not w.c['mirror_action'].isEnabled()
        assert w.c['mirror_measure'].isHidden()
        assert not w.app.brightness_probe.child
click('tab_device')
assert w.page == 'overview' and 'nav_runtime' not in w.c
click('tab_settings')
assert w.page == 'runtime', 'settings must remember the last category'

# 设备工作台的三项状态都能直达对应设置, 且顶部导航随之切换。
click('tab_device')
for metric, page in (('wb_display', 'display'), ('wb_touch', 'touch'), ('wb_pen', 'gestures')):
    click(metric)
    assert w.page == page, (metric, w.page)
    click('tab_device')
click('wb_permissions')
assert w.page == 'permissions'
click('tab_device')
click('wb_config')
assert w.page == 'general'
print('PASS: native device, extensions, grouped titles, all seven settings '
      'categories, workbench shortcuts and remembered selection')
