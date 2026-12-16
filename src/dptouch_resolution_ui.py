"""Confirm a one-session panel mode on the non-tablet display."""
import AppKit as A
import objc

import dptouch_mirror as M
import dptouch_desk as DESK
import dptouch_resolution as RES
import dptouch_scale_compare as D
import dptouch_scale_ui as SCALE
import dptouch_digitizer_ui as DIGITIZER
from dptouch_display_plugins import DISPLAY_PLUGINS
from dptouch_surface_ui import R,action,_text as text,_color as color,_box as box


W,H = 464,236
HELP = "选中档位后可先试用 15 秒，或点「应用」直接切换。"
REQUIRE = "试用需要主屏和一块已识别的小米平板，且平板为扩展副屏。"
PENDING = ("starting","preview","confirming")


def owns(session):
    return isinstance(getattr(session,"before",None),RES.Change)


def blocker(app):
    if not app.enabled or getattr(app,"_quitting",False):
        return "桥接已暂停，无法试用。"
    if app.mirror_preview.busy:
        return "请先结束其他临时显示模式。"
    if getattr(app,"_pen_guide_window",None) is not None:
        return "请先完成笔尖对齐或黑边测量。"
    drawing = getattr(app,"_digitizer_ui",None)
    if DIGITIZER.active(app) or getattr(drawing,"picker",None):
        return "请先结束数位板模式。"
    if getattr(getattr(app,"_input_check_ui",None),"area",None):
        return "请先结束触控检查。"
    if getattr(getattr(app,"_picture_ui",None),"area",None):
        return "请先结束画面检查。"
    plugins = getattr(app,"_plug_ctls",{})
    if any(getattr(plugins.get(p["id"]),"is_visible",False) for p in DISPLAY_PLUGINS):
        return "请先收起正在使用的双屏插件。"
    return ""


def unavailable(app):
    target = getattr(app,"_disp_tgt",None)
    if not D.identity(target):
        return REQUIRE
    if target.get("main"):
        return "平板是主屏。双屏扩展时，请在「平板摆放」中试用档位。"
    why = blocker(app)
    if why:
        return why
    pair = M.current()
    return "" if pair and not pair.mirrored and pair.tablet==target["id"] else REQUIRE


def _primary(did):
    for screen in A.NSScreen.screens():
        if int(screen.deviceDescription()["NSScreenNumber"])==did:
            return screen


class MDPModeReadback(A.NSView):
    def drawRect_(self,dirty):
        A.NSColor.windowBackgroundColor().setFill()
        A.NSRectFill(self.bounds())
        if not getattr(self,"picture",None):
            return
        title,note,before,after,progress = self.picture
        dim = A.NSColor.secondaryLabelColor()
        text(title,R(22,188,W-44,32),18,bold=True)
        box(R(23,175,W-46,5),2.5,color(0x8992A4,.2))
        if progress:
            box(R(23,175,(W-46)*progress,5),2.5,color(0x2486E6))
        for i,(label,state) in enumerate((("原档位",before),("试用档位",after))):
            x = 21+i*224
            box(R(x,96,198,64),10,color(0x3984CD,.12) if i else color(0x8992A4,.1))
            if state.layout:
                role = "平板为主" if state.layout.tablet_primary else "另一屏为主"
                label = ("原" if not i else "新")+" · "+role+" · "+DESK.position(state.layout.edge,state.layout.alignment)
            text(label,R(x+13,131,175,20),11.5,fg=dim)
            text(state.mode.label,R(x+13,105,175,23),13.5,bold=True)
        text("→",R(218,110,28,36),18,fg=dim,align="center")
        text(note,R(22,62,W-44,26),12.5,fg=dim)


