"""Optional local view of the active pen canvas. No changes to pen routing.

The user explicitly selects the drawing display with the OS chooser. A
single native feed gets the original region, never an expanded crop. No
pixel buffers, file names, or system input events cross into this module.
"""
import AppKit as A
import objc

import dptouch_digitizer_views as V
import dptouch_window_feed as Feed
from dptouch_surface_ui import R,_text,_color


FAIL = {
    "busy":"系统选择器正在使用中，请稍后再试。",
    "failed":"未能显示画布，请检查系统的共享提示和屏幕位置。",
    "rejected":"请选择专业笔映射的绘图屏。无法核对选屏或画布时，返显不会继续。",
    "timeout":"等待选屏或画面超时，请重新选择绘图屏。",
}
DARK = 0x131C2A


def consent(plan):
    x,y,w,h = plan.region
    mw,mh = plan.source.layout.main
    role,name = plan.source.drawing_role,plan.source.drawing_name
    target = role+(f"「{name}」" if name else "")
    area = (f"整个{role}（{w} × {h} 点）" if plan.region==plan.source.full else
            f"{role}左上角向右 {x}、向下 {y} 起的 {w} × {h} 点区域")
    return (f"请在系统选择器中选{target}（{mw} × {mh} 点）。系统按整块显示器授权。\n\n"
            f"这次请求的范围为{area}。画布导航仍取自该范围。其他窗口或通知进入这里也会显示，请先移走私密内容。\n\n"
            f"只在平板显示，不保存画面或采集声音。笔尖仍操作{role}，手指不能操作返显内容。"
            "画面可能有延迟，点平板底部「停止返显」结束共享。")


def projection(plan):
    """AppKit viewport, top-left crop inside the original source, clockwise angle."""
    layout = plan.source.layout
    x,y,w,h = V.inner((0.,0.,*layout.panel),plan.guide)
    turn = (layout.rotations[1]-plan.source.angle)%360
    return R(x,y,w,h),R(*plan.crop),turn


class MDPCanvasPreviewView(A.NSView):
    """An opaque local shield over the tablet desktop, not an input relay."""
    def acceptsFirstMouse_(self,event):
        return True

    def mouseDown_(self,event):
        pass

    def rightMouseDown_(self,event):
        pass

    def scrollWheel_(self,event):
        pass

    def drawRect_(self,dirty):
        _color(DARK).setFill()
        A.NSRectFill(self.bounds())
        w,h = self.bounds().size
        _text("正在等待画布…",R(20,h/2-20,w-40,40),17,bold=True,
              fg=_color(0xD6E1EC),align="center")


def output(frame):
    panel = V.transparent(frame)
    panel.setTitle_("画布返显 · 仅供查看")
    panel.setRestorable_(False)
    panel.setCollectionBehavior_(A.NSWindowCollectionBehaviorIgnoresCycle)
    panel.setMovable_(False)
    panel.setIgnoresMouseEvents_(False)
    panel.setOpaque_(True)
    panel.setBackgroundColor_(_color(DARK))
    # Leave the outline, tracing reference and controller above this paper.
    panel.setLevel_(A.NSFloatingWindowLevel-1)
    panel.setAlphaValue_(0.)
    view = MDPCanvasPreviewView.alloc().initWithFrame_(R(0,0,*frame.size))
    view.setAccessibilityLabel_("画布返显。仅专业笔操作绘图屏，手指可用底部控制栏。")
    view.setWantsLayer_(True)
    view.layer().setMasksToBounds_(True)
    panel.setContentView_(view)
    return panel


