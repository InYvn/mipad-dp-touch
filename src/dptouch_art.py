#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""引导页的自绘美术件：品牌动效舞台、连接状态插画、勾选路径、行图标。

拆出来是因为 dptouch_onboarding.py 已经够长（布局 + 状态），这些只负责「画」。
所有绘制都用 NSBezierPath，不依赖 SF Symbols（本机 PyObjC 没绑那套 API）。
"""
import math
import time

import AppKit as A
import objc

import dptouch_motion as M
import dptouch_edid as ED
import dptouch_window as UI

# 青蓝强调色（取自 logo 的触控波纹），品牌红来自 UI.brand_color()
CYAN = (0.31, 0.76, 0.88)


def cyan(a=1.0):
    r, g, b = CYAN
    return A.NSColor.colorWithCalibratedRed_green_blue_alpha_(r, g, b, a)


def brand(a=1.0):
    return UI.brand_color(a)


def _dark():
    return UI._is_dark()


def _dim(a=1.0):
    return UI._color("secondaryLabelColor").colorWithAlphaComponent_(a)


def _round(rect, r, fill=None, stroke=None, width=1.0):
    p = A.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(rect, r, r)
    if fill is not None:
        fill.setFill()
        p.fill()
    if stroke is not None:
        stroke.setStroke()
        p.setLineWidth_(width)
        p.stroke()
    return p


def _cubic(p0, p1, p2, p3, t):
    mt = 1.0 - t
    x = (mt ** 3) * p0[0] + 3 * mt * mt * t * p1[0] + 3 * mt * t * t * p2[0] + (t ** 3) * p3[0]
    y = (mt ** 3) * p0[1] + 3 * mt * mt * t * p1[1] + 3 * mt * t * t * p2[1] + (t ** 3) * p3[1]
    return (x, y)


def _cubic_tangent(p0, p1, p2, p3, t):
    mt = 1.0 - t
    dx = (3 * mt * mt * (p1[0] - p0[0]) + 6 * mt * t * (p2[0] - p1[0])
          + 3 * t * t * (p3[0] - p2[0]))
    dy = (3 * mt * mt * (p1[1] - p0[1]) + 6 * mt * t * (p2[1] - p1[1])
          + 3 * t * t * (p3[1] - p2[1]))
    return dx, dy


# ---------------------------------------------------------------- 品牌舞台

class BrandStage(A.NSView):
    """欢迎页的品牌动画舞台：连接 → 触摸 → 书写 → 收束成 logo。

    一帧一帧画（60fps 定时器），因为笔迹粗细、触点与内容同步这些必须自己控制；
    动完停在终态，定时器自停，界面静止时 0 CPU。
    """

    W, H = 420.0, 236.0

    def initWithFrame_(self, rect):
        self = objc.super(BrandStage, self).initWithFrame_(rect)
        if self is None:
            return None
        self.t_ms = 0.0
        self.finished = False
        self._ticker = None
        self._logo = None
        self._fixed = None          # 截图 / 自检: 固定某个时刻
        self.on_finished = None
        return self

    # ---------------- 生命周期 ----------------

    def start(self):
        if self._fixed is not None:
            self.t_ms = float(self._fixed)
            self.finished = self.t_ms >= M.DUR["brand"] * 1000.0
            self.setNeedsDisplay_(True)
            return
        if M.reduce_motion():
            self.t_ms = M.DUR["brand"] * 1000.0
            self.finished = True
            self.setNeedsDisplay_(True)
            return
        self.t_ms = 0.0
        self.finished = False
        self._ticker = M.Ticker.alloc().initWithView_duration_(self, M.DUR["brand"])
        self._ticker.start()

    def stop(self):
        if self._ticker is not None:
            self._ticker.stop()
            self._ticker = None

    def setFixedTime_(self, ms):
        self._fixed = float(ms)
        self.stop()
        self.t_ms = float(ms)
        self.finished = self.t_ms >= M.DUR["brand"] * 1000.0
        self.setNeedsDisplay_(True)

    @objc.python_method
    def animation_frame(self, elapsed):
        self.t_ms = elapsed * 1000.0

    def animation_finished(self):
        self.finished = True
        self.t_ms = M.DUR["brand"] * 1000.0
        self.setNeedsDisplay_(True)
        cb = self.on_finished
        if callable(cb):
            try:
                cb()
            except Exception:
                pass

    def content_box(self):
        return (0.0, 0.0, self.W, self.H)

    # ---------------- 绘制 ----------------

    def drawRect_(self, dirty):
        t = self.t_ms
        b = self.bounds()
        ctx = A.NSGraphicsContext.currentContext()
        ctx.saveGraphicsState()
        try:
            self._draw(t, b.size.width, b.size.height)
        finally:
            ctx.restoreGraphicsState()

    @objc.python_method
    def _draw(self, t, w, h):
        sx = w / self.W
        sy = h / self.H
        ctx = A.NSGraphicsContext.currentContext()
        ctx.saveGraphicsState()
        try:
            tf = A.NSAffineTransform.transform()
            tf.scaleXBy_yBy_(sx, sy)
            tf.concat()
            self._draw_scene(t)
        finally:
            ctx.restoreGraphicsState()

    # ---------------- 场景 ----------------

    MAC = (22.0, 128.0, 170.0, 98.0)
    TAB = (252.0, 112.0, 128.0, 112.0)

    @objc.python_method
    def _draw_scene(self, t):
        ms = t
        p_dev = M.seg(ms, M.BRAND_TL["devices"])
        p_touch = M.seg(ms, M.BRAND_TL["touch"])
        p_merge = M.seg(ms, M.BRAND_TL["merge"])

        swap = M.BRAND_LOGO_SWAP
        if p_merge >= swap:
            self._draw_logo(M.seg(p_merge, (swap, 1.0)))
            return  # 同一帧只绘制设备场景或 Logo，避免重影

        appear = M.ease_out_back(p_dev, 1.35)
        # 收束: 整场缩到中间，给 logo 让位
        collapse = M.seg(p_merge, (0.0, swap))
        merge_scale = M.lerp(1.0, 0.34, M.ease_in_out(collapse))
        scene_alpha = 1.0 - M.ease_in_out(M.seg(collapse, (0.35, 1.0)))
        cx, cy = 210.0, 140.0 - 12.0 * collapse

        if scene_alpha > 0.01:
            ctx = A.NSGraphicsContext.currentContext()
            ctx.saveGraphicsState()
            try:
                tf = A.NSAffineTransform.transform()
                tf.translateXBy_yBy_(cx, cy)
                tf.scaleXBy_yBy_(merge_scale, merge_scale)
                tf.translateXBy_yBy_(-210.0, -140.0)
                tf.concat()
                self._draw_cable(p_dev, p_touch, scene_alpha)
                self._draw_devices(appear, p_dev, p_touch, scene_alpha)
                if 0 < p_touch < 1:
                    self._draw_touch(p_touch, scene_alpha)
                if ms > M.BRAND_TL["pen"][0]:
                    self._draw_pen(ms, scene_alpha)
            finally:
                ctx.restoreGraphicsState()

    @objc.python_method
    def _draw_devices(self, appear, p_dev, p_touch, alpha):
        mx, my, mw, mh = self.MAC
        tx, ty, tw, th = self.TAB
        off = (1.0 - appear) * 20.0
        alpha = alpha * M.ease_out_cubic(M.clamp01(p_dev * 3.0))
        # Mac
        screen = A.NSMakeRect(mx - off, my, mw, mh)
        _round(screen, 9, fill=_well(alpha), stroke=_line(alpha), width=1.4)
        # 屏幕点亮: 从中间向两侧
        lit = M.clamp01((p_dev - 0.40) / 0.32) if p_dev < 1 else 1.0
        lit_tab = M.clamp01((p_dev - 0.55) / 0.36) if p_dev < 1 else 1.0
        if lit > 0:
            inner = A.NSInsetRect(screen, 7, 7)
            glow = brand(0.16 * lit * alpha)
            glow.setFill()
            A.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(inner, 5, 5).fill()
            self._draw_screen_lines(inner, lit, alpha, count=3)
        # 支架
        _round(A.NSMakeRect(mx + mw * 0.44 - off, my - 11, mw * 0.12, 11), 2,
               fill=_line(alpha))
        _round(A.NSMakeRect(mx + mw * 0.30 - off, my - 16, mw * 0.40, 6), 3,
               fill=_line(alpha))

        # 平板
        tab = A.NSMakeRect(tx + off, ty, tw, th)
        _round(tab, 14, fill=_well(alpha), stroke=_line(alpha), width=1.6)
        inner = A.NSInsetRect(tab, 7, 7)
        _round(inner, 9, fill=_screen_bg(alpha))
        if lit_tab > 0:
            cyan(0.14 * lit_tab * alpha).setFill()
            A.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(inner, 8, 8).fill()
            self._draw_tablet_content(inner, p_touch, lit_tab * alpha)

    @objc.python_method
    def _draw_screen_lines(self, rect, p, alpha, count=3):
        bar = _dim(0.30 * alpha)
        bar.setFill()
        for i in range(count):
            wfac = (0.52, 0.40, 0.30)[i % 3]
            y = rect.origin.y + rect.size.height * (0.62 - i * 0.20)
            A.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
                A.NSMakeRect(rect.origin.x + 12, y, (rect.size.width - 24) * wfac * p, 5),
                2.5, 2.5).fill()

    @objc.python_method
    def _draw_tablet_content(self, inner, p_touch, alpha):
        """平板屏幕里的「界面内容」：点一下会回应，双指会把内容放大。"""
        card = A.NSInsetRect(inner, 12, 14)
        p_press = M.seg(p_touch, (0.10, M.BRAND_TAP_END))
        p_pinch = M.seg(p_touch, M.BRAND_PINCH)
        press = math.sin(math.pi * M.clamp01(p_press)) * 0.075
        zoom = M.lerp(1.0, 1.35, M.ease_in_out(p_pinch))
        scale = zoom * (1.0 - press)
        cx = card.origin.x + card.size.width / 2
        cy = card.origin.y + card.size.height / 2
        ctx = A.NSGraphicsContext.currentContext()
        ctx.saveGraphicsState()
        try:
            A.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(inner, 8, 8).addClip()
            tf = A.NSAffineTransform.transform()
            tf.translateXBy_yBy_(cx, cy)
            tf.scaleXBy_yBy_(scale, scale)
            tf.translateXBy_yBy_(-cx, -cy)
            tf.concat()
            _round(card, 8, fill=_dim(0.10 * alpha), stroke=_dim(0.18 * alpha), width=1.0)
            if 0 < p_press < 1:
                # 点下去那一下: 卡面被"按"出一点品牌色，界面确实对触控有反应
                brand(0.16 * math.sin(math.pi * p_press) * alpha).setFill()
                A.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
                    A.NSMakeRect(card.origin.x, card.origin.y,
                                 card.size.width, card.size.height), 8, 8).fill()
            bar = _dim(0.34 * alpha)
            bar.setFill()
            top = A.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
                A.NSMakeRect(card.origin.x + 10, card.origin.y + card.size.height - 22,
                             card.size.width * 0.44, 6), 3, 3)
            top.fill()
            if 0 < p_press < 1:
                brand(0.85 * math.sin(math.pi * p_press) * alpha).setFill()
                top.fill()
            for i in range(3):
                A.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
                    A.NSMakeRect(card.origin.x + 10,
                                 card.origin.y + card.size.height - 42 - i * 15,
                                 card.size.width * (0.72 - i * 0.12), 5), 2.5, 2.5).fill()
        finally:
            ctx.restoreGraphicsState()

    @objc.python_method
    def _draw_cable(self, p_dev, p_touch, alpha):
        mx, my, mw, mh = self.MAC
        tx, ty, tw, th = self.TAB
        draw = M.ease_out_cubic(M.clamp01((p_dev - 0.30) / 0.70))
        if draw <= 0.01:
            return
        p0 = (mx + mw - 4, my + mh * 0.18)
        p1 = (mx + mw + 26, my - 6)
        p2 = (tx - 30, ty - 10)
        p3 = (tx + 4, ty + th * 0.22)
        n = max(2, int(28 * draw))
        path = A.NSBezierPath.bezierPath()
        for i in range(n + 1):
            s = i / float(n) * draw
            x, y = _cubic(p0, p1, p2, p3, s)
            if i == 0:
                path.moveToPoint_((x, y))
            else:
                path.lineToPoint_((x, y))
        _line(alpha).colorWithAlphaComponent_(0.75 * alpha).setStroke()
        path.setLineWidth_(2.0)
        path.setLineCapStyle_(1)
        path.stroke()
        # 能量脉冲: 连接完成时跑一趟
        pulse = M.seg(p_dev, (0.55, 1.0))
        if 0.0 < pulse < 1.0:
            s = M.ease_in_out(pulse)
            x, y = _cubic(p0, p1, p2, p3, s)
            cyan(0.85 * alpha).setFill()
            A.NSBezierPath.bezierPathWithOvalInRect_(
                A.NSMakeRect(x - 3.2, y - 3.2, 6.4, 6.4)).fill()
            cyan(0.18 * alpha).setFill()
            A.NSBezierPath.bezierPathWithOvalInRect_(
                A.NSMakeRect(x - 7, y - 7, 14, 14)).fill()

    @objc.python_method
    def _draw_touch(self, p_touch, alpha):
        tx, ty, tw, th = self.TAB
        tap = (tx + tw * 0.62, ty + th * 0.46)
        # 触点出现 (指尖)
        p_finger = M.seg(p_touch, (0.0, M.BRAND_TAP_END))
        if 0 < p_finger < 1.0:
            self._draw_finger(tap, p_finger, alpha)
        # 点按波纹在双指放大前结束。
        for start, z, weight in ((0.14, 0.62, 1.0), (0.22, 0.72, 0.6)):
            p = M.seg(p_touch, (start, M.BRAND_TAP_END))
            if 0.0 < p < 1.0:
                r = M.lerp(6.0, 34.0, M.ease_out_cubic(p)) * z
                alpha_r = (1.0 - p) * 0.85 * weight * alpha
                ring = A.NSBezierPath.bezierPathWithOvalInRect_(
                    A.NSMakeRect(tap[0] - r, tap[1] - r * 0.72, r * 2, r * 1.44))
                cyan(alpha_r).setStroke()
                ring.setLineWidth_(2.0)
                ring.stroke()
        # 双指: 两个触点分离，内容同步放大
        p_pinch = M.seg(p_touch, M.BRAND_PINCH)
        if 0 < p_pinch < 1.0:
            spread = M.ease_in_out(p_pinch)
            opacity = min(p_pinch / 0.15, (1.0 - p_pinch) / 0.20, 1.0) * alpha
            for sgn in (-1, 1):
                cx = tap[0] + sgn * M.lerp(8.0, 26.0, spread)
                cy = tap[1]
                cyan(0.9 * opacity).setFill()
                A.NSBezierPath.bezierPathWithOvalInRect_(
                    A.NSMakeRect(cx - 4.5, cy - 4.5, 9, 9)).fill()
                cyan(0.22 * opacity).setFill()
                A.NSBezierPath.bezierPathWithOvalInRect_(
                    A.NSMakeRect(cx - 9, cy - 9, 18, 18)).fill()

    @objc.python_method
    def _draw_finger(self, tap, p, alpha):
        """指尖从右下靠近、点一下再离开。用圆头细线画，别用多边形拼（会糊成一团）。"""
        fade = min(1.0, p / 0.12) * min(1.0, (1.0 - p) / 0.16)
        alpha = alpha * M.clamp01(fade)
        ease = M.ease_out_cubic(min(1.0, p * 1.6))
        leave = M.clamp01((p - 0.70) / 0.30)
        dy = M.lerp(-24.0, 0.0, ease) + leave * 22.0
        tip = (tap[0], tap[1] + dy + 3.0)
        base = (tap[0] + 26.0, tip[1] - 44.0)
        skin = A.NSColor.colorWithCalibratedRed_green_blue_alpha_(0.95, 0.79, 0.69, 0.96 * alpha)
        edge = A.NSColor.colorWithCalibratedRed_green_blue_alpha_(0.72, 0.52, 0.44, 0.55 * alpha)
        # 接触阴影: 只有真的贴近屏幕才出现
        near = M.clamp01(1.0 - abs(dy) / 14.0) * (1.0 - leave)
        if near > 0.02:
            A.NSColor.colorWithCalibratedWhite_alpha_(0.0, 0.16 * near * alpha).setFill()
            A.NSBezierPath.bezierPathWithOvalInRect_(
                A.NSMakeRect(tip[0] - 9, tip[1] - 4.5, 18, 8)).fill()
        finger = A.NSBezierPath.bezierPath()
        finger.moveToPoint_(base)
        finger.curveToPoint_controlPoint1_controlPoint2_(
            tip, (base[0] - 4, tip[1] - 20), (tip[0] + 6, tip[1] - 14))
        finger.setLineWidth_(13.0)
        finger.setLineCapStyle_(1)          # 圆头
        edge.setStroke()
        finger.setLineWidth_(15.0)
        finger.stroke()
        skin.setStroke()
        finger.setLineWidth_(12.0)
        finger.stroke()
        # 指尖: 稍微加宽一点，像指腹而不是针尖
        skin.setFill()
        A.NSBezierPath.bezierPathWithOvalInRect_(
            A.NSMakeRect(tip[0] - 6.2, tip[1] - 6.0, 12.4, 12.0)).fill()
        edge.setStroke()
        ring = A.NSBezierPath.bezierPathWithOvalInRect_(
            A.NSMakeRect(tip[0] - 6.2, tip[1] - 6.0, 12.4, 12.0))
        ring.setLineWidth_(0.8)
        ring.stroke()

    # ---------------- 笔与笔迹 ----------------

    INK = ((316.0, 150.0), (326.0, 198.0), (344.0, 146.0), (358.0, 178.0))

    @objc.python_method
    def _draw_pen(self, ms, alpha):
        start, end = M.BRAND_TL["pen"]
        write, lift = start + 150, end - 110
        p_in = M.seg(ms, (start, write))
        p_write = M.seg(ms, (write, lift))
        p_out = M.seg(ms, (lift, end))
        p0, p1, p2, p3 = self.INK
        # 笔迹
        if p_write > 0:
            self._draw_ink(p0, p1, p2, p3, M.ease_in_out(p_write), alpha * (1.0 - p_out * 0.6))
        if p_out >= 1.0:
            return
        # 笔身位置 = 笔尖沿路径 + 起始从右上角飞入
        s = M.ease_in_out(p_write) if p_write > 0 else 0.0
        tip = _cubic(p0, p1, p2, p3, s)
        enter = M.ease_out_cubic(min(1.0, p_in * 1.4))
        start_tip = (tip[0] + 120, tip[1] + 96)
        cur = (M.lerp(start_tip[0], tip[0], enter), M.lerp(start_tip[1], tip[1], enter))
        rise = M.ease_in_out(p_out)
        cur = (cur[0] + rise * 46, cur[1] + rise * 40)
        ang = math.atan2(_cubic_tangent(p0, p1, p2, p3, max(0.02, s))[1],
                         _cubic_tangent(p0, p1, p2, p3, max(0.02, s))[0])
        self._draw_pen_body(cur, ang + rise * 0.5,
                            alpha * (1.0 - rise) * M.ease_out_cubic(M.clamp01(p_in * 2.2)))

    @objc.python_method
    def _draw_ink(self, p0, p1, p2, p3, s_end, alpha):
        n = max(3, int(46 * s_end))
        pts = [_cubic(p0, p1, p2, p3, i / n * s_end) for i in range(n + 1)]
        ink = UI._color("labelColor").colorWithAlphaComponent_(0.88 * alpha)
        for i in range(len(pts) - 1):
            frac = i / float(max(1, len(pts) - 1))
            w = 1.4 + 5.2 * math.sin(math.pi * min(1.0, 0.15 + frac * 0.9))
            path = A.NSBezierPath.bezierPath()
            path.moveToPoint_(pts[i])
            path.lineToPoint_(pts[i + 1])
            ink.setStroke()
            path.setLineWidth_(w)
            path.setLineCapStyle_(1)
            path.stroke()

    @objc.python_method
    def _draw_pen_body(self, tip, ang, alpha):
        dx, dy = math.cos(ang), math.sin(ang)
        nx, ny = -dy, dx
        blen, bw = 74.0, 9.0
        nlen = 13.0
        p0 = (tip[0] + dx * nlen, tip[1] + dy * nlen)
        p1 = (p0[0] + dx * blen, p0[1] + dy * blen)
        body = A.NSBezierPath.bezierPath()
        body.moveToPoint_((p0[0] + nx * bw / 2, p0[1] + ny * bw / 2))
        body.lineToPoint_((p1[0] + nx * bw / 2, p1[1] + ny * bw / 2))
        body.lineToPoint_((p1[0] - nx * bw / 2, p1[1] - ny * bw / 2))
        body.lineToPoint_((p0[0] - nx * bw / 2, p0[1] - ny * bw / 2))
        body.closePath()
        brand(0.95 * alpha).setFill()
        body.fill()
        nib = A.NSBezierPath.bezierPath()
        nib.moveToPoint_((p0[0] + nx * bw * 0.34, p0[1] + ny * bw * 0.34))
        nib.lineToPoint_(tip)
        nib.lineToPoint_((p0[0] - nx * bw * 0.34, p0[1] - ny * bw * 0.34))
        nib.closePath()
        A.NSColor.colorWithCalibratedWhite_alpha_(0.22, alpha).setFill()
        nib.fill()
        # 笔夹
        clip = A.NSBezierPath.bezierPath()
        cx0 = (p1[0] - dx * 16, p1[1] - dy * 16)
        cx1 = (p1[0] - dx * 3, p1[1] - dy * 3)
        clip.moveToPoint_((cx0[0] + nx * 3, cx0[1] + ny * 3))
        clip.lineToPoint_((cx1[0] + nx * 3, cx1[1] + ny * 3))
        A.NSColor.whiteColor().colorWithAlphaComponent_(0.45 * alpha).setStroke()
        clip.setLineWidth_(2.0)
        clip.stroke()

    # ---------------- logo ----------------

    @objc.python_method
    def _draw_logo(self, p):
        if p <= 0:
            return
        if self._logo is None:
            try:
                path = UI.logo_path()
                self._logo = A.NSImage.alloc().initWithContentsOfFile_(path) if path else None
            except Exception:
                self._logo = None
        e = M.ease_out_back(p, 1.25)
        size = 118.0 * M.lerp(0.86, 1.0, M.clamp01(e))
        alpha = M.clamp01(p * 1.6)
        rect = A.NSMakeRect(210 - size / 2, 128 - size / 2, size, size)
        if self._logo is not None:
            self._logo.drawInRect_fromRect_operation_fraction_(
                rect, A.NSZeroRect, A.NSCompositingOperationSourceOver, alpha)
        else:
            brand(alpha).setFill()
            A.NSBezierPath.bezierPathWithOvalInRect_(rect).fill()


# ---------------------------------------------------------------- 连接页插画

class LinkStage(A.NSView):
    """连接页的设备插画：由真实状态驱动，不重复播欢迎页的演示。"""

    W, H = 300.0, 104.0

    def initWithFrame_(self, rect):
        self = objc.super(LinkStage, self).initWithFrame_(rect)
        if self is None:
            return None
        self.display = False
        self.pen = False
        self.touch = False
        self.fx = None            # (kind, t0)
        self._ticker = None
        return self

    def setState_pen_touch_(self, display, pen, touch):
        self.set_state(display, pen, touch)

    @objc.python_method
    def set_state(self, display, pen, touch, *, animate=True):
        previous = self.display, self.pen, self.touch
        current = bool(display), bool(pen), bool(touch)
        self.display, self.pen, self.touch = current
        if not animate or M.reduce_motion():
            self.stop()
            return
        if current == previous:
            return
        for kind, was, on in zip(("connect", "pen", "touch"), previous, current):
            if on and not was:
                self.fx = (kind, time.monotonic())
                self._start_fx()
                break
        else:
            self.stop()  # 断开只恢复静态状态，不播接入动效
        self.setNeedsDisplay_(True)

    @objc.python_method
    def stop(self):
        if self._ticker is not None:
            self._ticker.stop()
            self._ticker = None
        self.fx = None
        self.setNeedsDisplay_(True)

    @objc.python_method
    def _start_fx(self):
        if self._ticker is None:
            self._ticker = M.Ticker.alloc().initWithView_duration_(self, 0.7)
        self._ticker.stop()
        self._ticker.start()

    def animation_finished(self):
        self.fx = None
        self.setNeedsDisplay_(True)

    def content_box(self):
        return (0.0, 0.0, self.W, self.H)

    def drawRect_(self, dirty):
        ctx = A.NSGraphicsContext.currentContext()
        ctx.saveGraphicsState()
        try:
            self._draw(self.bounds().size.width / self.W, self.bounds().size.height / self.H)
        finally:
            ctx.restoreGraphicsState()

    @objc.python_method
    def _draw(self, sx, sy):
        ctx = A.NSGraphicsContext.currentContext()
        ctx.saveGraphicsState()
        try:
            tf = A.NSAffineTransform.transform()
            tf.scaleXBy_yBy_(sx, sy)
            tf.concat()
            fx_p = 1.0
            if self.fx is not None:
                fx_p = M.clamp01((time.monotonic() - self.fx[1]) / 0.7)
            mac = A.NSMakeRect(14, 26, 108, 62)
            tab = A.NSMakeRect(180, 16, 84, 78)
            # Mac: 屏 + 支架 + 底座
            _round(mac, 7, fill=_well(1.0), stroke=_line(1.0), width=1.3)
            _round(A.NSMakeRect(mac.origin.x + 46, 18, 16, 8), 2, fill=_line(1.0))
            _round(A.NSMakeRect(mac.origin.x + 34, 12, 40, 6), 3, fill=_line(1.0))
            # 平板: 屏 + 内屏 + 摄像头
            _round(tab, 11, fill=_well(1.0), stroke=_line(1.0), width=1.5)
            inner_tab = A.NSInsetRect(tab, 6, 7)
            _round(inner_tab, 7, fill=_screen_bg(1.0))
            A.NSColor.colorWithCalibratedWhite_alpha_(1.0 if _dark() else 0.0, 0.16).setFill()
            A.NSBezierPath.bezierPathWithOvalInRect_(
                A.NSMakeRect(tab.origin.x + tab.size.width / 2 - 1.6,
                             tab.origin.y + tab.size.height - 4.6, 3.2, 3.2)).fill()
            # 屏幕
            lit = self.display
            if lit:
                glow = brand(0.18)
                glow.setFill()
                A.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
                    A.NSInsetRect(mac, 5, 5), 4, 4).fill()
                cyan(0.14).setFill()
                A.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(inner_tab, 7, 7).fill()
            # 内容条: 亮屏时才有（未连接 = 黑屏，别假装有内容）
            if lit:
                bar = _dim(0.28)
                bar.setFill()
                for i in range(3):
                    A.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
                        A.NSMakeRect(mac.origin.x + 10,
                                     mac.origin.y + mac.size.height - 18 - i * 12,
                                     (mac.size.width - 20) * (0.62 - i * 0.12), 4), 2, 2).fill()
                for i in range(3):
                    A.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
                        A.NSMakeRect(inner_tab.origin.x + 8,
                                     inner_tab.origin.y + inner_tab.size.height - 18 - i * 13,
                                     (inner_tab.size.width - 16) * (0.66 - i * 0.14), 4), 2, 2).fill()
            # 连接线: 未连接虚线, 连接后实线 + 一次性脉冲
            p0 = (122, 52)
            p1 = (148, 36)
            p2 = (162, 62)
            p3 = (180, 56)
            path = A.NSBezierPath.bezierPath()
            for i in range(25):
                s = i / 24.0
                x, y = _cubic(p0, p1, p2, p3, s)
                path.moveToPoint_((x, y)) if i == 0 else path.lineToPoint_((x, y))
            if lit:
                _line(1.0).colorWithAlphaComponent_(0.85).setStroke()
                path.setLineWidth_(1.8)
            else:
                _dim(0.55).setStroke()
                path.setLineWidth_(1.4)
                path.setLineDash_count_phase_([3.0, 3.0], 2, 0.0)
            path.stroke()
            if self.fx and self.fx[0] == "connect" and lit:
                s = M.ease_in_out(fx_p)
                x, y = _cubic(p0, p1, p2, p3, s)
                cyan(0.9 * (1 - fx_p * 0.5)).setFill()
                A.NSBezierPath.bezierPathWithOvalInRect_(
                    A.NSMakeRect(x - 3, y - 3, 6, 6)).fill()
            # 触控波纹 (一次性)
            if self.fx and self.fx[0] == "touch" and self.touch:
                r = M.lerp(5, 26, M.ease_out_cubic(fx_p))
                ring = A.NSBezierPath.bezierPathWithOvalInRect_(
                    A.NSMakeRect(tab.origin.x + 46 - r, tab.origin.y + 40 - r * 0.7, r * 2, r * 1.4))
                cyan(0.5 * (1 - fx_p)).setStroke()
                ring.setLineWidth_(2.0)
                ring.stroke()
            # 笔: 检测到接口时给一个轻量图标（不代表用户有笔 / 不代表已验证）
            if self.pen:
                px, py = tab.origin.x + 62, tab.origin.y + 62
                dx, dy = 0.62, 0.78
                nx, ny = -dy, dx
                body = A.NSBezierPath.bezierPath()
                body.moveToPoint_((px + nx * 2.6, py + ny * 2.6))
                body.lineToPoint_((px + dx * 34 + nx * 2.6, py + dy * 34 + ny * 2.6))
                body.lineToPoint_((px + dx * 34 - nx * 2.6, py + dy * 34 - ny * 2.6))
                body.lineToPoint_((px - nx * 2.6, py - ny * 2.6))
                body.closePath()
                glow = 0.32 * (1.0 - fx_p) if self.fx and self.fx[0] == "pen" else 0.0
                if glow:
                    brand(glow).setFill()
                    A.NSBezierPath.bezierPathWithOvalInRect_(
                        A.NSMakeRect(px - 9, py - 9, 18, 18)).fill()
                brand(0.9).setFill()
                body.fill()
        finally:
            ctx.restoreGraphicsState()


# ---------------------------------------------------------------- 勾选

class CheckMark(A.NSView):
    """路径绘制的勾选：只在「没授权 → 已授权」那一次播放。"""

    def initWithFrame_(self, rect):
        self = objc.super(CheckMark, self).initWithFrame_(rect)
        if self is None:
            return None
        self.progress = 0.0
        self.on = False
        self._ticker = None
        return self

    def setOn_animate_(self, on, animate):
        was = self.on
        self.on = bool(on)
        if not on:
            self.progress = 0.0
            self.setNeedsDisplay_(True)
            return
        if not animate or M.reduce_motion() or was:
            self.progress = 1.0
            self.setNeedsDisplay_(True)
            return
        if self._ticker is None:
            self._ticker = M.Ticker.alloc().initWithView_duration_(self, M.DUR["check"])
        self._ticker.stop()
        self.progress = 0.0
        self._ticker.start()

    def animation_finished(self):
        self.progress = 1.0
        self.setNeedsDisplay_(True)

    def content_box(self):
        b = self.bounds()
        return (0.0, 0.0, b.size.width, b.size.height)

    def drawRect_(self, dirty):
        b = self.bounds()
        w, h = b.size.width, b.size.height
        if not self.on:
            return
        p = M.clamp01(self.progress)
        if p <= 0:
            return
        e = M.ease_out_back(p, 1.6)
        r = (w - 2.0) / 2.0
        cx, cy = w / 2.0, h / 2.0
        ring = A.NSBezierPath.bezierPathWithOvalInRect_(A.NSMakeRect(1, 1, w - 2, h - 2))
        UI._color("systemGreenColor").setStroke()
        ring.setLineWidth_(1.4)
        ring.setLineDash_count_phase_([2.0, 1.8], 2, 0.0)
        if p < 0.35:
            ring.stroke()
            return
        fill = A.NSBezierPath.bezierPathWithOvalInRect_(
            A.NSMakeRect(cx - r * M.clamp01(e), cy - r * M.clamp01(e),
                         r * 2 * M.clamp01(e), r * 2 * M.clamp01(e)))
        UI._color("systemGreenColor").setFill()
        fill.fill()
        # 勾: 按进度画（路径长度截断）
        tp = M.clamp01((p - 0.35) / 0.65)
        pts = [(cx - w * 0.22, cy + h * 0.02),
               (cx - w * 0.05, cy - h * 0.16),
               (cx + w * 0.24, cy + h * 0.18)]
        seg1 = math.dist(pts[0], pts[1])
        seg2 = math.dist(pts[1], pts[2])
        total = seg1 + seg2
        want = total * tp
        tick = A.NSBezierPath.bezierPath()
        tick.moveToPoint_(pts[0])
        if want <= seg1:
            f = want / seg1 if seg1 else 0
            tick.lineToPoint_((M.lerp(pts[0][0], pts[1][0], f), M.lerp(pts[0][1], pts[1][1], f)))
        else:
            tick.lineToPoint_(pts[1])
            f = (want - seg1) / seg2 if seg2 else 0
            tick.lineToPoint_((M.lerp(pts[1][0], pts[2][0], f), M.lerp(pts[1][1], pts[2][1], f)))
        A.NSColor.whiteColor().setStroke()
        tick.setLineWidth_(max(1.6, w * 0.12))
        tick.setLineCapStyle_(1)
        tick.setLineJoinStyle_(1)
        tick.stroke()


# ---------------------------------------------------------------- 行图标

class Glyph(A.NSView):
    """行图标（显示器 / 笔 / 触控 / 对勾 / 等待）。"""

    def initWithName_color_(self, name, color):
        self = objc.super(Glyph, self).initWithFrame_(A.NSMakeRect(0, 0, 12, 12))
        if self is None:
            return None
        self.name = str(name)
        self.color = color
        return self

    def content_box(self):
        b = self.bounds()
        return (0.0, 0.0, b.size.width, b.size.height)

    def drawRect_(self, dirty):
        b = self.bounds()
        w, h = b.size.width, b.size.height
        c = self.color or UI._color("secondaryLabelColor")
        if self.name == "check":
            c.setFill()
            A.NSBezierPath.bezierPathWithOvalInRect_(A.NSMakeRect(0.6, 0.6, w - 1.2, h - 1.2)).fill()
            A.NSColor.whiteColor().setStroke()
            tick = A.NSBezierPath.bezierPath()
            tick.moveToPoint_((w * 0.27, h * 0.52))
            tick.lineToPoint_((w * 0.45, h * 0.33))
            tick.lineToPoint_((w * 0.75, h * 0.68))
            tick.setLineWidth_(max(1.4, w * 0.13))
            tick.setLineCapStyle_(1)
            tick.setLineJoinStyle_(1)
            tick.stroke()
            return
        if self.name == "wait":
            c.setStroke()
            ring = A.NSBezierPath.bezierPathWithOvalInRect_(A.NSMakeRect(1.0, 1.0, w - 2, h - 2))
            ring.setLineWidth_(1.5)
            ring.setLineDash_count_phase_([2.0, 1.8], 2, 0.0)
            ring.stroke()
            return
        c.setStroke()
        c.setFill()
        if self.name == "touch":
            A.NSBezierPath.bezierPathWithOvalInRect_(
                A.NSMakeRect(w * 0.40, h * 0.30, w * 0.20, h * 0.20)).fill()
            for r, a in ((0.30, 0.55), (0.44, 0.30)):
                arc = A.NSBezierPath.bezierPath()
                arc.appendBezierPathWithArcWithCenter_radius_startAngle_endAngle_(
                    (w * 0.50, h * 0.40), w * r, -20.0, 200.0)
                arc.setLineWidth_(max(1.1, w * 0.09))
                c.colorWithAlphaComponent_(a).setStroke()
                arc.stroke()
            return
        if self.name == "display":
            screen = A.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
                A.NSMakeRect(0.8, h * 0.30, w - 1.6, h * 0.54), 2.0, 2.0)
            screen.setLineWidth_(1.5)
            screen.stroke()
            A.NSBezierPath.bezierPathWithRect_(
                A.NSMakeRect(w * 0.42, h * 0.20, w * 0.16, h * 0.10)).fill()
            A.NSBezierPath.bezierPathWithRect_(
                A.NSMakeRect(w * 0.24, h * 0.10, w * 0.52, h * 0.08)).fill()
            return
        ang = math.radians(64.0)
        dx, dy = math.cos(ang), math.sin(ang)
        nx, ny = -dy, dx
        m = min(w, h)
        tip = (w * 0.20, h * 0.16)
        nlen, blen = m * 0.20, m * 0.66
        bw, nw = m * 0.20, m * 0.11
        p0 = (tip[0] + dx * nlen, tip[1] + dy * nlen)
        p1 = (p0[0] + dx * blen, p0[1] + dy * blen)
        body = A.NSBezierPath.bezierPath()
        body.moveToPoint_((p0[0] + nx * bw / 2, p0[1] + ny * bw / 2))
        body.lineToPoint_((p1[0] + nx * bw / 2, p1[1] + ny * bw / 2))
        body.lineToPoint_((p1[0] - nx * bw / 2, p1[1] - ny * bw / 2))
        body.lineToPoint_((p0[0] - nx * bw / 2, p0[1] - ny * bw / 2))
        body.closePath()
        body.fill()
        nib = A.NSBezierPath.bezierPath()
        nib.moveToPoint_((p0[0] + nx * nw / 2, p0[1] + ny * nw / 2))
        nib.lineToPoint_(tip)
        nib.lineToPoint_((p0[0] - nx * nw / 2, p0[1] - ny * nw / 2))
        nib.closePath()
        nib.fill()


# ---------------------------------------------------------------- 颜色

def _line(alpha=1.0):
    return A.NSColor.colorWithCalibratedWhite_alpha_(1.0 if _dark() else 0.0,
                                                     0.22 * alpha)


def _well(alpha=1.0):
    return UI._card_bg().colorWithAlphaComponent_(alpha) if hasattr(UI._card_bg(), "colorWithAlphaComponent_") else UI._card_bg()


def _screen_bg(alpha=1.0):
    if _dark():
        return A.NSColor.colorWithCalibratedWhite_alpha_(1.0, 0.05 * alpha)
    return A.NSColor.colorWithCalibratedWhite_alpha_(0.0, 0.035 * alpha)
