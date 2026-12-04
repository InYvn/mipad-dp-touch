#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""品牌动画自检：时间轴分段、减弱动态、关键帧出图。

    python tools/selftest_brand.py               # 只跑断言
    python tools/selftest_brand.py --shots DIR   # 另出一组关键帧 PNG
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "src"))

import AppKit as A      # noqa: E402

import dptouch_art as ART        # noqa: E402
import dptouch_motion as M       # noqa: E402
import dptouch_window as UI      # noqa: E402

FAILED = []
N = [0]
W, H = ART.BrandStage.W, ART.BrandStage.H


def check(name, got, want):
    N[0] += 1
    if got != want:
        FAILED.append(name)
        print("  ✗ %s\n     期望 %r\n     实际 %r" % (name, want, got))


def check_true(name, ok, detail=""):
    N[0] += 1
    if not ok:
        FAILED.append(name)
        print("  ✗ %s%s" % (name, " | " + detail if detail else ""))


def _bitmap(view):
    view.setNeedsDisplay_(True)
    rect = view.bounds()
    rep = view.bitmapImageRepForCachingDisplayInRect_(rect)
    A.NSGraphicsContext.saveGraphicsState()
    A.NSGraphicsContext.setCurrentContext_(
        A.NSGraphicsContext.graphicsContextWithBitmapImageRep_(rep))
    UI._page_bg().setFill()
    A.NSBezierPath.fillRect_(A.NSMakeRect(0, 0, rep.pixelsWide(), rep.pixelsHigh()))
    A.NSGraphicsContext.restoreGraphicsState()
    view.cacheDisplayInRect_toBitmapImageRep_(rect, rep)
    return rep


def _shot(view, path):
    rep = _bitmap(view)
    data = rep.representationUsingType_properties_(A.NSBitmapImageFileTypePNG, {})
    return bool(data.writeToFile_atomically_(path, True))


