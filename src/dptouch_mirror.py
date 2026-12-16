"""Temporary, user-initiated DP-in mirror, extend, placement or HiDPI preview.

The worker only owns an app-scoped preview. The host alone can save a
placement, after an explicit confirmation and a second readback. Closing
the worker without saving falls back to the last system configuration.
"""
from dataclasses import dataclass, replace
import math
import os
import socket
import struct
import subprocess
import sys
import time

import Quartz as Q

import dptouch_display as DP
import dptouch_arrangement as ARR
import dptouch_resolution as RES


PREVIEW_SECONDS = 15
START_LIMIT = 5
_REQUEST = struct.Struct('!IIB')
WORKER_ARG = '--dp-layout-preview'


@dataclass(frozen=True)
class Pair:
    # The non-tablet ID is the placement reference and the mirror source.
    primary: int
    tablet: int
    mirrored: bool
    tablet_primary: bool = False

    def opposite(self):
        return replace(self, mirrored=not self.mirrored)

    @property
    def name(self):
        return "镜像" if self.mirrored else "扩展"


def current(*, for_placement=False):
    """Read the whole online set, including a non-drawable hardware mirror.

    This path deliberately ignores the 'allow unverified displays' preference.
    A sleeping display, more than two online IDs, a missing primary or
    conflicting mirror metadata prevents a transaction.
    """
    try:
        err, ids, count = Q.CGGetOnlineDisplayList(32, None, None)
        if err or count != 2 or len(ids) != 2 or len(set(ids)) != 2:
            return None
        infos = []
        for did in map(int, ids):
            if not did or Q.CGDisplayIsAsleep(did):
                return None
            infos.append(dict(id=did, builtin=bool(Q.CGDisplayIsBuiltin(did)),
                              vendor=int(Q.CGDisplayVendorNumber(did)),
                              model=int(Q.CGDisplayModelNumber(did))))
        panel, _ = DP.pick_target(infos=infos)
        if not panel or DP.match_kind(panel) != "known":
            return None
        tablet = panel["id"]
        primary = next(d["id"] for d in infos if d["id"] != tablet)
        tablet_primary = bool(Q.CGDisplayIsMain(tablet))
        if (bool(Q.CGDisplayIsMain(primary))==tablet_primary
                or (tablet_primary and not for_placement)
                or not Q.CGDisplayIsActive(primary) or Q.CGDisplayMirrorsDisplay(primary)):
            return None
        mirrored = bool(Q.CGDisplayIsInMirrorSet(tablet))
        if ((mirrored and for_placement) or mirrored != bool(Q.CGDisplayIsInMirrorSet(primary))
                or int(Q.CGDisplayMirrorsDisplay(tablet)) != (primary if mirrored else 0)
                or (not mirrored and not Q.CGDisplayIsActive(tablet))):
            return None
        return Pair(primary, tablet, mirrored, tablet_primary)
    except Exception:
        return None


def placement():
    """Take a fresh, exact snapshot. Reject partial or fractional geometry."""
    pair = current(for_placement=True)
    if not pair or pair.mirrored:
        return None
    try:
        frames,angles = [],[]
        for did in (pair.primary,pair.tablet):
            r = Q.CGDisplayBounds(did)
            frame = (*r.origin,*r.size)
            angle = Q.CGDisplayRotation(did)
            if any(not math.isfinite(k) or int(k)!=k for k in (*frame,angle)):
                return None
            frames.append(tuple(map(int,frame)))
            angles.append(int(angle)%360)
        first,second = frames
        main = second if pair.tablet_primary else first
        if main[:2]!=(0,0) or current(for_placement=True)!=pair:
            return None
        relative = second[0]-first[0],second[1]-first[1]
        return ARR.Layout(pair.primary,pair.tablet,first[2:],second[2:],relative,tuple(angles),
                          pair.tablet_primary)
    except Exception:
        return None


def resolution(device=None,*,combined=False):
    pair = current(for_placement=combined)
    layout = placement() if combined else None
    if combined and layout is None:
        return None
    state = RES.snapshot(pair,Q,device,layout)
    return state if state and current(for_placement=combined)==pair else None


def _read(request):
    if isinstance(request,RES.Change):
        return resolution(combined=request.before.layout is not None)
    return placement() if isinstance(request,ARR.Change) else current()


def _baseline(request):
    return request.before if isinstance(request,(ARR.Change,RES.Change)) else request


def is_placement(request):
    return isinstance(request,ARR.Change) or (
        isinstance(request,RES.Change) and request.before.layout is not None)


def _configure(expected):
    """Worker entry. There is no scope flag in the socket protocol."""
    if not isinstance(expected,(Pair,ARR.Change,RES.Change)):
        return False
    return _transaction(expected,lambda: _read(expected)==_baseline(expected),Q.kCGConfigureForAppOnly)


def _save_placement(request,target):
    """Host only. Re-check both displays, main role, placement and exact modes."""
    if not is_placement(request) or not isinstance(target,RES.State) or not target.layout:
        return False
    if (target.layout if isinstance(request,ARR.Change) else target)!=request.opposite():
        return False
    return _transaction(request,lambda: resolution(combined=True)==target,Q.kCGConfigurePermanently)


