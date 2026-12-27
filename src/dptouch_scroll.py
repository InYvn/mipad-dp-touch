"""把悬浮键盘的离散滚轮步展开成短暂、可叠加的像素滚动。"""

from typing import NamedTuple
import math
import threading
import time

try:
    import Quartz as Q
except Exception:  # pragma: no cover - pyobjc 由 App 打包
    Q = None

MAGIC = 0x4D495041
PX_PER_NOTCH = 28.0
HZ = 120.0
MAX_VEL = 6000.0
TAIL_SPEED = 120.0  # 末段以每秒至少 120 像素收尾，不让单像素断断续续地跳
STALE = 0.120  # run loop 长时间卡顿后不要追发旧手势


class Profile(NamedTuple):
    title: str
    gain: float
    tau: float  # 两级低通的时间常数（秒）


PROFILES = {
    "precise": Profile("精准", 1.0, .018),
    "smooth": Profile("顺滑", 2.25, .036),
    "glide": Profile("惯性", 3.25, .055),
}
DEFAULT_PROFILE = "smooth"
SPEEDS = (.5, .75, 1., 1.25, 1.5, 1.75, 2.)


def settings(profile, speed):
    if not isinstance(profile, str) or profile not in PROFILES:
        profile = DEFAULT_PROFILE
    if type(speed) not in (int, float) or speed not in SPEEDS:
        speed = 1.
    return profile, float(speed)


class ScrollAxis:
    """整段滑动共用一条速度曲线。两级低通平滑步进，保留小数位移。"""

    def __init__(self):
        self.clear()

    def __bool__(self):
        return self._time is not None

    def clear(self):
        self._time = None
        self._input = self._output = self._pending = 0.

    def _integrate(self, now, tau):
        # 两个串联的一阶滤波器的解析解。输入和刷新都先积分到各自的时间，
        # 相邻两帧之间收到多步，或错过一帧，都不需要假定固定的帧间距。
        if self._time is not None:
            before = abs(self._input + self._output)
            dt = now - self._time
            t = dt / tau
            decay = math.exp(-t)
            self._output = (self._output + self._input * t) * decay
            self._input *= decay
            left = abs(self._input + self._output)
            if abs(self._output) > abs(self._input) and left > before - dt * TAIL_SPEED:
                scale = max(0., before - dt * TAIL_SPEED) / left
                self._input *= scale
                self._output *= scale
        self._time = now

    def push(self, now, pixels, tau):
        if not pixels:
            return
        if (self._input + self._output) * pixels < 0:
            self.clear()  # 换向只刹住这一轴
        self._integrate(now, tau)
        # 限制快速连滑时积压的距离。少量位移直接送入第二级，起步更快。
        room = max(0., 2 * tau * MAX_VEL - abs(self._input + self._output))
        step = math.copysign(min(abs(pixels), room), pixels)
        self._input += step * .88
        self._output += step * .12
        self._pending += step

    def advance(self, now, limit, tau):
        if not self:
            return 0
        self._integrate(now, tau)
        remaining = self._input + self._output
        if abs(remaining) < .5:
            delta = round(self._pending)
            self.clear()
        else:
            delta = round(self._pending - remaining)
            self._pending -= delta
        return max(-limit, min(limit, delta))


def _distance(event, line_field, point_field, px, profile):
    # 系统已把滚轮速度反映在 point delta 中。保留它的变化，慢滑时
    # 至少移动一个预设步长。缺少 point delta 的固件仍可用整数步。
    points = Q.CGEventGetIntegerValueField(event, point_field)
    if points:
        units = math.copysign(max(1., abs(points) / PX_PER_NOTCH), points)
    else:
        units = Q.CGEventGetIntegerValueField(event, line_field)
    return units * px * profile.gain