def main():
    shots = None
    if "--shots" in sys.argv:
        shots = sys.argv[sys.argv.index("--shots") + 1]
        os.makedirs(shots, exist_ok=True)
    A.NSApplication.sharedApplication()

    print("== 时间轴分段")
    tl = M.BRAND_TL
    check("连接段起点", tl["devices"][0], 0)
    segments = [tl[key] for key in ("devices", "touch", "pen", "merge")]
    check_true("四段按顺序衔接", all(a[1] == b[0] for a, b in zip(segments, segments[1:])))
    check_true("总时长 2.0–2.5s", 2000 <= tl["merge"][1] <= 2500, str(tl["merge"]))
    check("t=0 时触摸段为 0", M.seg(0, tl["touch"]), 0.0)
    check("t=600 触摸段已开始", M.seg(600, tl["touch"]) > 0, True)
    check("t=900 尚未进入书写段", M.seg(900, tl["pen"]), 0.0)
    check("t=1300 书写段进行中", 0 < M.seg(1300, tl["pen"]) < 1, True)
    check("收束段结束时归 1", M.seg(tl["merge"][1], tl["merge"]), 1.0)

    print("== 实际绘制不会叠场景、输入动作或屏幕内容")
    probe = ART.BrandStage.alloc().initWithFrame_(A.NSMakeRect(0, 0, W, H))
    draw = {}
    def track(name, visible):
        original = getattr(probe, name)
        def wrapper(*args, **kwargs):
            if visible(*args, **kwargs):
                draw[name] = draw.get(name, 0) + 1
            return original(*args, **kwargs)
        setattr(probe, name, wrapper)

    for name in ("_draw_devices", "_draw_finger", "_draw_ink", "_draw_pen_body",
                 "_draw_screen_lines", "_draw_tablet_content"):
        track(name, lambda *args, **kwargs: args[-1] > 0)
    track("_draw_logo", lambda p: p > 0)
    ghosts, double_content, double_input, stray_pen = [], [], [], []
    for ms in range(20, tl["merge"][1] + 1, 20):
        draw.clear()
        probe.setFixedTime_(ms)
        _bitmap(probe)
        if draw.get("_draw_devices") and draw.get("_draw_logo"):
            ghosts.append(ms)
        if draw.get("_draw_tablet_content") and draw.get("_draw_screen_lines", 0) > 1:
            double_content.append(ms)
        if draw.get("_draw_finger") and draw.get("_draw_pen_body"):
            double_input.append(ms)
        if ms >= tl["merge"][0] and draw.get("_draw_pen_body"):
            stray_pen.append(ms)
    check("设备场景与 Logo 没有同帧可见", ghosts, [])
    check("平板没有两套内容条叠加", double_content[:3], [])
    check("手指与笔身不同时出现", double_input, [])
    check("收尾不残留笔身", stray_pen[:3], [])

    print("== 缓动与错峰")
    check("ease_out_back 过冲后回落", M.ease_out_back(1.0), 1.0)
    check_true("ease_out_back 中途过冲", M.ease_out_back(0.7) >= 1.0 - 0.02)
    check("错峰封顶", M.stagger_delay(50), 0.42)
    check("错峰线性", round(M.stagger_delay(3), 3), round(3 * M.DUR["stagger"], 3))

    print("== 延迟入场真的会等（AppKit 隐式动画不认 delay）")
    lab = UI._label("延迟", A.NSMakeRect(0, 0, 80, 18))
    M.fade_in(lab, delay=0.12, duration=0.05)
    check("刚排上时不可见", lab.alphaValue(), 0.0)
    A.NSRunLoop.currentRunLoop().runUntilDate_(
        A.NSDate.dateWithTimeIntervalSinceNow_(0.30))
    check("到点后出现", lab.alphaValue(), 1.0)

    print("== 舞台生命周期")
    st = ART.BrandStage.alloc().initWithFrame_(A.NSMakeRect(0, 0, W, H))
    st.setFixedTime_(0)
    check("t=0 未完成", st.finished, False)
    st.setFixedTime_(M.DUR["brand"] * 1000.0)
    check("终点标记完成", st.finished, True)
    check("内容边界等于舞台", st.content_box(), (0.0, 0.0, W, H))

    print("== 实时时钟会推动舞台绘制，而不是只跳到最后一帧")
    with_motion = M.reduce_motion
    M.reduce_motion = lambda: False
    live = ART.BrandStage.alloc().initWithFrame_(A.NSMakeRect(0, 0, W, H))
    try:
        live.start()
        A.NSRunLoop.currentRunLoop().runUntilDate_(
            A.NSDate.dateWithTimeIntervalSinceNow_(0.30))
        check_true("实播时间进入中间帧", 0 < live.t_ms < M.DUR["brand"] * 1000,
                   "t=%.0fms" % live.t_ms)
        A.NSRunLoop.currentRunLoop().runUntilDate_(
            A.NSDate.dateWithTimeIntervalSinceNow_(M.DUR["brand"]))
        check("实播自然结束", live.finished, True)
        check("实播停在最终帧", live.t_ms, M.DUR["brand"] * 1000)
    finally:
        live.stop()
        M.reduce_motion = with_motion

    print("== 减弱动态：直接到终态，不留动画")
    real = M.reduce_motion
    M.reduce_motion = lambda: True
    try:
        st2 = ART.BrandStage.alloc().initWithFrame_(A.NSMakeRect(0, 0, W, H))
        st2.start()
        check("减弱动态时直接完成", st2.finished, True)
        check("减弱动态时不起定时器", st2._ticker, None)
        link2 = ART.LinkStage.alloc().initWithFrame_(
            A.NSMakeRect(0, 0, ART.LinkStage.W, ART.LinkStage.H))
        link2.setState_pen_touch_(True, False, False)
        check("减弱动态时连接反馈不播", link2.fx, None)
    finally:
        M.reduce_motion = real

    print("== 连接页插画只在状态变化时反馈")
    link = ART.LinkStage.alloc().initWithFrame_(A.NSMakeRect(0, 0, ART.LinkStage.W,
                                                             ART.LinkStage.H))
    link.setState_pen_touch_(False, False, False)
    check("初始无反馈", link.fx, None)
    link.setState_pen_touch_(True, False, False)
    check_true("插入显示器 -> 播一次连接反馈", link.fx is not None, str(link.fx))
    link.fx = None
    link.setState_pen_touch_(True, False, False)
    check("重复同状态不重播", link.fx, None)

    print("== 勾选只在第一次授权时画")
    cm = ART.CheckMark.alloc().initWithFrame_(A.NSMakeRect(0, 0, 20, 20))
    cm.setOn_animate_(True, True)
    check("授权后进度归零等动画", cm.progress, 0.0)
    cm.animation_finished()
    check("动画结束进度到 1", cm.progress, 1.0)
    cm.setOn_animate_(True, True)          # 已授权再渲染一次不该重播
    check("已授权不重播", cm.progress, 1.0)

    if shots:
        print("== 关键帧出图 ->", shots)
        stage = ART.BrandStage.alloc().initWithFrame_(A.NSMakeRect(0, 0, W, H))
        for ms in (120, 300, 520, 700, 860, 1150, 1400, 1700, 1950, 2200, 2450):
            stage.setFixedTime_(ms)
            p = os.path.join(shots, "t%04d.png" % ms)
            check_true("t=%d 出图" % ms, _shot(stage, p), p)

    print()
    if FAILED:
        print("失败 %d 项:" % len(FAILED))
        for name in FAILED:
            print("  ✗", name)
        return 1
    print("共 %d 项断言, 全部通过" % N[0])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