class MDPModeTrial(A.NSObject):
    @objc.python_method
    def configure(self,app):
        self.app = app
        self.request = None
        self.win = A.NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
            R(0,0,W,H),A.NSWindowStyleMaskTitled|A.NSWindowStyleMaskClosable,
            A.NSBackingStoreBuffered,False)
        self.win.setTitle_("平板分辨率试用")
        self.win.setReleasedWhenClosed_(False)
        self.win.setHidesOnDeactivate_(False)
        self.win.setFloatingPanel_(True)
        self.win.setMovable_(False)
        self.win.setDelegate_(self)
        self.view = MDPModeReadback.alloc().initWithFrame_(R(0,0,W,H))
        self.win.setContentView_(self.view)
        self.restore = action(self.view,self,R(20,15,206,36),"restore","modeDecision:")
        self.confirm = action(self.view,self,R(237,15,207,36),"apply","modeDecision:")
        self.restore.setKeyEquivalent_("\x1b")
        return self

    @objc.python_method
    def matches(self):
        return self.request is not None and self.app.mirror_preview.before is self.request

    @objc.python_method
    def on_main(self):
        if not self.win.isVisible() or not self.win.isOnActiveSpace():
            return False
        screen = self.win.screen()
        return bool(screen and self.request and
                    int(screen.deviceDescription()["NSScreenNumber"])==self.request.before.primary and
                    A.NSContainsRect(screen.visibleFrame(),self.win.frame()))

    @objc.python_method
    def present(self):
        screen = _primary(self.request.before.primary)
        if not screen:
            return False
        frame = screen.visibleFrame()
        w,h = self.win.frame().size
        if frame.size.width<w or frame.size.height<h:
            return False
        self.win.setFrameOrigin_(A.NSMakePoint(round(A.NSMidX(frame)-w/2),round(A.NSMidY(frame)-h/2)))
        self.win.makeKeyAndOrderFront_(None)
        if not self.on_main():
            self.win.orderOut_(None)
            return False
        return True

    @objc.python_method
    def begin(self,request):
        session = self.app.mirror_preview
        if session.busy:
            return "请先结束其他临时显示模式。"
        self.request = request
        self.win.setTitle_("平板档位和摆放" if request.before.layout else "平板分辨率试用")
        self.paint("starting")
        if not self.present():
            self.request = None
            return "无法在平板以外的屏幕显示确认窗口，未试用。"
        self.app.brightness_probe.cancel()
        session.start(request)
        if not self.matches():
            self.win.orderOut_(None)
            self.request = None
            return session.message or "连接已变化，请重新选择。"
        self.app._disp_tick = 0
        return ""

    @objc.python_method
    def paint(self,phase):
        session = self.app.mirror_preview
        seconds = min(M.PREVIEW_SECONDS,session.seconds) if phase=="preview" else 0
        title = {"starting":"正在核对平板的新档位…",
                 "preview":f"还剩 {seconds} 秒，随后自动恢复",
                 "confirming":"正在确认平板档位…",
                 "kept":"本次连接已保留试用档位",
                 "stopping":"正在核对原档位…"}.get(phase,session.message or "试用已结束")
        note = "本次保留只持续到断开、暂停或退出。关闭窗口会取消试用。"
        if phase=="kept":
            note = "断开、暂停或退出后结束。也可在「显示缩放」中提前结束。"
        elif phase in ("stopping","idle"):
            note = "试用不会覆盖「退回切换前的档位」记录。"
        old,new = self.request.before,self.request.opposite()
        if old.layout:
            title = {"starting":"正在核对主屏、排列和档位…","confirming":"正在保存到系统…",
                     "stopping":"正在核对保存结果…" if session.committed else "正在核对原档位和排列…"}.get(phase,title)
            note = "确认后将主屏、排列和档位保存到系统。超时或关闭会恢复。"
            if phase in ("confirming","stopping"):
                note = "核对完成后可继续调整。请稍候。"
        progress = 1. if phase=="kept" else seconds/M.PREVIEW_SECONDS
        self.view.picture = (title,note,old,new,progress)
        self.view.setAccessibilityElement_(True)
        self.view.setAccessibilityRole_(A.NSAccessibilityGroupRole)
        role = ("新主屏为"+("平板" if new.layout.tablet_primary else "另一屏")+"。") if new.layout else ""
        self.view.setAccessibilityLabel_(f"{title}。{role}原档位 {old.mode.label}。试用档位 {new.mode.label}。{note}")
        self.view.setNeedsDisplay_(True)
        self.restore.update_label("恢复"+self.request.name if phase=="kept" else "立即恢复",
                                  phase in PENDING+("kept",) and not (old.layout and phase=="confirming"))
        label = "保存到系统" if old.layout else "本次保留"
        self.confirm.update_label({"idle":"关闭","kept":"收起"}.get(phase,label),
                                  phase in ("kept","idle") or seconds>0)
        self.restore.setHidden_(phase=="idle")
        self.restore.setKeyEquivalent_("" if phase=="idle" else "\x1b")
        self.confirm.setKeyEquivalent_("\x1b" if phase=="idle" else "")

    def modeDecision_(self,sender):
        if not self.request or not self.win.isVisible() or not sender.isEnabled():
            return
        session = self.app.mirror_preview
        if self.matches():
            if sender is self.restore:
                session.stop()
            elif sender is self.confirm:
                if session.phase=="kept":
                    self.win.orderOut_(None)
                    return
                if session.phase=="preview" and self.on_main() and session.seconds>0:
                    if self.request.before.layout:
                        session.save()
                    else:
                        session.keep()
                else:
                    session.stop()
            self.paint(session.phase)
        elif sender is self.confirm:
            self.win.orderOut_(None)
            self.request = None

    def windowWillClose_(self,notification):
        session = self.app.mirror_preview
        if self.matches() and session.phase in PENDING:
            session.stop()
        elif not self.matches():
            self.request = None

    @objc.python_method
    def refresh(self):
        session = self.app.mirror_preview
        if not self.request:
            return
        if not self.matches():
            if self.request.before.layout:
                editor = getattr(self.app,"_placement_panel",None)
                reopen = (editor and self.win.isVisible() and not session.busy and
                          self.app.enabled and not self.app._quitting)
                self.win.orderOut_(None)
                self.request = None
                if reopen:
                    self.app._sync_display(force=True)
                    editor.controlled = True
                    editor.show()
                return
            if not session.busy and self.on_main():
                self.paint("idle")
            else:
                self.win.orderOut_(None)
                self.request = None
            return
        if session.phase in PENDING and not self.on_main():
            # A main-display change translates the coordinate system. Keep
            # confirmation on the companion whose mode isn't changing.
            if not (self.request.switch_main and self.win.isVisible() and
                    session.phase in ("starting","preview") and self.present()):
                session.stop()
        if self.win.isVisible():
            self.paint(session.phase)


