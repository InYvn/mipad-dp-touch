"""Short-lived, foreground-only two-finger commands for the bundled TouchStage.

The plugin receives only a gesture name and two local midpoints on commit.
All device binding, contact interpretation and ownership stay in the host.
"""
import math
import time

import dptouch_input_check as Check
import dptouch_plugin_screens as Screens
from dptouch_paper_motion import Pane,Pair


def _rect(frame):
    return (*frame.origin,*frame.size)


def foreground(owner,screen):
    import AppKit as A
    w = owner.win
    if (not A.NSApp.isActive() or not w.isVisible() or not w.isKeyWindow() or w.isMiniaturized()
            or not w.occlusionState() & A.NSWindowOcclusionStateVisible or w.attachedSheet()
            or owner.stage.window()!=w or owner.stage.isHiddenOrHasHiddenAncestor()
            or owner.stage.isFlipped()):
        return None
    current = w.screen()
    if (not current or int(current.deviceDescription()["NSScreenNumber"])!=screen.tablet
            or _rect(current.frame())!=screen.frame or _rect(current.visibleFrame())!=screen.visible
            or not A.NSContainsRect(current.frame(),w.frame())):
        return None
    view = owner.stage
    area = w.convertRectToScreen_(view.convertRect_toView_(view.bounds(),None))
    if A.NSContainsRect(w.frame(),area):
        return _rect(area)


def ready(host,owner,layout):
    screen = Check.screen(layout)
    if not screen or layout["primary"]==screen.tablet:
        return "请连接独立平板扩展屏，退出数位板或镜像。"
    if (owner.layout!=layout or owner.live and (owner.reverse or owner.live!=layout
                                               or not owner.located())):
        return "请让平板控场，另一块屏幕放映。"
    if not foreground(owner,screen):
        return "请把控场窗口完全移到平板，并保持在前台。"
    if owner.job or owner.cues.active:
        return "请先结束导出或退出分步讲解。"
    source = host.engine.input_check_source(screen)
    if not source or source.mode!="native":
        return "需启用系统原生手指触控。"
    return source.blocker(Check.SPREAD) or source.blocker(Check.PEN) or source


class Session:
    def __init__(self,owner,source,token):
        self.owner,self.source,self.token = owner,source,token
        self.track = Pair()

    def poll(self,host,now):
        ctl = self.owner
        if (not host.enabled or getattr(host,"_quitting",False) or ctl.job or ctl.cues.active
                or ctl.live and (ctl.reverse or ctl.live!=ctl.layout or not ctl.located())
                or Check.screen(ctl.layout)!=self.source.screen):
            return None
        area = foreground(ctl,self.source.screen)
        if not area:
            return None
        paper = tuple(ctl.stage.paper())
        if (len(paper)!=4 or min(*area[2:],*paper[2:])<=0
                or not all(math.isfinite(v) for v in (*paper,*area))):
            return None
        pair = host.engine.read_paper(self.token)
        if pair is None:
            return None
        snapshot,pen_down = pair
        deck = ctl.deck
        geometry = Pane(area,paper,ctl.focus.level,(id(deck),deck.index,id(deck.board)))
        preview,move = self.track.consume(snapshot,self.source,geometry,now,
            inhibited=pen_down or ctl.modal or ctl.focus.tracking or ctl.bar.selection.active
                      or bool(deck.board.tool))
        result = dict(ok=True,preview=preview.kind if preview else "")
        if move:
            # Check the actual display arrangement again at the action boundary.
            if Screens.current(host)!=ctl.layout:
                return None
            result.update(command=move.kind,origin=move.origin,target=move.target)
        return result


def close(host):
    session = getattr(host,"_paper_session",None)
    if session:
        host._paper_session = None
        session.track.clear()
        host.engine.stop_input_check(session.token)


def request(host,owner,action):
    """An unrelated plugin cannot displace a session or obtain its results."""
    if (host is None or owner is None or getattr(host,"_plug_ctls",{}).get("touchstage") is not owner):
        return dict(ok=False,reason="请在配套版 App 中打开双屏演示。")
    try:
        session = getattr(host,"_paper_session",None)
        if session and session.owner is not owner:
            close(host)
            session = None
        if action=="stop":
            close(host)
            return dict(ok=True)
        if action=="cancel":
            if session:
                session.track.block(time.monotonic(),.28)
            return dict(ok=bool(session))
        if action=="poll":
            result = session.poll(host,time.monotonic()) if session else None
            if result is not None:
                return result
            close(host)
            return dict(ok=False,reason="双指控页已结束，请检查前台窗口和设备。")
        if action not in ("check","start") or session:
            return dict(ok=False,reason="请先结束上一次双指控页。")
        if (getattr(getattr(host,"_input_check_ui",None),"area",None) is not None
                or getattr(getattr(host,"_pressure_ui",None),"lesson",None) is not None):
            return dict(ok=False,reason="请先完成触控检查或笔感向导。")
        source = ready(host,owner,Screens.current(host))
        if isinstance(source,str):
            return dict(ok=False,reason=source)
        if action=="start":
            token = host.engine.observe_paper(source)
            if token is None:
                return dict(ok=False,reason="请先抬笔，结束其他触控检查后再试。")
            host._paper_session = Session(owner,source,token)
        return dict(ok=True)
    except Exception:
        close(host)
        return dict(ok=False,reason="无法确认平板或书写区，已停止双指控页。")
