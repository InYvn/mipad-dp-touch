"""Presenter-side policy. Pen-only ink is scoped to the optional navigation mode."""
import AppKit as A
import dptouch_sdk as SDK
from . import _chrome as C
from . import focus as F
from . import hand_guide as G
from . import outline as O


class Hands:
    def __init__(self,ctl):
        self.ctl = ctl
        self.timer = self.guide = None
        self.hint = ""

    @property
    def active(self):
        return self.timer is not None

    def sync(self):
        ctl = self.ctl
        if (ctl.cues.active or ctl.job) and (self.guide or self.active):
            self.stop()
        button = ctl.controls["hands"]
        C.state(button,active=self.active,enabled=not ctl.job and not ctl.cues.active,
                caption="关闭双指" if self.active else "双指控页")
        button.setToolTip_("停用双指，恢复普通书写" if self.active else
                           "请先退出分步讲解" if ctl.cues.active else
                           "专业笔书写，双指翻页、放大或移动。可离线预览手势。")
        if self.guide:
            self.guide.fit()

    def check(self):
        if self.guide:
            result = SDK.page_navigation(self.ctl,"check")
            self.guide.update_state(result["ok"],result.get("reason",""))

    def open(self):
        ctl = self.ctl
        if self.active:
            self.stop()
        elif not self.guide and not ctl.job and not ctl.cues.active:
            ctl.bar.selection.close()
            self.guide = G.MDPStageHandsGuide.alloc().initWithFrame_(ctl.view.bounds()).setup(ctl)
            ctl.view.addSubview_(self.guide)
            self.check()

    def select(self,sender):
        if not self.guide:
            return
        g,ctl = self.guide,self.ctl
        if sender==g.slider:
            g.setNeedsDisplay_(True)
            return
        key = next((k for k,b in g.buttons.items() if b==sender),None)
        if key is None or sender.isHidden() or not sender.isEnabled():
            return
        if key in G.STEPS:
            g.key = key
            g.update_state(g.ready,g.reason)
            return
        if key=="enable":
            result = SDK.page_navigation(ctl,"start")
            if not result["ok"]:
                g.update_state(False,result["reason"])
                return
            try:
                self.timer = A.NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
                    1./45,ctl,"pollHands:",None,True)
                if not self.timer:
                    raise RuntimeError()
            except Exception:
                SDK.page_navigation(ctl,"stop")
                g.update_state(False,"暂时无法开始双指控页。")
                return
        self.dismiss()
        ctl.refresh()

    def dismiss(self):
        g,self.guide = self.guide,None
        if g:
            g.owner = None
            g.removeFromSuperview()

    def stop(self):
        self.dismiss()
        if self.active:
            timer,self.timer = self.timer,None
            timer.invalidate()
            SDK.page_navigation(self.ctl,"stop")
            self.ctl.stop_draw()
        self.indicate("")

    def interrupt(self):
        if self.active:
            SDK.page_navigation(self.ctl,"cancel")
            self.indicate("")

    def indicate(self,hint):
        if hint!=self.hint:
            self.hint = hint
            self.ctl.stage.setNeedsDisplay_(True)

    def draw_hint(self,bounds):
        width = min(229,bounds.size.width-8)
        rect = C.R((bounds.size.width-width)/2,bounds.size.height-56,width,38)
        C.box(rect,13,C.rgb(0x302E59,.95))
        C.text(self.hint,rect,13,bold=True,color=C.rgb(0xFFFFFF),align="center")

    def poll(self,timer):
        if not self.timer or timer!=self.timer:
            return
        ctl = self.ctl
        try:
            reply = SDK.page_navigation(ctl,"poll")
            if not reply["ok"]:
                self.stop()
                ctl.note = reply["reason"]
                ctl.refresh()
                return
            deck,focus = ctl.deck,ctl.focus
            text = {"next":"抬手到下一页" if O.neighbor(deck,1) is not None else "已到最后一页",
                    "prev":"抬手到上一页" if O.neighbor(deck,-1) is not None else "已到第一页",
                    "in":f"抬手放大到 {focus.level+1} 倍",
                    "out":"抬手回到整页" if focus.level==2 else f"抬手缩小到 {focus.level-1} 倍",
                    "pan":"抬手移动讲者视野"}.get(reply.get("preview"),"")
            self.indicate(text)
            if (not reply.get("command") or ctl.job or ctl.modal or ctl.cues.active
                    or deck.board.tool or ctl.bar.selection.active or focus.tracking):
                return
            if ctl.live and (ctl.live!=SDK.dp_layout() or not ctl.located()):
                ctl.hide()
                return
            self.apply(reply)
        except Exception:
            self.stop()
            ctl.note = "双指控页已停止"
            ctl.refresh()

    def apply(self,reply):
        ctl = self.ctl
        kind = reply["command"]
        focus = ctl.focus
        if kind in ("prev","next"):
            if not focus.active:
                index = O.neighbor(ctl.deck,1 if kind=="next" else -1)
                if index is not None:
                    ctl.go(index)
            return
        if (kind not in ("pan","in","out") or not focus.active and kind!="in"
                or kind=="in" and focus.level>=F.LEVELS[-1]):
            return
        area,before = ctl.stage.paper(),tuple(ctl.stage.bounds().size)
        ctl.stop_draw()
        if kind!="pan":
            focus.change("smaller" if kind=="out" else "larger" if focus.active else "focus")
            # A private notebook can change from side-by-side to full width.
            ctl.refresh()
        if focus.active:
            after = tuple(ctl.stage.bounds().size)
            focus.center = F.carry(reply["origin"],reply["target"],area,before,after,
                                   ctl.stage.paper()[2:])
            ctl.redraw()
            ctl.thumb.setNeedsDisplay_(True)