class MDPCanvasPreview(A.NSObject):
    @objc.python_method
    def configure(self,owner):
        self.owner = owner
        self.binding = owner.plan
        self.plan = owner.plan
        self.session = owner.session
        self.panel = self.feed = self.timer = None
        self.phase = "off"
        return self

    @objc.python_method
    def status(self,phase):
        self.phase = phase
        if self.owner and self.owner.windows:
            self.owner.windows[1].contentView().update_preview(self.plan,phase)

    @objc.python_method
    def current(self):
        owner = self.owner
        return bool(owner and owner.canvas is self and owner.session==self.session and owner.windows
                    and owner.app.enabled and not owner.app._quitting and owner.app.cfg.get("pro_pen")
                    and self.binding.same_canvas(owner.plan) and owner.plan is self.plan
                    and owner.app.engine.active_digitizer() is self.plan and owner.located())

    @objc.python_method
    def placed(self):
        panel = self.panel
        if not panel or not panel.isVisible() or panel.ignoresMouseEvents():
            return False
        screen = panel.screen()
        d = self.plan.source.layout
        expected = R(*self.plan.source.tablet_frame)
        return bool(screen and int(screen.deviceDescription()["NSScreenNumber"])==d.tablet
                    and A.NSEqualRects(screen.frame(),expected) and A.NSEqualRects(panel.frame(),expected)
                    and A.NSEqualRects(panel.contentView().bounds(),R(0,0,*d.panel)))

    @objc.python_method
    def begin(self):
        if not self.current() or self.phase!="off":
            self.dismiss()
            return
        try:
            source = self.plan.source
            self.feed = Feed.create()
            self.status("choosing")
            self.timer = A.NSTimer.timerWithTimeInterval_target_selector_userInfo_repeats_(
                .10,self,"canvasTick:",None,True)
            A.NSRunLoop.mainRunLoop().addTimer_forMode_(self.timer,A.NSRunLoopCommonModes)
            self.feed.selectCanvasOnDisplay_bounds_region_(
                source.layout.primary,R(*source.drawing_bounds),R(*self.plan.region))
        except Exception:
            self.failed("failed")

    @objc.python_method
    def attach(self):
        if (self.phase!="choosing" or not self.current()
                or self.owner.probe()!=self.plan.source):
            self.failed("changed")
            return
        layout = self.plan.source.layout
        self.panel = output(self.owner.windows[0].frame())
        self.panel.orderFrontRegardless()
        if not self.placed() or not self.current():
            self.failed("changed")
            return
        if not self.feed.startInView_displayNumber_(self.panel.contentView(),layout.tablet):
            self.failed(str(self.feed.state()))
            return
        self.status("starting")
        if not self.feed.showCanvasIn_crop_clockwise_(*projection(self.plan)):
            self.failed("changed")

    @objc.python_method
    def focus(self,plan):
        """Synchronize in the same run-loop turn as the confirmed pen update."""
        if self.phase!="live" or not self.binding.same_canvas(plan):
            return False
        self.plan = plan
        return bool(self.current() and self.placed() and self.feed.state()=="live"
                    and self.feed.showCanvasIn_crop_clockwise_(*projection(plan)))

    def canvasTick_(self,timer):
        if not self.owner or self.timer!=timer:
            return
        try:
            if not self.current() or (self.panel and not self.placed()):
                self.failed("changed")
                return
            state = str(self.feed.state())
            if state=="ready":
                self.attach()
            elif state=="live" and self.phase=="starting" and self.panel:
                self.status("live")
                self.panel.setAlphaValue_(1.)
            elif state!=self.phase or state not in ("choosing","starting","live"):
                self.failed(state)
        except Exception:
            self.failed("failed")

    @objc.python_method
    def failed(self,state):
        owner = self.owner
        was_live = self.phase=="live"
        self.dismiss()
        if owner and owner.session==self.session and owner.windows:
            # Never leave pen routing live after an unexpected loss of its video.
            if was_live or state=="changed":
                owner.stop()
            elif state in FAIL:
                owner.app._warn("画布返显未开启",FAIL[state])

    @objc.python_method
    def dismiss(self):
        if self.timer:
            self.timer.invalidate()
            self.timer = None
        feed,self.feed = self.feed,None
        panel,self.panel = self.panel,None
        owner,self.owner = self.owner,None
        self.phase = "off"
        bound = owner and owner.canvas is self
        if bound:
            owner.canvas = None
        try:
            if feed:
                feed.stop()
        finally:
            if panel:
                panel.setAlphaValue_(0.)
                panel.orderOut_(None)
                panel.close()
            if bound and owner.windows:
                owner.windows[1].contentView().update_preview(owner.plan,"off")