def _transaction(expected,unchanged,option):
    if not unchanged():
        return False
    if isinstance(expected,RES.Change):
        mode = RES.resolve(expected)
        if mode is None or not unchanged():
            return False
    err, cfg = Q.CGBeginDisplayConfiguration(None)
    if err or cfg is None:
        return False
    try:
        error = 0
        if isinstance(expected,RES.Change):
            error = Q.CGConfigureDisplayWithDisplayMode(cfg,expected.before.tablet,mode,None)
        if is_placement(expected) and not error:
            target = expected.opposite()
            if isinstance(target,RES.State):
                target = target.layout
            if expected.switch_main:
                error = Q.CGConfigureDisplayOrigin(cfg,target.main_id,0,0)
            if not error:
                error = Q.CGConfigureDisplayOrigin(cfg,*target.secondary_origin)
        elif isinstance(expected,Pair):
            master = Q.kCGNullDirectDisplay if expected.mirrored else expected.primary
            error = Q.CGConfigureDisplayMirrorOfDisplay(cfg, expected.tablet, master)
        if error or not unchanged():
            return False
        transaction, cfg = cfg, None  # Complete consumes the handle, including on failure.
        return Q.CGCompleteDisplayConfiguration(transaction, option) == 0
    finally:
        if cfg is not None:
            Q.CGCancelDisplayConfiguration(cfg)


def _receive(channel,size):
    data = b''
    while len(data)<size:
        part = channel.recv(size-len(data))
        if not part:
            return None
        data += part
    return data


def _serve(channel):
    # Only a private inherited socket can request a preview. EOF cancels at
    # every stage, including parent crash. Never trust IDs sent by the parent.
    channel.settimeout(START_LIMIT)
    data = _receive(channel,_REQUEST.size)
    if data is None:
        return 1
    primary, tablet, op = _REQUEST.unpack(data)
    if primary == tablet == op == 0:
        channel.sendall(b'P')  # packaged worker probe, never inspect or change a display
        return 0
    if not primary or not tablet or primary == tablet:
        return 1
    if op in (0,1):
        start = Pair(primary, tablet, bool(op))
    elif op in (ARR.OPERATION,RES.OPERATION,RES.COMBINED):
        size = ARR.DETAILS.size if op==ARR.OPERATION else RES.DETAILS.size
        if op==RES.COMBINED:
            size += ARR.DETAILS.size
        details = _receive(channel,size)
        if details is None:
            return 1
        try:
            if op==ARR.OPERATION:
                start = ARR.Change.decode(primary,tablet,details)
            else:
                start = RES.Change.decode(primary,tablet,details,combined=op==RES.COMBINED)
        except ValueError:
            return 1
    else:
        return 1
    if not _configure(start):
        return 2
    channel.sendall(b'R')
    # The user's 15 seconds start after parent readback. Bound both waits
    # here too, even if the AppKit run loop is in a modal panel.
    if channel.recv(1) != b'V':
        return 0
    channel.settimeout(PREVIEW_SECONDS)
    try:
        if channel.recv(1) != b'K':
            return 0
    except TimeoutError:
        return 3
    desired = start.opposite()
    if _read(start) != desired:
        return 4
    channel.sendall(b'K')
    channel.settimeout(1.)
    while True:
        try:
            channel.recv(1)
            return 0  # explicit stop or EOF
        except TimeoutError:
            if _read(start) != desired:
                return 4


def worker(args):
    if len(args) != 1 or not args[0].isdigit():
        return 1
    try:
        fd = int(args[0])
        if fd < 3:
            return 1
        with socket.socket(fileno=fd) as channel:
            if channel.family != socket.AF_UNIX or channel.type != socket.SOCK_STREAM:
                return 1
            return _serve(channel)
    except Exception:
        return 1


def _pack(request):
    if isinstance(request,(ARR.Change,RES.Change)):
        d = request.before
        op = (ARR.OPERATION if isinstance(request,ARR.Change) else
              RES.COMBINED if d.layout else RES.OPERATION)
        return _REQUEST.pack(d.primary,d.tablet,op)+request.encode()
    return _REQUEST.pack(request.primary,request.tablet,int(request.mirrored))


def _launch(pair):
    message = _pack(pair)
    cmd = [sys.executable]
    if not getattr(sys, 'frozen', False):
        cmd.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'dptouch.py'))
    parent, child = socket.socketpair()
    try:
        fd = child.fileno()
        proc = subprocess.Popen([*cmd, WORKER_ARG, str(fd)], pass_fds=(fd,), close_fds=True,
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)
        parent.sendall(message)
        parent.setblocking(False)
        return proc, parent
    except Exception:
        parent.close()
        raise
    finally:
        child.close()


