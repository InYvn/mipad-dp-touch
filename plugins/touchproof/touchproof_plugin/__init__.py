"""TouchProof. Read-only page comparison with an optional second display."""
import math

import AppKit as A
import objc

import dptouch_sdk as SDK
from . import _chrome as C
from . import pair as P
from . import compare as D
from . import sheets as S
from . import art
from . import choose
from . import views as V
from . import review as Rv
from . import report
from . import review_ui as Review
from . import alignment_ui as Align

VERSION = "0.3.1"



def _placed(win,d):
    screen = win.screen()
    return bool(screen and win.isVisible() and int(screen.deviceDescription()["NSScreenNumber"])==d["id"]
                and A.NSEqualRects(win.frame(),C.R(*d["visible"]))
                and A.NSEqualRects(screen.frame(),C.R(*d["frame"]))
                and A.NSEqualRects(screen.visibleFrame(),win.frame()))


class MDPTouchProof(A.NSObject):
    @objc.python_method
    def configure(self,on_hide):
        self.on_hide = on_hide
        self.win = self.view = self.layout = self.live = None
        self.session = self.gesture = None
        self.review = self.pending = self.review_job = self.review_timer = None
        self.reviewing = False
        self.alignment = self.align_timer = None
        self.index = self.timer = None
        self.surfaces = ()
        self.choosing = self.placing = self.observing = False
        self.note = ""
        self.epoch = 0
        return self

    @property
    def targets(self):
        return P.targets(self.layout)

    @objc.python_method
    def start_tip(self):
        if not all(self.session.docs):
            return "请先选择 A 原稿和 B 改稿。"
        pair,reason = P.displays(self.layout)
        if not pair:
            return reason
        if self.timer or self.review_job:
            return "请等待当前任务结束，或先取消任务。"
        if not self.session.order.complete and (self.reviewing or not self.session.order.rows):
            return "请先翻到两版都有内容的页面，或重新配页。"
        return f"{pair[0].get('name') or '另一屏'} 显示 A 原稿，平板显示 B 改稿。"

    @property
    def is_visible(self):
        return bool(self.live or (self.win and self.win.isVisible()))

    @property
    def unsaved(self):
        return bool(self.pending or self.review_job or
                    (self.review and self.review.book.dirty and self.review.book.items))

    @objc.python_method
    def build(self):
        if self.win:
            return
        self.session = P.Session(S.practice_pair())
        self.win,self.view = V.make(self)
        self.surfaces = tuple(V.make(self,side) for side in (V.PRIMARY,V.TABLET))
        self.refresh()

    @objc.python_method
    def presenting(self,view):
        if self.placing or not self.session:
            return False
        if view==self.view:
            return not self.live
        if self.live and self.targets and view.role in (V.PRIMARY,V.TABLET):
            win,panel = self.surfaces[view.role]
            return view==panel and _placed(win,self.targets[view.role])
        return False

    @objc.python_method
    def redraw(self):
        if self.live:
            for _,v in self.surfaces:
                v.setNeedsDisplay_(True)
        else:
            self.view.setNeedsDisplay_(True)

    @objc.python_method
    def refresh(self):
        if self.view and self.session:
            if self.live:
                for _,v in self.surfaces:
                    V.update(v,self)
            else:
                V.update(self.view,self)

    @objc.python_method
    def valid_dual(self):
        targets = self.targets
        return bool(targets and SDK.dp_layout()==self.layout and
                    all(_placed(win,d) for (win,_),d in zip(self.surfaces,targets)))

    @objc.python_method
    def stop_output(self):
        self.live = self.gesture = None
        for win,view in self.surfaces:
            win.setAlphaValue_(0.)
            win.orderOut_(None)
            V.RV.clear(view)

    @objc.python_method
    def discard_filter(self):
        if self.timer:
            self.timer.invalidate()
            self.timer = None
        self.index = None

    @objc.python_method
    def filter_pages(self):
        if self.index:
            self.discard_filter()
            return
        if not all(self.session.docs):
            return
        self.index = D.PageFilter(self.session)
        self.timer = A.NSTimer.timerWithTimeInterval_target_selector_userInfo_repeats_(
            .024,self,"scanFrame:",None,True)
        A.NSRunLoop.mainRunLoop().addTimer_forMode_(self.timer,A.NSRunLoopCommonModes)

    def scanFrame_(self,timer):
        if timer!=self.timer or not self.index or not self.session:
            return
        try:
            if self.live and not self.valid_dual():
                self.hide()
                return
            with objc.autorelease_pool():
                self.index.step(self.session)
            if not self.index.complete:
                for v in ([v for _,v in self.surfaces] if self.live else [self.view]):
                    V.progress(v,self)
                return
            self.timer.invalidate()
            self.timer = None
            first = self.index.first()
            if first:
                self.change_pages(first)
            else:
                self.discard_filter()
                self.note = "未标出变化页，保留全部页面。请再核对细节。"
        except Exception:
            self.discard_filter()
            self.note = "未能完成筛选，已保留整稿。可以逐页查看。"
        self.refresh()

    @objc.python_method
    def nearby(self,delta):
        order = self.session.order
        if self.index:
            return self.index.nearby(order,delta)
        return order.advance(delta)

    @objc.python_method
    def start(self):
        if (self.live or self.review_job or self.alignment or not self.win.isVisible()
                or not (self.session.order.complete or self.session.order.rows)):
            return
        expected = self.layout
        if not self.targets or expected!=SDK.dp_layout():
            self.tick()
            return
        ticket = self.epoch
        self.choosing = True
        try:
            choice = C.alert("开始双屏校对？",
                self.start_tip()+"两边都可翻页与放大。滑动对照会在平板上显示两版。"
                "两屏均可看到文件名和校对标记，文字意见只在平板编辑。按 Esc 结束双屏。",
                ("取消","开始双屏"))
        finally:
            self.choosing = False
        if (choice!=1 or ticket!=self.epoch or not self.win or not self.win.isVisible()
                or self.layout!=expected or SDK.dp_layout()!=expected):
            return
        self.placing = True
        try:
            # Never reveal documents on an unverified screen, even for a frame.
            for (win,view),d in zip(self.surfaces,self.targets):
                win.setAlphaValue_(0.)
                win.setFrame_display_(C.R(*d["visible"]),False)
                V.update(view,self)
                win.orderFrontRegardless()
            if ticket!=self.epoch or not self.valid_dual():
                raise RuntimeError("screen changed")
            self.win.orderOut_(None)
            V.RV.clear(self.view)
            self.live = expected
            self.placing = False
            self.refresh()
            for win,view in self.surfaces:
                view.display()
            if ticket!=self.epoch or self.live!=expected or not self.valid_dual():
                raise RuntimeError("screen changed")
            for win,_ in self.surfaces:
                win.setAlphaValue_(1.)
            self.surfaces[1][0].makeKeyWindow()
        except Exception:
            self.hide()
        finally:
            self.placing = False

    @objc.python_method
    def end(self):
        if not self.live:
            return
        if not self.valid_dual():
            self.hide()
            return
        if self.reviewing:
            Review.finish_editing(self)
            self.review.rubber = None
        self.stop_output()
        self.epoch += 1
        self.note = ""
        self.refresh()
        self.win.makeKeyAndOrderFront_(None)

    @objc.python_method
    def compare(self):
        s = self.session
        if not s.order.complete:
            s.mode = P.PAIR
            return
        try:
            if not s.found:
                s.found = D.analyze(s.docs,s.order.pages,s.sensitivity)
            s.mode = P.DIFF
        except Exception:
            s.mode = P.PAIR
            s.found = s.selected = None
            self.note = "这两页暂时无法计算差异。请用并排或滑动核对。"

    @objc.python_method
    def change_pages(self,order):
        if order and (order.shift!=self.session.order.shift or order.rows!=self.session.order.rows):
            self.discard_filter()
        if order and self.session.navigate(order) and self.session.mode==P.DIFF:
            self.compare()

    @objc.python_method
    def choose(self,key):
        ticket = self.epoch
        s = self.session
        self.choosing = True
        try:
            if key=="align":
                order = choose.pages(s.order)
                if self.epoch==ticket and (not self.live or self.valid_dual()):
                    if order:
                        self.discard_filter()
                    self.change_pages(order)
                return
            if self.live:
                return
            side = int(key[-1])
            path = choose.file(side)
            if not path or ticket!=self.epoch:
                return
            doc = S.read(path)
            if ticket!=self.epoch:
                return
            # Never mix a real document with the synthetic practice pages.
            docs = [d if d and d.kind!="demo" else None for d in s.docs]
            docs[side] = doc
            if not Review.replacing(self):
                return
            self.discard_filter()
            self.session = P.Session(docs)
        except ValueError as e:
            if ticket==self.epoch:
                self.note = str(e)
        except Exception:
            if ticket==self.epoch:
                self.note = "未能打开文件或配对页码，当前内容未变。"
        finally:
            self.choosing = False


    def controlTextDidChange_(self,notification):
        Review.note(self,notification.object())

    def reviewFrame_(self,timer):
        Review.progress(self,timer)

    def alignFrame_(self,timer):
        Align.progress(self,timer)

    def performAction_(self,sender):
        if (self.choosing or self.placing or not self.session or not sender.isEnabled()
                or sender.isHidden() or not self.presenting(sender.superview())):
            return
        if self.live and not self.valid_dual():
            self.hide()
            return
        self.gesture = None
        key = str(sender.identifier())
        s = self.session
        self.note = ""
        if self.alignment or key=="match":
            try:
                if key=="match":
                    Align.begin(self)
                elif key.startswith("m_"):
                    Align.action(self,key[2:],sender)
            except ValueError as e:
                self.note = str(e)
            except Exception:
                Align.cancel(self)
                self.note = "无法完成内容配页，请重试。"
        elif key=="book" or self.reviewing:
            Review.action(self,key)
        elif key=="filter":
            self.filter_pages()
        elif key in ("open0","open1","align"):
            self.choose(key)
        elif key=="start":
            self.start()
        elif key=="end":
            self.end()
        elif key=="practice":
            if not Review.replacing(self):
                return
            self.discard_filter()
            self.session = P.Session(S.practice_pair())
        elif key=="clear":
            if not Review.replacing(self,clear=True):
                return
            self.discard_filter()
            self.session = P.Session((None,None))
        elif key==P.DIFF:
            self.compare()
        elif key in (P.PAIR,P.WIPE):
            s.mode = key
            s.selected = None
        elif key in ("prev","next"):
            self.change_pages(self.nearby(1 if key=="next" else -1))
        elif key=="same":
            self.change_pages(s.order.reset())
        elif key=="sense":
            self.discard_filter()
            s.sensitivity = (s.sensitivity+1)%len(D.LEVELS)
            s.selected = s.found = None
            s.camera = P.Camera()
            s.marker = None
            self.compare()
        elif key in ("before","after"):
            s.choose_region(1 if key=="after" else -1)
        elif key=="home":
            s.camera = P.Camera()
            s.marker = s.selected = None
        elif key in ("plus","minus"):
            s.camera = s.camera.scale(s.camera.level(key=="plus"))
        self.refresh()

    @objc.python_method
    def pointer(self,view,phase,p,clicks=1):
        if (self.choosing or self.timer or self.review_job or self.alignment or not self.presenting(view)
                or not all(math.isfinite(t) for t in p)):
            return
        if self.reviewing:
            if self.live and not self.valid_dual():
                self.hide()
                return
            Review.pointer(self,view,phase,p,clicks)
            return
        s = self.session
        if phase=="down":
            self.gesture = None
            hit = art.locate(s,view.role,view.bounds().size,p)
            if not hit:
                return
            vp,_,split = hit
            self.note = ""
            point = P.local(s.camera.frame(vp),p)
            if clicks==2:
                if split:
                    s.line = .5
                else:
                    s.camera = (P.Camera() if s.camera.zoom==P.LEVELS[-1] else
                                P.Camera.at(s.camera.level(),point))
                    s.marker = point
                self.refresh()
                return
            self.gesture = (view,p,vp,s.camera,split)
        if not self.gesture or self.gesture[0]!=view:
            return
        _,start,vp,before,split = self.gesture
        if split:
            s.line = P.local(vp,p)[0]
        elif math.dist(start,p)<3.5 and phase=="up":
            point = P.local(before.frame(vp),p)
            s.marker = None if s.marker and math.dist(P.screen(before.frame(vp),s.marker),p)<12 else point
        elif before.zoom>1.:
            s.camera = before.move((p[0]-start[0])/vp[2],(p[1]-start[1])/vp[3])
        elif phase!="down":
            s.marker = P.local(vp,p)
        if phase=="up":
            self.gesture = None
            self.refresh()
        else:
            self.redraw()

    @objc.python_method
    def magnify(self,view,p,delta):
        if (self.choosing or self.timer or self.review_job or self.alignment
                or not self.presenting(view) or not math.isfinite(delta)
                or not all(math.isfinite(t) for t in p)):
            return
        s = self.session
        hit = art.locate(s,view.role,view.bounds().size,p)
        if hit:
            self.gesture = None
            if self.reviewing:
                self.review.rubber = None
            s.camera = s.camera.scale(s.camera.zoom*(1+P.clamp(delta,-.8,1.)),hit[1])
            self.refresh()


    def windowShouldClose_(self,window):
        self.escape()
        return False

    @objc.python_method
    def escape(self):
        if self.alignment:
            Align.cancel(self)
            self.note = ""
            self.refresh()
        elif self.review_job:
            self.note = "已取消收集" if isinstance(self.review_job,Rv.Batch) else "已取消导出"
            Review.cancel(self)
            self.refresh()
        elif self.live:
            self.end()
        elif self.reviewing:
            Review.leave(self)
            self.refresh()
        else:
            self.hide()

    def windowDidMove_(self,notification):
        if self.live and not self.placing and not self.valid_dual():
            self.hide()

    def windowDidResize_(self,notification):
        if self.placing or not self.win:
            return
        self.gesture = None
        if self.reviewing:
            self.review.rubber = None
        if self.live and not self.valid_dual():
            self.hide()
        else:
            self.refresh()

    def privacyChanged_(self,notification):
        self.hide()

    @objc.python_method
    def tick(self):
        if self.placing:
            return
        layout = SDK.dp_layout()
        if self.live:
            if layout!=self.live or not self.valid_dual():
                self.hide()
        elif layout!=self.layout:
            self.layout = layout
            self.refresh()

    @objc.python_method
    def show(self):
        self.build()
        self.note = ""
        self.session = self.session or P.Session(S.practice_pair())
        self.layout = SDK.dp_layout()
        if not self.observing:
            center = A.NSWorkspace.sharedWorkspace().notificationCenter()
            for name in (A.NSWorkspaceWillSleepNotification,A.NSWorkspaceScreensDidSleepNotification,
                         A.NSWorkspaceSessionDidResignActiveNotification,
                         A.NSWorkspaceActiveSpaceDidChangeNotification):
                center.addObserver_selector_name_object_(self,"privacyChanged:",name,None)
            self.observing = True
        try:
            if self.targets:
                main = self.targets[0]
                _,_,w,h = main["visible"]
                a,b = self.win.frame().size
                self.win.setFrame_display_(C.panel_frame(main,min(a,w),min(b,h)),False)
            else:
                self.win.center()
            self.refresh()
            self.view.display()
            self.win.makeKeyAndOrderFront_(None)
            A.NSApp.activateIgnoringOtherApps_(True)
            if not self.win.isVisible():
                self.hide()
        except Exception:
            self.hide()
            raise

    @objc.python_method
    def hide(self):
        self.epoch += 1
        Align.cancel(self)
        self.discard_filter()
        Review.clear(self)
        self.session = self.layout = self.gesture = None
        self.note = ""
        if self.observing:
            A.NSWorkspace.sharedWorkspace().notificationCenter().removeObserver_(self)
            self.observing = False
        self.stop_output()
        if self.win:
            self.win.orderOut_(None)
        if self.on_hide:
            self.on_hide()

    @objc.python_method
    def toggle(self):
        self.hide() if self.is_visible else self.show()

    @objc.python_method
    def suspend(self,reason):
        if self.is_visible or self.placing or self.choosing:
            self.hide()

    @objc.python_method
    def close(self):
        self.hide()
        self.pending = None
        if self.win:
            for window,view in (*self.surfaces,(self.win,self.view)):
                if view.comment is not None:
                    view.comment.setDelegate_(None)
                for b in view.controls.values():
                    b.setTarget_(None)
                view.owner = None
                window.setDelegate_(None)
                window.close()
            self.win = self.view = None
            self.surfaces = ()


def create(on_hide=None,log=None):
    return MDPTouchProof.alloc().init().configure(on_hide)
