"""Mac 端轻量平滑滚动引擎。

平板的 HID 鼠标滚轮是量化的整数步进，直接交给系统就会一顿一顿。这里在
Mac 端拦下 wheel 事件再做像素级插值：

- 只接管平板发出的非连续事件，其他鼠标和连续触控板事件原样放行
- 每个滚轮步注入速度，按阻尼滑行，120Hz 发像素级 scroll 事件
- 自己发的事件带 kCGEventSourceUserData 标记，tap 里放行，避免被自己吞掉
"""

import math
import threading

try:
    import Quartz as Q
except Exception:  # pragma: no cover - pyobjc 由 App 打包
    Q = None

MAGIC = 0x4D495041
PX_PER_NOTCH = 60.0
FRICTION = 0.85
HZ = 120.0
MAX_VEL = 6000.0


class ScrollSmoother:
    def __init__(self, log, accept_event, px=PX_PER_NOTCH, friction=FRICTION, hz=HZ):
        self._log = log
        self._accept_event = accept_event
        self.px = float(px)
        self.friction = float(friction)
        self.hz = float(hz)
        self._thread = None
        self._loop = None
        self._tap = None
        self._running = False
        self._vel_v = 0.0
        self._vel_h = 0.0
        self._pos_v = 0.0
        self._pos_h = 0.0
        self._sent_v = 0
        self._sent_h = 0

    # ---------------- 生命周期 ----------------
    def start(self):
        if Q is None:
            self._log("平滑滚动: 缺少 Quartz，跳过")
            return
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._run, name="dptouch-scroll", daemon=True)
        self._thread.start()

    def stop(self):
        self._running = False
        loop = self._loop
        if loop is not None:
            try:
                Q.CFRunLoopStop(loop)
            except Exception:
                pass
        tap = self._tap
        if tap is not None:
            try:
                Q.CGEventTapEnable(tap, False)
            except Exception:
                pass
        self._log("平滑滚动: 已停止")

    # ---------------- run loop ----------------
    def _run(self):
        try:
            mask = Q.CGEventMaskBit(Q.kCGEventScrollWheel)
            tap = Q.CGEventTapCreate(
                Q.kCGSessionEventTap,
                Q.kCGHeadInsertEventTap,
                Q.kCGEventTapOptionDefault,
                mask,
                self._on_event,
                None,
            )
        except Exception as e:
            self._log("平滑滚动: 创建失败 %r" % (e,))
            self._running = False
            return
        if not tap:
            self._log("平滑滚动: 需要“辅助功能”权限，未启动")
            self._running = False
            return
        self._tap = tap
        loop = Q.CFRunLoopGetCurrent()
        self._loop = loop
        src = Q.CFMachPortCreateRunLoopSource(None, tap, 0)
        Q.CFRunLoopAddSource(loop, src, Q.kCFRunLoopCommonModes)
        timer = Q.CFRunLoopTimerCreate(
            None, Q.CFAbsoluteTimeGetCurrent(), 1.0 / self.hz, 0, 0, self._on_tick, None
        )
        Q.CFRunLoopAddTimer(loop, timer, Q.kCFRunLoopCommonModes)
        Q.CGEventTapEnable(tap, True)
        self._log("平滑滚动: 已启动（%.0fpx/步, %.2f 阻尼, %.0fHz）"
                  % (self.px, self.friction, self.hz))
        Q.CFRunLoopRun()
        self._tap = None
        self._loop = None
        self._running = False

    # ---------------- 事件 ----------------
    def _on_event(self, proxy, type_, event, refcon):
        if type_ in (Q.kCGEventTapDisabledByTimeout, Q.kCGEventTapDisabledByUserInput):
            if self._tap:
                Q.CGEventTapEnable(self._tap, True)
            return event
        if type_ != Q.kCGEventScrollWheel:
            return event
        try:
            if Q.CGEventGetIntegerValueField(event, Q.kCGEventSourceUserData) == MAGIC:
                return event
            if Q.CGEventGetIntegerValueField(event, Q.kCGScrollWheelEventIsContinuous):
                return event
            if not self._accept_event(event):
                return event
            d1 = float(Q.CGEventGetIntegerValueField(event, Q.kCGScrollWheelEventDeltaAxis1))
            d2 = float(Q.CGEventGetIntegerValueField(event, Q.kCGScrollWheelEventDeltaAxis2))
        except Exception:
            return event
        dt = 1.0 / self.hz
        kick = self.px * (1.0 - self.friction) / dt
        self._vel_v = max(-MAX_VEL, min(MAX_VEL, self._vel_v + d1 * kick))
        self._vel_h = max(-MAX_VEL, min(MAX_VEL, self._vel_h + d2 * kick))
        return None       # 吞掉量化滚轮

    def _on_tick(self, timer, info):
        dt = 1.0 / self.hz
        if abs(self._vel_v) < 1.0 and abs(self._vel_h) < 1.0:
            self._vel_v = self._vel_h = 0.0
            self._pos_v = self._pos_h = 0.0
            self._sent_v = self._sent_h = 0
            return
        self._pos_v += self._vel_v * dt
        self._pos_h += self._vel_h * dt
        self._vel_v *= self.friction
        self._vel_h *= self.friction

        iv = int(math.floor(self._pos_v)) - self._sent_v
        ih = int(math.floor(self._pos_h)) - self._sent_h
        if not iv and not ih:
            return
        try:
            ev = Q.CGEventCreateScrollWheelEvent(
                None, Q.kCGScrollEventUnitPixel, 2, iv, ih
            )
            if ev is not None:
                Q.CGEventSetIntegerValueField(ev, Q.kCGEventSourceUserData, MAGIC)
                Q.CGEventPost(Q.kCGHIDEventTap, ev)
        except Exception:
            pass
        self._sent_v += iv
        self._sent_h += ih