class Preview:
    """One trial at a time. Only save() can arm a permanent placement."""
    def __init__(self):
        self.phase = 'idle'
        self.proc = self.channel = self.before = None
        self.deadline = self.started = 0.
        self.message = ""
        self._ready = False
        self._target = None
        self._save_requested = self.committed = False

    @property
    def busy(self):
        return self.phase != 'idle'

    @property
    def seconds(self):
        return max(0, math.ceil(self.deadline - time.monotonic()))

    def start(self, expected):
        if self.busy:
            return
        self._target = None
        self._save_requested = self.committed = False
        if not isinstance(expected,(Pair,ARR.Change,RES.Change)) or _read(expected) != _baseline(expected):
            self.message = "屏幕已变化，请重新检查"
            return
        if isinstance(expected,ARR.Change):
            # Position-only trials also need to bind a subsequent save to
            # both hardware identities and the original resolution/refresh.
            state = resolution(combined=True)
            if not state or state.layout!=expected.before:
                self.message = "无法核对双屏和当前档位，请重新扫描。"
                return
            self._target = replace(state,layout=expected.opposite())
        elif is_placement(expected):
            self._target = expected.opposite()
        try:
            self.proc, self.channel = _launch(expected)
        except Exception:
            self.message = "无法启动临时显示模式"
            return
        self.before, self._ready = expected, False
        self.started = time.monotonic()
        self.deadline = self.started + PREVIEW_SECONDS
        self.phase, self.message = 'starting', ""

    def keep(self):
        if not is_placement(self.before):
            self._confirm(False)

    def save(self):
        if is_placement(self.before) and self._target is not None:
            self._confirm(True)

    def _confirm(self,save):
        if self.phase != 'preview':
            return
        if (not self.seconds or _read(self.before) != self.before.opposite() or
                (save and resolution(combined=True)!=self._target)):
            self.stop()
            return
        try:
            self.channel.sendall(b'K')
            self._save_requested = save
            self.phase = 'confirming'
            self.deadline = time.monotonic() + START_LIMIT
        except OSError:
            self.stop()

    def stop(self, reason=""):
        if not self.busy or self.phase == 'stopping':
            return
        self.phase, self.message = 'stopping', reason
        self._save_requested = False
        self.started = time.monotonic()
        self.channel.close()
        self.channel = None

    def wait_for_exit(self):
        """Give the child time to release its app-only layout before shutdown.

        Normal AppKit actions always use the asynchronous tick instead.
        """
        if self.phase == 'stopping' and self.proc is not None:
            try:
                self.proc.wait(timeout=1.)
            except (OSError, subprocess.TimeoutExpired):
                pass  # The socket is closed, so the worker cannot keep a layout.

    def tick(self):
        if not self.busy:
            return
        now = time.monotonic()
        rc = self.proc.poll()
        if self.phase == 'stopping':
            # A modal OS operation may take a moment to unwind. Never submit
            # another transaction to repair it. Watch the OS readback instead.
            if rc is None:
                if now - self.started >= 4:
                    try:
                        self.proc.terminate()
                    except OSError:
                        pass
                    self.started = now
                return
            # Only call a save successful after the preview process exits.
            desired = self._target if self.committed else _baseline(self.before)
            actual = resolution(combined=True) if self.committed else _read(self.before)
            if actual != desired and now - self.started < 4:
                return
            if self.committed:
                self.committed = actual==desired
                self.message = ("已保存到系统，可继续调整。" if self.committed else
                                "未确认系统已保存，请在「显示器」中核对。")
            elif actual != desired:
                self.message = ("未确认"+self.before.name+"，请检查显示器设置" if isinstance(self.before,RES.Change)
                                else "未确认原布局，请检查显示器设置")
            elif not self.message:
                self.message = "已恢复" + self.before.name
            self.phase = 'idle'
            self.proc = self.before = self._target = None
            return
        if rc is not None:
            self.stop("系统未接受临时切换" if rc in (1, 2) else "")
            return
        try:
            response = self.channel.recv(1)
        except BlockingIOError:
            response = None
        except OSError:
            response = b''
        if response == b'':
            self.stop("临时切换已结束")
            return
        if response == b'R' and self.phase == 'starting':
            self._ready = True
        if response == b'K' and self.phase == 'confirming':
            if self._save_requested:
                self._save_requested = False
                if now>=self.deadline:
                    self.stop("保存确认已超时，请重新试用。")
                    return
                try:
                    self.committed = _save_placement(self.before,self._target)
                except Exception:
                    self.committed = False
                self.stop("" if self.committed else "系统未接受保存，请核对屏幕后重试。")
                return
            self.phase = 'kept'
        actual = _read(self.before)
        if self.phase == 'starting':
            if self._ready and actual == self.before.opposite():
                try:
                    self.channel.sendall(b'V')
                except OSError:
                    self.stop()
                    return
                self.deadline = now + PREVIEW_SECONDS
                self.phase = 'preview'
            elif now - self.started >= START_LIMIT or (actual and actual != _baseline(self.before) and
                                                        actual != self.before.opposite()):
                self.stop("无法确认新模式")
                return
        elif actual != self.before.opposite():
            self.stop("显示器连接或模式已变化")
            return
        if self.phase != 'kept' and now >= self.deadline:
            self.stop()
