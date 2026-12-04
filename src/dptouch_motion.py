#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""动效设计系统（Motion Design System）。

所有时长、缓动、弹簧、错峰都在这里定义，页面只引用 token，不自己写魔法数字。
两条硬规矩：

* 系统开了「减弱动态效果」时，一切位移/缩放/绘制动画直接落到终态，只保留瞬时反馈；
* 动画必须能被中断：视图销毁 / 页面切换时调 `stop()`，定时器与延迟动画都要停。
"""
import time

import AppKit as A
import objc

# ---------------------------------------------------------------- 时长 (秒)

DUR = {
    "press": 0.12,          # 按钮按压反馈 100–160ms
    "state": 0.22,          # 小型状态切换 180–250ms
    "stagger": 0.05,        # 元素错峰 35–70ms
    "page": 0.34,           # 页面转场 280–400ms
    "connect": 0.46,        # 设备连接反馈 350–600ms
    "brand": 2.3,           # 品牌欢迎动画 2000–2500ms
    "check": 0.34,          # 勾选路径绘制
}

# 品牌动画时间轴 (毫秒, 相对动画起点)
BRAND_TL = {
    "devices": (0, 420),
    "touch": (420, 1020),
    "pen": (1020, 1740),
    "merge": (1740, int(DUR["brand"] * 1000)),
}
BRAND_TAP_END = 0.55
BRAND_PINCH = (BRAND_TAP_END, 1.0)
BRAND_LOGO_SWAP = 0.56  # 收束段内先收起设备场景，再显示 Logo


def reduce_motion():
    """系统「减弱动态效果」。读不到就当没开（宁可动，也不要因为异常卡住界面）。"""
    try:
        return bool(A.NSWorkspace.sharedWorkspace().accessibilityDisplayShouldReduceMotion())
    except Exception:
        return False


# ---------------------------------------------------------------- 缓动

def clamp01(v):
    return 0.0 if v < 0.0 else (1.0 if v > 1.0 else v)


def seg(t_ms, span):
    """把绝对毫秒映射到某一段的 0..1。"""
    start, end = span
    if end <= start:
        return 1.0
    return clamp01((t_ms - start) / float(end - start))


def ease_out_cubic(p):
    p = clamp01(p)
    return 1.0 - (1.0 - p) ** 3


def ease_in_out(p):
    p = clamp01(p)
    return 3 * p * p - 2 * p * p * p


def ease_out_back(p, s=1.55):
    """轻微回弹: 落位时过冲一点再回来，别用弹簧库也别抖成弹簧玩具。"""
    p = clamp01(p) - 1.0
    return 1.0 + p * p * ((s + 1.0) * p + s)


def spring(p, s=1.55):
    """品牌动效里的「弹性到位」：过冲幅度比 ease_out_back 更克制。"""
    p = clamp01(p)
    return 1.0 - (1.0 - p) ** 2 * (1.0 - 0.18 * p)


def lerp(a, b, p):
    return a + (b - a) * p


# ---------------------------------------------------------------- 错峰

def stagger_delay(i, step=None, cap=0.42):
    """第 i 个元素的入场延迟。元素多时封顶，避免最后一屏等太久。"""
    step = DUR["stagger"] if step is None else step
    return min(i * step, cap)


# ---------------------------------------------------------------- 视图动画

_PENDING = set()


class _Delayed(A.NSObject):
    """延迟入场。NSAnimationContext 的 delay 在 AppKit 隐式动画里不生效
    （实测 0.2s 时本该还没出现的文字已经全亮），所以用定时器自己排。"""

    def initWithView_duration_dx_dy_(self, view, duration, dx, dy):
        self = objc.super(_Delayed, self).init()
        if self is None:
            return None
        self.view = view
        self.duration = float(duration)
        self.dx = float(dx)
        self.dy = float(dy)
        return self

    def fire_(self, timer):
        try:
            _reveal(self.view, self.duration, self.dx, self.dy)
        finally:
            _PENDING.discard(self)


def _reveal(view, duration=None, dx=0.0, dy=0.0):
    try:
        from Quartz import CAMediaTimingFunction
        A.NSAnimationContext.beginGrouping()
        ctx = A.NSAnimationContext.currentContext()
        ctx.setDuration_(DUR["state"] if duration is None else duration)
        try:
            ctx.setTimingFunction_(CAMediaTimingFunction.functionWithName_("easeOut"))
        except Exception:
            pass
        view.animator().setAlphaValue_(1.0)
        if dx or dy:
            f = view.frame()
            view.animator().setFrameOrigin_((f.origin.x - dx, f.origin.y + dy))
        A.NSAnimationContext.endGrouping()
    except Exception:
        try:
            view.setAlphaValue_(1.0)
        except Exception:
            pass


def fade_in(view, delay=0.0, duration=None, dy=8.0, dx=0.0):
    """淡入 + 轻微位移；delay 用定时器排（AppKit 的隐式动画不认 delay）。"""
    if view is None:
        return
    duration = DUR["state"] if duration is None else duration
    if reduce_motion() or delay <= 0:
        try:
            view.setWantsLayer_(True)
            if reduce_motion():
                view.setAlphaValue_(1.0)
                return
            f = view.frame()
            view.setAlphaValue_(0.0)
            if dx or dy:
                view.setFrameOrigin_((f.origin.x + dx, f.origin.y - dy))
        except Exception:
            return
        _reveal(view)
        return
    try:
        view.setWantsLayer_(True)
        f = view.frame()
        view.setAlphaValue_(0.0)
        if dx or dy:
            view.setFrameOrigin_((f.origin.x + dx, f.origin.y - dy))
    except Exception:
        return
    # 参数放在 holder 上: NSTextField 这类纯 ObjC 实例不能挂 Python 属性
    holder = _Delayed.alloc().initWithView_duration_dx_dy_(view, duration, dx, dy)
    _PENDING.add(holder)
    A.NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
        delay, holder, "fire:", None, False)


def scrub_in(view, t, delay, duration=None, dy=8.0, dx=0.0):
    """把「某个时刻的入场状态」直接摆好（截图/录帧用，不走定时器）。

    t / delay / duration 都是秒；t 是整段动画的时间。
    """
    if view is None:
        return
    duration = DUR["state"] if duration is None else duration
    p = clamp01((t - delay) / duration) if duration > 0 else 1.0
    try:
        view.setWantsLayer_(True)
        view.setAlphaValue_(p)
        if p < 1.0 and (dy or dx):
            f = view.frame()
            view.setFrameOrigin_((f.origin.x + dx * (1 - p), f.origin.y - dy * (1 - p)))
    except Exception:
        pass


def press_feedback(view, scale=0.97):
    """按下时的轻微缩放：让点击有手感，但不抢内容。"""
    if view is None or reduce_motion():
        return
    try:
        view.setWantsLayer_(True)
        f = view.frame()
        w, h = f.size.width, f.size.height
        target = A.NSMakeRect(f.origin.x + w * (1 - scale) / 2,
                              f.origin.y + h * (1 - scale) / 2, w * scale, h * scale)
        A.NSAnimationContext.beginGrouping()
        ctx = A.NSAnimationContext.currentContext()
        ctx.setDuration_(DUR["press"])
        view.animator().setFrame_(target)
        A.NSAnimationContext.endGrouping()
    except Exception:
        pass


# ---------------------------------------------------------------- 绘制时钟

class Ticker(A.NSObject):
    """60fps 绘制时钟；动画结束自动停表（界面静止时不吃 CPU）。"""

    def initWithView_duration_(self, view, duration):
        self = objc.super(Ticker, self).init()
        if self is None:
            return None
        self.view = view
        self.duration = float(duration)
        self.t0 = None
        self.timer = None
        self.done = False
        return self

    def start(self):
        if self.timer is not None:
            return
        self.t0 = time.monotonic()
        self.done = False
        self.timer = A.NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
            1.0 / 60.0, self, "onFrame:", None, True)
        try:
            self.timer.setTolerance_(0.004)
        except Exception:
            pass

    def stop(self):
        if self.timer is not None:
            try:
                self.timer.invalidate()
            except Exception:
                pass
            self.timer = None

    def elapsed(self):
        return 0.0 if self.t0 is None else (time.monotonic() - self.t0)

    def onFrame_(self, timer):
        elapsed = self.elapsed()
        try:
            frame = getattr(self.view, "animation_frame", None)
            if frame is not None:
                frame(min(elapsed, self.duration))
            self.view.setNeedsDisplay_(True)
        except Exception:
            self.stop()
            return
        if elapsed >= self.duration:
            if not self.done:
                self.done = True
                try:
                    self.view.animation_finished()
                except Exception:
                    pass
            self.stop()


def animate_check(view, progress):
    """勾选框的路径绘制进度 0..1（由视图自己画）。"""
    try:
        view.set_check_progress(progress)
    except Exception:
        pass