def start(owner,sender):
    if (sender is not owner.c.get("mode_trial") or not sender.isEnabled()
            or not owner.mode_panel.isVisible()):
        return
    app = owner.app
    status = owner.c["mode_status"]
    i = owner.c["disp"].indexOfSelectedItem()
    sig = owner._disp_sig
    if i<0 or not sig or sig!=owner._mode_signature():
        status.setStringValue_("请重新选择档位。")
        return
    app._sync_display(force=True)
    owner._sync_display()
    if (sig!=owner._disp_sig or i!=owner.c["disp"].indexOfSelectedItem()
            or not sender.isEnabled() or not owner.mode_panel.isVisible()):
        status.setStringValue_("档位或连接已变化，请核对后再选择。")
        return
    error = unavailable(app)
    if error:
        status.setStringValue_(error)
        return
    plan = D.read(app)
    state = M.resolution(plan.device) if plan else None
    if not state or state.mode!=plan.current or not 0<=i<len(plan.choices):
        status.setStringValue_("无法确认当前档位，请重新扫描。")
        return
    try:
        request = RES.Change(state,plan.choices[i])
    except ValueError as exc:
        status.setStringValue_(str(exc))
        return
    SCALE.close(owner)
    error = begin(app,request)
    if error:
        status.setStringValue_(error)
        return
    owner.mode_panel.orderOut_(None)
    owner._sync_display()


def begin(app,request):
    error = blocker(app)
    if error:
        return error
    trial = getattr(app,"_mode_trial",None)
    if trial is None:
        app._mode_trial = trial = MDPModeTrial.alloc().init().configure(app)
    return trial.begin(request)


def reveal(app):
    panel = getattr(app,"_mode_trial",None)
    if panel and panel.matches():
        panel.paint(app.mirror_preview.phase)
        panel.present()


def tick(app):
    panel = getattr(app,"_mode_trial",None)
    if panel:
        try:
            panel.refresh()
        except Exception:
            if owns(app.mirror_preview):
                app.mirror_preview.stop()
            close(app)


def close(app):
    panel = getattr(app,"_mode_trial",None)
    if panel:
        panel.win.orderOut_(None)
        panel.request = None