class ScrollSmoother:
    def __init__(self, log, accept_event, px=PX_PER_NOTCH, hz=HZ, *, connected=None,
                 profile=DEFAULT_PROFILE, speed=1.):
        self._log = log
        self._accept_event = accept_event
        self._connected = connected
        try:
            self.px = float(px)
        except (ValueError, TypeError, OverflowError):
            self.px = PX_PER_NOTCH
        if not math.isfinite(self.px) or self.px <= 0:
            self.px = PX_PER_NOTCH
        self.feel = settings(profile, speed)
        self._active_feel = self.feel
        self.hz = float(hz)
        self._limit = max(1, round(MAX_VEL / self.hz))
        self._thread = None
        self._loop = None
        self._tap = None
        self._timer = None
        self._running = False
        self._vertical = ScrollAxis()
        self._horizontal = ScrollAxis()
        self._last_tick = None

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
            Q.CFRunLoopStop(loop)
        if self._thread is not None and self._thread is not threading.current_thread():
            self._thread.join(timeout=0.25)
        self._log("平滑滚动: 已停止")

    def _run(self):
        tap = None
        try:
            tap = Q.CGEventTapCreate(
                Q.kCGSessionEventTap, Q.kCGHeadInsertEventTap, Q.kCGEventTapOptionDefault,
                Q.CGEventMaskBit(Q.kCGEventScrollWheel), self._on_event, None,
            )
            if not tap:
                self._log("平滑滚动: 需要“辅助功能”权限，未启动")
                return
            if not self._running or self._thread is not threading.current_thread():
                return
            self._tap = tap
            self._loop = Q.CFRunLoopGetCurrent()
            src = Q.CFMachPortCreateRunLoopSource(None, tap, 0)
            Q.CFRunLoopAddSource(self._loop, src, Q.kCFRunLoopCommonModes)
            Q.CGEventTapEnable(tap, True)
            key, speed = self.feel
            self._log("平滑滚动: 已启动（%s, %g×, %.0fHz）"
                      % (PROFILES[key].title, speed, self.hz))
            if self._running:
                Q.CFRunLoopRun()
        except Exception as exc:
            self._log("平滑滚动: 启动失败 %r" % (exc,))
        finally:
            if tap:
                Q.CFMachPortInvalidate(tap)
            if self._thread is threading.current_thread():
                self._cancel()
                self._tap = self._loop = None
                self._running = False

    def _cancel(self):
        self._vertical.clear()
        self._horizontal.clear()
        self._last_tick = None
        if self._timer is not None:
            Q.CFRunLoopTimerInvalidate(self._timer)
            self._timer = None

    def _begin(self, now):
        self._last_tick = now
        # 没有滚动时不唤醒线程。事件和定时器共用同一条 run loop。
        if self._loop is not None:
            dt = 1.0 / self.hz
            self._timer = Q.CFRunLoopTimerCreate(
                None, Q.CFAbsoluteTimeGetCurrent() + dt, dt, 0, 0, self._on_tick, None)
            Q.CFRunLoopAddTimer(self._loop, self._timer, Q.kCFRunLoopCommonModes)

    def _on_event(self, proxy, type_, event, refcon):
        if type_ in (Q.kCGEventTapDisabledByTimeout, Q.kCGEventTapDisabledByUserInput):
            self._cancel()
            if self._tap and self._running:
                Q.CGEventTapEnable(self._tap, True)
            return event
        if type_ != Q.kCGEventScrollWheel or (self._tap and not self._running):
            return event
        try:
            if Q.CGEventGetIntegerValueField(event, Q.kCGEventSourceUserData) == MAGIC:
                return event
            # 组合键滚动可能用于系统缩放或应用快捷操作，保留原事件和时序。
            modifiers = (Q.kCGEventFlagMaskShift | Q.kCGEventFlagMaskControl
                         | Q.kCGEventFlagMaskCommand | Q.kCGEventFlagMaskAlternate)
            if (Q.CGEventGetIntegerValueField(event, Q.kCGScrollWheelEventIsContinuous)
                    or Q.CGEventGetFlags(event) & modifiers or not self._accept_event(event)):
                self._cancel()
                return event
            # 设置线程只替换不可变元组，曲线与定时器仍由当前线程独占。
            feel = self.feel
            key, speed = feel
            profile = PROFILES[key]
            px = self.px * speed
            v = _distance(event, Q.kCGScrollWheelEventDeltaAxis1,
                          Q.kCGScrollWheelEventPointDeltaAxis1, px, profile)
            h = _distance(event, Q.kCGScrollWheelEventDeltaAxis2,
                          Q.kCGScrollWheelEventPointDeltaAxis2, px, profile)
            if not v and not h:
                return event
            now = time.monotonic()
            if self._last_tick is not None and (
                    now - self._last_tick > STALE or feel != self._active_feel):
                self._cancel()
            if self._last_tick is None:
                self._active_feel = feel
                self._begin(now)
            self._vertical.push(now, v, profile.tau)
            self._horizontal.push(now, h, profile.tau)
            return None
        except Exception:
            self._cancel()
            return event

    def _on_tick(self, timer, info):
        now = time.monotonic()
        if ((self._tap and not self._running) or self._last_tick is None or now - self._last_tick > STALE
                or self._active_feel != self.feel
                or (self._connected is not None and not self._connected())):
            self._cancel()
            return
        self._last_tick = now
        tau = PROFILES[self._active_feel[0]].tau
        iv = self._vertical.advance(now, self._limit, tau)
        ih = self._horizontal.advance(now, self._limit, tau)
        if not self._vertical and not self._horizontal:
            self._cancel()
        if not iv and not ih:
            return
        try:
            ev = Q.CGEventCreateScrollWheelEvent(None, Q.kCGScrollEventUnitPixel, 2, iv, ih)
            if ev is None:
                raise RuntimeError("无法创建像素事件")
            Q.CGEventSetIntegerValueField(ev, Q.kCGEventSourceUserData, MAGIC)
            Q.CGEventPost(Q.kCGHIDEventTap, ev)
        except Exception as exc:
            self._cancel()
            # 创建或发送失败就撤下事件拦截，后续滚轮走系统路径。
            self._log("平滑滚动: 像素事件发送失败，恢复系统滚动 %r" % (exc,))
            if self._tap:
                self.stop()
