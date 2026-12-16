"""TouchStage · dual-screen PDF presenter with an offline rehearsal mode."""
import math
import time
import AppKit as A
import objc
import dptouch_sdk as SDK
from . import _chrome as C
from . import _ink as I
from . import _paint as Paint
from . import _toolbar as T
from . import outline as O
from .atlas import Atlas
from . import document as D
from . import focus as F
from . import notebook as N
from . import notes as Notes
from . import session as S
from . import pace as Pace
from . import pace_ui as PaceUI
from . import steps as Steps
from . import views as V
from .hands import Hands
from .worksheet import Worksheet

VERSION = "0.9.0"


class MDPTouchStage(A.NSObject):
    @objc.python_method
    def configure(self, log, on_hide):
        self.log, self.on_hide = log, on_hide
        self.win = self.screen = self.geometry = self.deck = None
        self.other = self.notes = self.board_choice = None
        self.layout = self.live = self.held = None
        self.clock = S.Timer()
        self.pace = Pace.Session()
        self.review = None
        self.focus = F.Focus()
        self.hands = Hands(self)
        self.cues = Steps.Editor()
        self.blank = self.modal = self.observing = self.reverse = False
        self.transcribing = False
        self.atlas = None
        self.previous_frame = None
        self.job = self.writer = self.timer = None
        self.note = ""
        return self

    @property
    def is_visible(self):
        return bool(self.win and (self.win.isVisible() or self.screen.isVisible()))

    @property
    def unsaved(self):
        return bool(self.job or any(d and (d.dirty or (not d.personal and d.steps.dirty)) for d in
                    (self.deck,self.other,self.notes,self.notes.source if self.notes else None)))

    @objc.python_method
    def build(self):
        if self.win:
            return
        self.deck = D.Deck()
        self.win = V.presenter()
        self.screen = V.audience()
        self.win.owner = self
        self.view = V.MDPStageWorkspace.alloc().initWithFrame_(C.R(0,0,*V.SIZE))
        self.view.owner = self
        self.win.setContentView_(self.view)
        def page(role):
            return V.MDPStagePage.alloc().initWithFrame_(C.R(0,0,200,140)).setup(self,role)
        self.stage, self.thumb, self.audience = page("stage"), page("thumb"), page("audience")
        self.reference = page("reference")
        self.view.addSubview_(self.reference)
        self.view.addSubview_(self.stage)
        self.view.addSubview_(self.thumb)
        self.screen.setContentView_(self.audience)
        self.controls = {k:C.button(V.MDPStageButton,self.view,self,(0,0,60,36),k,title,
                                   style=style,accent=V.ACCENT)
                         for k,(title,style) in V.ACTIONS.items()}
        self.controls["hold"].setToolTip_("定格当前观众画面，此后的翻页、白板和批注只在控场屏显示")
        self.controls["blank"].setToolTip_("将观众画面暂时切到纯黑")
        self.controls["reset"].setToolTip_("归零，保留本轮用时供下一轮对照")
        self.controls["pace"].setToolTip_("暂停计时，设置演讲时长并查看各页用时。放映时请先结束。")
        self.controls["pages"].setToolTip_("打开缩略图总览，定位、筛选页面或编排本次放映清单")
        self.controls["marked"].setToolTip_("只列出有笔迹的页面，点选后跳至对应页")
        for key,tip in V.SV.TIPS.items():
            self.controls[key].setToolTip_(tip)
        for key,tip in (("smaller","缩小精写区域的倍率"),("larger","放大精写区域的倍率")):
            self.controls[key].setToolTip_(tip)
            self.controls[key].setAccessibilityLabel_(tip)
        self.bar = T.Toolbar(V.MDPStageButton,self.view,self,T.MARKS,accent=V.ACCENT)
        self.bar.buttons["clear"].setToolTip_("清空当前页批注，可撤回")
        self.win.setDelegate_(self)
        self.arrange()
        self.refresh()

    @objc.python_method
    def public_page(self):
        return self.deck.source if self.deck.personal else self.deck

    @objc.python_method
    def output(self):
        return self.held if self.held is not None else self.public_page()

    @objc.python_method
    def mode(self):
        return "notes" if self.deck.personal else "board" if self.deck.whiteboard else "pdf"

    @objc.python_method
    def can_append(self):
        return (self.deck.whiteboard and not self.deck.order
                and self.deck.index==len(self.deck)-1 and len(self.deck)<N.LIMIT)

    @objc.python_method
    def note_sizes(self):
        d = self.deck
        if d.personal:
            return d.source.sizes[d.index],d.sizes[d.index]

    @objc.python_method
    def arrange(self):
        g = self.geometry = V.layout(*self.view.bounds().size,zoom=self.focus.active,
                                     mode=self.mode(),live=bool(self.live),note_sizes=self.note_sizes(),
                                     steps=self.cues.active)
        for key in ("marked","board","notes","focus",*V.SV.ACTIONS):
            self.controls[key].setHidden_(key not in g["controls"])
        for key,frame in g["controls"].items():
            self.controls[key].setFrame_(C.R(*frame))
        self.bar.place(*g["toolbar"])
        if self.cues.active:
            for button in self.bar.buttons.values():
                button.setHidden_(True)
        self.stage.setFrame_(A.NSInsetRect(C.R(*g["ink"]),8,8))
        if self.hands.guide:
            self.hands.guide.fit()
        if self.atlas:
            self.atlas.fit()
        if self.review:
            self.review.fit()
        self.reference.setHidden_(not g["reference"])
        if g["reference"]:
            rect = C.R(*g["reference"])
            self.reference.setFrame_(rect if self.live else A.NSInsetRect(rect,8,8))
            self.reference.setNeedsDisplay_(True)
        self.thumb.setFrame_(C.R(*g["thumb"]))
        self.thumb.setNeedsDisplay_(True)
        self.view.setNeedsDisplay_(True)

    @objc.python_method
    def status(self):
        if self.job:
            return f"正在导出第 {self.job.index+1} / {len(self.job.order)} 页"
        if self.live:
            name = S.pair(self.live,self.reverse)[1]["name"]
            if self.blank:
                return "观众屏已暂黑 · " + name
            if self.held is not None:
                kind = "白板" if self.held.whiteboard else "PDF"
                return f"定格在{kind}第 {self.held.index+1} 页 · " + name
            if self.deck.personal:
                return "个人笔记不投屏  ·  原稿同步到 " + name
            return ("白板同步到 " if self.deck.whiteboard else "正在放映到 ") + name
        if self.deck.personal:
            return self.note or ("放大书写  ·  笔记不投屏" if self.focus.active else
                    "横线纸上书写  ·  笔记不投屏")
        if self.cues.active:
            return self.note or "分步讲解 · 小图预演观众画面"
        if not self.note and self.deck.whiteboard:
            sheet = self.deck.sheet
            label = f"{N.PAPERS[sheet.paper]}  ·  {N.FORMATS[sheet.shape]}"
            return label + ("  ·  点「纸张」管理页面" if self.view.bounds().size.width>=800 else "")
        return self.note or S.availability(self.layout)

    @objc.python_method
    def refresh(self):
        if not self.win:
            return
        self.pace.sync(self.clock.elapsed(),Pace.scene(self))
        b, d = self.controls, self.deck
        self.focus.sync(d)
        if self.cues.active and (d.personal or self.focus.active):
            self.cues.close()
        zoom = self.focus.active
        if self.geometry and (("factor" in self.geometry["text"])!=zoom or
                self.geometry["steps"]!=self.cues.active or
                self.geometry["note_sizes"]!=self.note_sizes() or
                self.geometry["mode"]!=self.mode() or self.geometry["live"]!=bool(self.live)):
            self.arrange()
        ready = self.job is None
        local = ready and not self.live
        board = d.whiteboard
        personal = d.personal
        order = self.public_page().order
        pos,total = O.position(d)
        b["demo"].setHidden_(personal or (not board and d.path==D.DEMO.resolve()))
        note_title = "• 对照笔记" if self.notes and self.notes.dirty else "对照笔记"
        C.state(b["notes"],enabled=ready and not board and d.exportable,
                caption="回到原稿" if personal else note_title,active=personal)
        b["notes"].setToolTip_(("回到公开批注，保留本页个人笔记" if personal else
                                "逐页对照书写，个人笔记不会放映" if d.exportable else
                                "请先打开一份允许导出的 PDF")+
                               ("，有未保存的笔记" if self.notes and self.notes.dirty else ""))
        C.state(b["demo"],enabled=bool(local or ready and board),caption="纸张 ▾" if board else "练习稿")
        b["demo"].setToolTip_("换底纹、插入白板页或调整页序" if board else "打开内置练习稿")
        if board and order:
            C.state(b["demo"],enabled=False)
            b["demo"].setToolTip_("在总览里退出清单后可更改白板页序或纸张")
        C.state(b["board"],enabled=ready,caption="返回 PDF" if board else "切到白板",active=board)
        b["board"].setToolTip_(("回到上次的 PDF 页" if board else "打开独立白板，保留当前页和笔迹")+
                               ("，另一份内容有未保存的修改" if self.other and self.other.dirty else ""))
        C.state(b["open"],enabled=local,caption="打开笔记…" if personal else
                "白板文件 ▾" if board else "打开 PDF…")
        b["open"].setToolTip_("打开与这份原稿配对的个人笔记" if personal else
                              "新建、保存或打开可编辑的白板" if board else "打开本地 PDF")
        has_steps = bool(self.public_page().steps.count)
        C.state(b["save"],enabled=not ready or local and d.exportable,
                caption="取消导出" if not ready else "导出对照…" if personal else "导出清单…" if order else
                "导出 PDF…" if board or has_steps else "导出副本…")
        b["save"].setToolTip_("单独导出含个人笔记、原稿和公开批注的并排 PDF" if personal else
                              "选择留空的练习版或含答案的完整版 PDF" if has_steps and d.exportable else
                              "导出整本白板的静态 PDF。可编辑版本请点下方「保存」" if board else
                              "放映结束后，可将每页笔迹保存到新的静态 PDF" if d.exportable
                              else "此文档含表单、签名或受限制，仅支持预演和放映")
        if order and d.exportable:
            b["save"].setToolTip_(f"按清单顺序仅导出 {total} 页"+("，包括个人笔记" if personal else ""))
        b["start"].accent = 0xC83D35 if self.live else V.ACCENT
        C.state(b["start"],enabled=bool(ready and (self.live or S.directions(self.layout))),
                caption="结束放映" if self.live else "开始放映")
        b["start"].setToolTip_("结束放映，保留练习和批注" if self.live else S.availability(self.layout))
        C.state(b["prev"],enabled=ready and pos>0)
        C.state(b["next"],enabled=ready and (pos<total-1 or self.can_append()),
                caption="＋ 加一页" if self.can_append() else "下一页")
        b["next"].setToolTip_("添加一张同样纸张的空白页" if self.can_append() else "下一页")
        C.state(b["pages"],enabled=ready,active=bool(order),
                caption=(f"清单 {pos+1}/{total}  ·  第 {d.index+1} 页" if order else
                         ("• " if d.board.strokes else "") + f"总览  ·  {d.index+1} / {len(d)}"))
        count = sum(bool(d.boards[i].strokes) for i in O.sequence(d))
        label = "笔记" if personal else "批注"
        C.state(b["marked"],enabled=ready and count>0,
                caption=f"{label}索引 · {count} 页  ▾" if count else "暂无"+label)
        C.state(b["time"],enabled=ready,caption="暂停计时" if self.clock.running else
                "继续计时" if self.clock.seconds else "开始计时")
        C.state(b["reset"],enabled=ready)
        C.state(b["pace"],enabled=local,active=bool(self.pace.minutes))
        C.state(b["blank"],enabled=bool(self.live),active=self.blank,
                caption="恢复" if self.blank else "暂黑")
        C.state(b["hold"],enabled=bool(self.live and not self.blank),active=self.held is not None,
                caption="回到当前页" if self.held is not None else "定格")
        self.bar.update(d.board)
        if not d.exportable or self.live or self.layout and self.layout["mirrored"]:
            C.state(self.bar.buttons["selText"],enabled=False)
        if not d.exportable:
            C.state(self.bar.buttons["selCopy"],enabled=False)
        C.state(self.bar.buttons["draft"],enabled=bool(local and d.exportable),
                caption="保存" if board or personal else "笔迹")
        self.bar.buttons["draft"].symbol = "square.and.arrow.down" if board or personal else "folder"
        self.bar.buttons["draft"].setToolTip_("请结束放映后再打开或保存笔迹" if self.live else
                                             "保存可编辑个人笔记，不含 PDF 或公开批注" if personal else
                                             "保存可继续编辑的白板文件" if board else
                                             "保存或打开这份 PDF 的可编辑笔迹" if d.exportable else
                                             "此文档仅支持预演和放映")
        if not ready:
            for button in self.bar.buttons.values():
                C.state(button,enabled=False)
        C.state(b["focus"],enabled=ready,active=zoom,caption="回到整页" if zoom else "局部精写")
        b["focus"].setToolTip_("结束局部精写，恢复下一页预览" if zoom else
                               "只在控场屏放大当前页，拖动小图选择书写区域")
        for key in ("smaller","larger"):
            b[key].setHidden_(not zoom)
            C.state(b[key],enabled=ready and zoom and (key=="smaller" or self.focus.level<F.LEVELS[-1]))
        self.thumb.setHidden_(bool(not zoom and not self.cues.active and (personal and self.live or
                              pos==total-1 and not self.can_append())))
        tip = ("当前页的观众预览，定格或暂黑时显示恢复后的内容" if self.cues.active else
               "拖动小图定位，只有控场屏放大" if zoom else b["next"].toolTip())
        self.thumb.setToolTip_(tip)
        self.thumb.setAccessibilityLabel_(tip)
        V.SV.sync(self,ready)
        self.hands.sync()
        self.stage.setAccessibilityLabel_("分步讲解，按顺序拖框盖住答案" if self.cues.active else
                                          f"局部精写，放大 {self.focus.level} 倍" if zoom else
                                          "个人笔记，仅在控场屏书写" if personal else
                                          "当前页，按住并移动来批注")
        self.view.setToolTip_(d.title+"  ·  "+self.status())
        self.thumb.setNeedsDisplay_(True)
        if personal:
            self.reference.setNeedsDisplay_(True)
        self.view.setNeedsDisplay_(True)
        self.redraw()

    @objc.python_method
    def redraw(self):
        self.stage.setNeedsDisplay_(True)
        if self.live and not self.blank and self.held is None:
            self.audience.setNeedsDisplay_(True)

    @objc.python_method
    def position(self, tablet, *, fill=False):
        x,y,w,h = tablet["visible"]
        if fill:
            frame = C.R(x,y,w,h)
        else:
            fw,fh = self.win.frame().size
            frame = C.panel_frame(tablet,min(w,fw),min(h,fh))
        self.win.setFrame_display_(frame,False)
        self.arrange()

    @objc.python_method
    def show(self):
        self.build()
        self.layout = SDK.dp_layout()
        if self.win.isMiniaturized():
            self.win.deminiaturize_(None)
        pair = S.pair(self.layout)
        if not self.live:
            if pair:
                self.position(pair[0])
            else:
                self.win.center()
        self.refresh()
        self.win.makeKeyAndOrderFront_(None)
        A.NSApp.activateIgnoringOtherApps_(True)

    @objc.python_method
    def located(self):
        pair = S.pair(self.live,self.reverse)
        return bool(pair and self.win.isVisible() and self.screen.isVisible()
                    and not self.win.isMiniaturized()
                    and A.NSContainsRect(C.R(*pair[0]["frame"]),self.win.frame())
                    and A.NSEqualRects(C.R(*pair[1]["frame"]),self.screen.frame()))

    @objc.python_method
    def start(self):
        layout = SDK.dp_layout()
        routes = S.directions(layout)
        if self.live or self.job or not routes or self.layout != layout:
            self.layout = layout
            self.refresh()
            return
        choices = [("放映到平板" if rev else "放映到另一屏") for rev,_ in routes]
        lines = [f"「{a['name']}」控场  →  「{b['name']}」放映" for _,(a,b) in routes]
        hint = ("观众只看原稿和公开批注。个人笔记留在控场屏，请勿共享控场屏。"
                if self.deck.personal else "观众屏显示当前页和实时批注，系统通知仍可能显示。")
        if self.public_page().steps.count or self.other and self.other.steps.count:
            hint += "开始时会重新盖住所有讲解框。只在观众屏遮挡，不能用于保密。"
        index = C.alert("选择观众屏", "\n".join(lines) +
                        "\n\n"+hint+"按 Esc 或双击观众屏可结束放映。",
                        [*choices,"取消"])
        if not 0 <= index < len(routes):
            return
        if SDK.dp_layout() != layout or not self.win.isVisible():
            self.hide()
            return
        try:
            self.reverse,(presenter,target) = routes[index]
            self.previous_frame = self.win.frame()
            for deck in (self.public_page(),self.other):
                if deck:
                    deck.steps.rewind()
            self.cues.bind(None)
            self.position(presenter,fill=True)
            self.screen.setFrame_display_(C.R(*target["frame"]),False)
            self.blank = True
            self.live = layout
            self.screen.setAlphaValue_(0.)
            self.audience.setNeedsDisplay_(True)
            self.screen.orderFrontRegardless()
            self.win.makeKeyAndOrderFront_(None)
            if not self.located() or SDK.dp_layout() != layout:
                raise ValueError("未能将两个窗口分别放在指定屏幕，请检查扩展桌面。")
            center = A.NSWorkspace.sharedWorkspace().notificationCenter()
            center.addObserver_selector_name_object_(
                self,"spaceChanged:",A.NSWorkspaceActiveSpaceDidChangeNotification,None)
            self.observing = True
            self.blank = False
            self.note = ""
            if not self.clock.running:
                self.clock.toggle()
            self.refresh()
            self.screen.displayIfNeeded()
            self.screen.setAlphaValue_(1.)
        except Exception:
            self.stop()
            raise

    @objc.python_method
    def stop(self):
        self.hands.stop()
        layout,reverse = self.live,self.reverse
        previous,self.previous_frame = self.previous_frame,None
        self.live = self.held = None
        self.blank = self.reverse = False
        self.clock.pause()
        self.stop_draw()
        # The pre-show frame can be on the audience display. Never move
        # a window containing personal notes back there on exit or unplug.
        if self.deck and self.deck.personal and (layout or not self.is_visible):
            self.switch_notes()
            self.note = ""
            self.refresh()
            if self.is_visible:
                self.win.displayIfNeeded()
        if self.screen:
            self.screen.orderOut_(None)
            self.audience.cache.reset()
            self.audience.setNeedsDisplay_(True)
        if self.observing:
            A.NSWorkspace.sharedWorkspace().notificationCenter().removeObserver_(self)
            self.observing = False
        if previous is not None and layout and self.deck and self.public_page().steps.count:
            # The presenter always sees the answers, even when the last frame
            # on the audience screen had every step covered.
            pair = S.pair(layout,reverse)
            if not pair or not A.NSContainsRect(C.R(*pair[0]["frame"]),previous):
                previous = None
        if (previous is not None and self.win and self.win.isVisible() and layout
                and layout == SDK.dp_layout() and any(A.NSContainsRect(C.R(*s["frame"]),previous)
                                                      for s in layout["screens"])):
            self.win.setFrame_display_(previous,True)
        self.refresh()

    @objc.python_method
    def hide(self):
        if self.review:
            self.review.close()
        if self.atlas:
            self.atlas.close()
        if self.transcribing:
            SDK.ink_text(self,"close")
        if self.win:
            self.focus.reset()
            self.cues.close()
            self.bar.selection.close()
            self.win.orderOut_(None)
            self.cancel_export()
            self.stop()
            self.stage.cache.reset()
            self.thumb.cache.reset()
            self.reference.cache.reset()
        if self.on_hide:
            self.on_hide()

    @objc.python_method
    def toggle(self):
        self.hide() if self.is_visible else self.show()

    @objc.python_method
    def close(self):
        self.hide()
        if self.win:
            self.win.setDelegate_(None)
            for view in (self.win,self.view,self.stage,self.thumb,self.audience,self.reference):
                view.owner = None
            self.screen.close()
            self.win.close()
            self.deck = self.notes = self.other = self.screen = self.win = None
            self.focus = F.Focus()
            self.pace = Pace.Session()
            self.clock.reset()

    @objc.python_method
    def suspend(self, reason):
        if self.win and (self.live or reason in ("display","pause","sleep")):
            self.hide()

    def spaceChanged_(self, notice):
        if self.live:
            self.hide()

    def windowWillClose_(self, notice):
        self.hide()

    def windowWillMiniaturize_(self, notice):
        if self.review:
            self.review.close()
        if self.atlas:
            self.atlas.close()
        self.cancel_export()
        self.stop()

    def windowDidMove_(self, notice):
        if self.hands.active:
            self.hands.stop()
            self.refresh()
        if self.live and not self.located():
            self.hide()

    def windowDidResignKey_(self, notice):
        if self.hands.active:
            self.hands.stop()
            self.stop_draw()
            self.refresh()

    def pollHands_(self,timer):
        self.hands.poll(timer)

    def guideHands_(self,sender):
        self.hands.select(sender)

    def windowDidResize_(self, notice):
        self.stop_draw()
        self.arrange()
        if self.live and not self.located():
            self.hide()
        else:
            self.redraw()

    @objc.python_method
    def tick(self):
        layout = SDK.dp_layout()
        if self.hands.guide:
            self.hands.check()
        if self.layout!=layout and self.hands.active:
            self.hands.stop()
        if self.live and (self.live != layout or not self.located()):
            self.hide()
        elif self.layout != layout:
            self.layout = layout
            self.note = ""
            self.refresh()
        elif self.clock.running:
            self.view.setNeedsDisplayInRect_(C.R(*self.geometry["text"]["timer"]))

    @objc.python_method
    def stop_draw(self):
        self.hands.interrupt()
        self.focus.tracking = False
        self.cues.abort()
        if self.deck:
            self.deck.board.cancel()
        if hasattr(self,"bar"):
            self.bar.selection.abort()
        if self.timer:
            self.timer.invalidate()
            self.timer = None

    @objc.python_method
    def navigate(self,kind,event):
        if self.job or self.atlas or self.review or self.modal or self.transcribing or not self.focus.active or self.hands.guide:
            return
        if kind=="begin":
            if self.live and (self.live!=SDK.dp_layout() or not self.located()):
                self.hide()
                return
            self.stop_draw()
            self.redraw()
        point = self.thumb.convertPoint_fromView_(event.locationInWindow(),None)
        if self.focus.move(kind,tuple(point),self.thumb.paper()) or kind=="end":
            self.thumb.setNeedsDisplay_(True)
            self.stage.setNeedsDisplay_(True)

    @objc.python_method
    def input(self, kind, event):
        if self.job or self.atlas or self.review or self.modal or self.transcribing or self.hands.guide:
            return
        pressure = SDK.pen_pressure(event)
        if self.hands.active and pressure is None:
            return
        if self.cues.active:
            if self.live or kind=="pressure":
                return
            if kind=="begin":
                self.stop_draw()
                self.note = ""
            point = self.stage.convertPoint_fromView_(event.locationInWindow(),None)
            self.cues.pointer(kind,tuple(point),self.stage.paper())
            if kind=="end":
                self.refresh()
            else:
                self.stage.setNeedsDisplay_(True)
            return
        if kind=="pressure":
            if self.deck.board.stationary(pressure):
                self.redraw()
            return
        x,y,w,h = self.stage.paper()
        u,v = self.stage.convertPoint_fromView_(event.locationInWindow(),None)
        if self.focus.active:
            # A drag beyond the visible crop must not draw, erase, or move
            # selections in the part of the paper the presenter can't see.
            if not math.isfinite(u) or not math.isfinite(v):
                self.stop_draw()
                self.redraw()
                return
            canvas = tuple(self.stage.bounds().size)
            safe = F.clamp((u,v),F.intersect((x,y,w,h),canvas))
            if kind=="begin" and safe!=(u,v):
                return
            u,v = safe
        pt = (u-x,v-y)
        now = time.monotonic()
        board = self.deck.board
        if kind == "begin":
            if self.live and (self.live != SDK.dp_layout() or not self.located()):
                self.hide()
                return
            self.note = ""
            self.stop_draw()
        if self.bar.selection.active:
            if kind=="end" and self.live and (self.live!=SDK.dp_layout() or not self.located()):
                self.hide()
                return
            self.bar.selection.pointer(kind,pt,(w,h))
            if kind=="end":
                self.deck.limit_edit_history()
                self.refresh()
            else:
                self.stage.setNeedsDisplay_(True)
            return
        if kind=="begin":
            self.deck.begin(self.bar.pen,(w,h),pt,pressure,now)
        elif kind == "move":
            board.move(pt,pressure,now)
        elif kind == "end":
            if board.tool in I.SHAPES or board.tool == "erase":
                board.move(pt,None,now)
            board.end()
            self.refresh()
        if board.trace and self.timer is None:
            self.timer = A.NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
                1./30,self,"fade:",None,True)
        self.redraw()

    def fade_(self, timer):
        if self.timer == timer:
            if not self.deck.board.age(time.monotonic()):
                timer.invalidate()
                self.timer = None
            self.redraw()

    @objc.python_method
    def go(self, index):
        if (index is not None and not self.job and not self.atlas and not self.review and not self.transcribing
                and self.deck.goto(index)):
            self.stop_draw()
            self.note = ""
            self.refresh()

    def atlasTick_(self,timer):
        if self.atlas:
            self.atlas.tick(timer)

    def atlasAction_(self,sender):
        if self.atlas:
            self.atlas.change(sender)

    @objc.python_method
    def reset_time(self):
        self.pace.sync(self.clock.elapsed(),Pace.scene(self))
        self.pace.next_round()
        self.clock.reset()

    def paceAction_(self,sender):
        if self.review and not self.live:
            self.review.change(sender)

    def pickPage_(self, sender):
        self.go(sender.tag())

    def pickTool_(self, sender):
        self.bar.pick(sender.tag())
        self.refresh()

    @objc.python_method
    def pages(self, marked=False):
        if not marked:
            self.hands.stop()
            self.atlas = Atlas(self)
            return
        menu = A.NSMenu.alloc().initWithTitle_("")
        pages = [i for i in O.sequence(self.deck) if self.deck.boards[i].strokes]
        count = len(pages)
        for n,i in enumerate(pages):
            if count <= 24:
                group = menu
            elif n % 20 == 0:
                title = f"第 {i+1} – {pages[min(count-1,n+19)]+1} 页"
                item = menu.addItemWithTitle_action_keyEquivalent_(title,None,"")
                group = A.NSMenu.alloc().initWithTitle_(title)
                item.setSubmenu_(group)
            steps = len(self.public_page().steps.pages[i].boxes)
            label = f"第 {i+1} 页" + ("  •" if self.deck.boards[i].strokes else "")
            if steps:
                label += f"   ·   {steps} 步"
            item = group.addItemWithTitle_action_keyEquivalent_(label,"pickPage:","")
            item.setTarget_(self)
            item.setTag_(i)
            item.setState_(int(i==self.deck.index))
        menu.popUpMenuPositioningItem_atLocation_inView_(None,C.P(0,0),
                                                       self.controls["marked" if marked else "pages"])

    @objc.python_method
    def key(self, code, repeated):
        if self.modal or self.transcribing:
            return False
        if code==53 and repeated:
            return True
        if self.review:
            if not repeated:
                if code==53:
                    self.review.close()
                elif code in (116,121,123,124):
                    self.review.turn(1 if code in (121,124) else -1)
            return code in (53,49,116,121,123,124)
        if self.atlas:
            if code==53 and not repeated:
                self.atlas.close()
                return True
            if code in (116,121):
                if not repeated:
                    self.atlas.model.turn(1 if code==121 else -1)
                    self.atlas.refresh()
                return True
            return False
        if self.hands.guide:
            if code==53:
                self.hands.dismiss()
                self.refresh()
            return code in (53,49,116,121,123,124)
        if code == 53:
            if self.job:
                self.cancel_export()
            elif self.live:
                self.stop()
            elif self.cues.active:
                self.cues.close()
                self.refresh()
            elif self.bar.selection.active:
                self.bar.selection.close()
                self.refresh()
            elif self.deck.board.tool:
                self.stop_draw()
                self.redraw()
            elif self.focus.active:
                self.focus.reset()
                self.refresh()
            return True
        if code not in (49,116,121,123,124) or self.job:
            return False
        if not repeated:
            if self.live and (self.live != SDK.dp_layout() or not self.located()):
                self.hide()
            elif self.cues.active and code in (49,123,124):
                self.stop_draw()
                self.change_step("stepPrev" if code==123 else "stepNext")
                self.refresh()
            else:
                self.go(O.neighbor(self.deck,-1 if code in (116,123) else 1))
        return True

    def performAction_(self, sender):
        if (self.modal or self.transcribing or self.atlas or self.review or self.hands.guide
                or not sender.isEnabled() or sender.isHidden()):
            return
        key = str(sender.identifier())
        if self.job:
            if key == "save":
                self.cancel_export()
            return
        if self.live and (self.live != SDK.dp_layout() or not self.located()):
            self.hide()
            return
        self.stop_draw()
        self.note = ""
        if key=="selText":
            self.deck.board.notice = SDK.ink_text(self)
            self.refresh()
            return
        self.modal = True
        try:
            if key=="hands":
                self.hands.open()
            elif key in V.SV.ACTIONS:
                self.step_action(key,sender)
            elif key in ("focus","larger","smaller"):
                self.focus.change(key)
            elif key=="notes":
                self.switch_notes()
            elif key=="board":
                self.switch_board()
            elif key=="demo" and self.deck.whiteboard:
                self.paper_menu(sender)
            elif key=="open" and self.deck.personal and not self.live:
                self.open_notes()
            elif key=="open" and self.deck.whiteboard and not self.live:
                self.board_files(sender)
            elif key in ("open","demo") and not self.live:
                self.open_doc(key == "demo")
            elif key == "save" and not self.live:
                self.export()
            elif key == "draft" and not self.live and self.deck.exportable:
                if self.deck.personal:
                    self.save_notes()
                elif self.deck.whiteboard:
                    self.save_board()
                else:
                    self.draft()
            elif key == "start":
                self.hands.stop()
                self.stop() if self.live else self.start()
            elif key == "blank" and self.live:
                self.blank = not self.blank
                self.audience.setNeedsDisplay_(True)
            elif key == "hold" and self.live and not self.blank:
                self.held = D.HeldPage(self.public_page()) if self.held is None else None
                self.audience.setNeedsDisplay_(True)
            elif key=="next" and self.can_append():
                self.deck.insert()
            elif key in ("prev","next"):
                self.go(O.neighbor(self.deck,-1 if key=="prev" else 1))
            elif key in ("pages","marked"):
                self.pages(key=="marked")
            elif key == "time":
                self.clock.toggle()
            elif key == "reset":
                self.reset_time()
            elif key=="pace" and not self.live:
                self.hands.stop()
                self.clock.pause()
                self.pace.sync(self.clock.elapsed(),Pace.scene(self))
                self.review = PaceUI.Review(self)
            else:
                self.bar.perform(sender,self.deck.board,self.stage.paper()[2:])
                if key in ("selShrink","selGrow"):
                    self.deck.limit_edit_history()
        except Exception as exc:
            if self.live:
                self.stop()
            C.alert("未能完成操作", str(exc) if isinstance(exc,ValueError) else
                    "请检查文档和文件权限。本次的批注仍保留。")
        finally:
            self.modal = False
            self.refresh()

    @objc.python_method
    def change_step(self,key):
        if self.deck.personal or not self.cues.active or self.job:
            return
        page = self.deck.steps.pages[self.deck.index]
        if page is not self.cues.page:
            self.cues.bind(page)
            return
        self.cues.message = ""
        self.cues.selected = None
        page.advance({"stepNext":1,"stepPrev":-1,"stepReset":-Steps.MAX_STEPS}[key])

    @objc.python_method
    def step_action(self,key,sender):
        if self.deck.personal or self.focus.active or self.job:
            return
        if key=="steps":
            self.bar.selection.close()
            if self.cues.active:
                self.cues.close()
            else:
                self.cues.active = True
                self.cues.bind(self.deck.steps.pages[self.deck.index])
            return
        if not self.cues.active:
            return
        if key in ("stepNext","stepPrev","stepReset"):
            self.change_step(key)
        elif not self.live:
            if key=="stepFile" and self.deck.exportable:
                if self.deck.whiteboard:
                    self.save_board()
                else:
                    self.step_files(sender)
            else:
                self.cues.command(key)

    @objc.python_method
    def save_steps(self):
        d = self.deck
        if self.live or self.job or d.personal or d.whiteboard or not d.exportable:
            return False
        path = Paint.save_location(d.title[:44]+" · 讲解步骤."+Steps.EXT,Steps.EXT,
                 "只保存每页的讲解框、顺序和原稿校验值。再次打开时需要同一份 PDF，批注请另存为笔迹。")
        if not path:
            return False
        d.steps.save(d,path)
        self.note = f"已保存 {d.steps.count} 个讲解框"
        return True

    @objc.python_method
    def step_files(self,sender):
        d = self.deck
        if self.live or self.job or d.personal or d.whiteboard or not d.exportable:
            return
        menu = [("保存讲解步骤…","save",True,False),("打开讲解步骤…","open",True,False)]
        if d.path==D.DEMO.resolve():
            menu += [None,("载入沿海练习 · 8 步","practice",True,False)]
        choice = self.board_menu(sender,menu)
        if choice=="save":
            self.save_steps()
            return
        if choice=="practice" and d.path==D.DEMO.resolve():
            replacement = Steps.practice()
        elif choice=="open":
            panel = A.NSOpenPanel.openPanel()
            panel.setAllowedFileTypes_([Steps.EXT])
            panel.setAllowsMultipleSelection_(False)
            panel.setCanChooseDirectories_(False)
            panel.setMessage_("打开与原稿配对的 .mdpsteps 文件，最多 256 KB。")
            if panel.runModal()!=A.NSModalResponseOK or not panel.URL() or not panel.URL().isFileURL():
                return
            replacement = Steps.Plan.load(d,str(panel.URL().path()))
        else:
            return
        if d.steps.dirty:
            reply = C.alert("替换未保存的讲解框？","将替换整份 PDF 的讲解框。批注和个人笔记保持不变。",
                            ("先保存…","放弃并替换","取消"))
            if reply==0:
                self.save_steps()
            if reply!=1:
                return
        if d is not self.deck or self.live or self.job:
            return
        d.steps = replacement
        d.goto(next((i for i in O.sequence(d) if replacement.pages[i].boxes),d.index))
        self.cues.bind(d.steps.pages[d.index])
        self.note = f"已载入 {replacement.count} 个讲解框"


    @objc.python_method
    def switch_notes(self):
        if self.deck.whiteboard or not self.deck.exportable:
            return
        self.stop_draw()
        self.bar.selection.close()
        self.cues.close()
        self.focus.reset()
        if self.deck.personal:
            self.deck = self.deck.source
        else:
            if self.notes is None or self.notes.source is not self.deck:
                self.notes = Notes.Notes(self.deck)
            self.deck = self.notes
        for page in (self.reference,self.stage,self.thumb):
            page.cache.reset()

    @objc.python_method
    def save_notes(self):
        book = self.notes
        if not book or self.live or self.job:
            return False
        title = book.source.title[:44]+" · 个人笔记."+Notes.EXT
        path = Paint.save_location(title,Notes.EXT,
                  "保存可编辑的个人笔记，不含原稿正文或公开批注。再次打开时需要同一份 PDF。")
        if not path:
            return False
        book.save(path)
        self.note = "已保存个人笔记 · 保留原 PDF 以便重开"
        return True

    @objc.python_method
    def open_notes(self):
        if not self.deck.personal or self.live or self.job:
            return
        panel = A.NSOpenPanel.openPanel()
        panel.setAllowedFileTypes_([Notes.EXT])
        panel.setAllowsMultipleSelection_(False)
        panel.setCanChooseDirectories_(False)
        panel.setMessage_("打开为当前 PDF 保存的 .mdpnotes 个人笔记，最大 8 MB。")
        if (panel.runModal()!=A.NSModalResponseOK or not panel.URL() or
                not panel.URL().isFileURL()):
            return
        replacement = Notes.Notes.load(self.deck.source,str(panel.URL().path()))
        if self.deck.dirty:
            choice = C.alert("换成文件中的个人笔记？","当前个人笔记尚未保存。公开批注保持原样。",
                             ("先保存…","放弃并打开","取消"))
            if choice==0:
                self.save_notes()
            if choice!=1:
                return
        self.stop_draw()
        self.bar.selection.close()
        self.deck = self.notes = replacement
        self.stage.cache.reset()
        self.thumb.cache.reset()
        self.note = "已打开个人笔记 · 与原稿同页"

    @objc.python_method
    def switch_board(self):
        if self.deck.personal:
            return
        self.stop_draw()
        self.cues.close()
        self.deck,self.other = self.other or N.Notebook(),self.deck
        self.thumb.cache.reset()
        self.stage.cache.reset()
        # HeldPage, blackout, the presenter's timer and both page numbers
        # survive a switch. The audience never receives the control window.
        if not self.deck.whiteboard and not self.deck.exportable:
            self.note = "含表单、签名或受限制 · 无法导出"

    def boardItem_(self,sender):
        self.board_choice = int(sender.tag())

    @objc.python_method
    def board_menu(self,sender,items):
        layout = self.live
        menu = A.NSMenu.alloc().initWithTitle_("讲解白板")
        menu.setAutoenablesItems_(False)
        self.board_choice = None
        for i,item in enumerate(items):
            if item is None:
                menu.addItem_(A.NSMenuItem.separatorItem())
                continue
            title,key,enabled,active = item
            button = menu.addItemWithTitle_action_keyEquivalent_(title,"boardItem:","")
            button.setTag_(i)
            button.setTarget_(self)
            button.setEnabled_(bool(enabled))
            button.setState_(int(active))
        menu.popUpMenuPositioningItem_atLocation_inView_(None,C.P(0,0),sender)
        choice,self.board_choice = self.board_choice,None
        if layout and (layout!=self.live or layout!=SDK.dp_layout() or not self.located()):
            self.hide()
            return None
        if choice is not None and 0<=choice<len(items) and items[choice] and items[choice][2]:
            return items[choice][1]
        return None

    @objc.python_method
    def paper_menu(self,sender):
        d = self.deck
        if d.order:
            return
        add = len(d)<N.LIMIT
        blank = not (d.board.strokes or d.board.past or d.board.future or d.steps.pages[d.index].boxes)
        items = [("在此页后加一页","add",add,False),("复制当前页","copy",add,False),None]
        items += [(label,"paper"+key,True,d.sheet.paper==key) for key,label in N.PAPERS.items()]
        items += [None]
        if not blank:
            items.append(("在新页上调整画幅",None,False,False))
        items += [(label,"size"+key,blank,d.sheet.shape==key) for key,label in N.FORMATS.items()]
        if not self.live:
            items += [None,("向前移动一页","earlier",d.index>0,False),
                      ("向后移动一页","later",d.index<len(d)-1,False),
                      ("移除当前页…","delete",len(d)>1,False)]
        choice = self.board_menu(sender,items)
        if not choice:
            return
        if choice in ("add","copy"):
            d.insert(duplicate=choice=="copy")
        elif choice.startswith("paper"):
            d.style(paper=choice[-1])
        elif choice.startswith("size"):
            d.style(shape=choice[-1])
        elif not self.live and choice in ("earlier","later"):
            d.reorder(-1 if choice=="earlier" else 1)
        elif not self.live and choice=="delete" and C.alert(
                f"移除白板第 {d.index+1} 页？","该页的笔迹、讲解框和撤回记录都会移除，此操作无法撤回。",
                ("取消","移除"))==1:
            d.remove()

    @objc.python_method
    def save_board(self):
        path = Paint.save_location(self.deck.title[:54]+"."+N.EXT,N.EXT,
                                   "连同讲解框一起保存。再次打开需双屏演示 0.5 或更新版本。" if self.deck.steps.count
                                   else "保存白板纸张和可编辑的笔迹。仅包含白板页，PDF 课件保持独立。")
        if not path:
            return False
        self.deck.save(path)
        self.note = f"已保存 {len(self.deck)} 页可编辑白板"
        return True

    @objc.python_method
    def board_files(self,sender):
        choice = self.board_menu(sender,[("新建白板","new",True,False),
                                         ("打开白板…","open",True,False),
                                         ("保存可编辑白板…","save",True,False)])
        if choice=="save":
            self.save_board()
            return
        if choice=="open":
            panel = A.NSOpenPanel.openPanel()
            panel.setAllowedFileTypes_([N.EXT])
            panel.setAllowsMultipleSelection_(False)
            panel.setCanChooseDirectories_(False)
            panel.setMessage_("打开本地可编辑白板，最多 100 页、8 MB。")
            if panel.runModal()!=A.NSModalResponseOK or not panel.URL() or not panel.URL().isFileURL():
                return
            incoming = N.Notebook.load(str(panel.URL().path()))
        elif choice=="new":
            incoming = N.Notebook()
        else:
            return
        if self.deck.dirty:
            reply = C.alert("保留当前白板？","切换会丢弃当前未保存的白板内容。PDF 及其批注不受影响。",
                            ("先保存…","放弃并切换","取消"))
            if reply==0:
                self.save_board()
            if reply!=1:
                return
        self.deck = incoming
        self.stage.cache.reset()
        self.thumb.cache.reset()
        self.note = "已打开白板 · 可继续编辑" if choice=="open" else ""

    @objc.python_method
    def open_doc(self, demo):
        if self.deck.personal or self.live or self.job:
            return
        path = D.DEMO
        if not demo:
            panel = A.NSOpenPanel.openPanel()
            panel.setAllowedFileTypes_(["pdf"])
            panel.setAllowsMultipleSelection_(False)
            panel.setCanChooseDirectories_(False)
            panel.setMessage_("打开本地 PDF，最多 500 页、96 MB。")
            if (panel.runModal() != A.NSModalResponseOK or not panel.URL()
                    or not panel.URL().isFileURL()):
                return
            path = str(panel.URL().path())
        if self.notes and self.notes.dirty:
            choice = C.alert("当前 PDF 还有未保存的个人笔记","更换原稿会清除与它配对的个人笔记。",
                             ("先保存笔记…","放弃并继续","取消"))
            if choice==0:
                self.save_notes()
            if choice!=1:
                return
        if self.deck.steps.dirty:
            choice = C.alert("保留当前讲解步骤？","更换原稿后，未保存的讲解框和顺序会丢失。",
                             ("先保存步骤…","放弃并继续","取消") if self.deck.exportable else
                             ("取消","放弃并继续"))
            if choice==0 and self.deck.exportable:
                self.save_steps()
            if choice!=1:
                return
        if self.deck.dirty:
            body = ("可以先导出当前副本。" if self.deck.exportable else "此文档无法导出。")
            answer = C.alert("保存当前批注？","更换文档后不能回到这次批注。" + body,
                             ("先导出…","放弃并打开","取消") if self.deck.exportable else
                             ("取消","放弃并打开"))
            if answer == 0 and self.deck.exportable:
                self.export()
            if answer != 1:
                return
        deck = D.Deck(path)
        self.stop_draw()
        self.cues.close()
        self.clock.pause()
        self.clock.reset()
        self.pace = Pace.Session()
        self.stage.cache.reset()
        self.thumb.cache.reset()
        self.reference.cache.reset()
        self.notes = None
        self.deck = deck
        if not deck.exportable:
            self.note = "含表单、签名或受限制 · 无法导出"

    @objc.python_method
    def draft(self):
        d = self.deck
        result = T.draft_file(d.surface,d.boards,
                              protect=lambda path:D._target(path,d,"."+T.Draft.EXT))
        if result:
            if result is not d.boards:
                d.boards = result
                d.goto(next((i for i in O.sequence(d) if result[i].strokes),d.index))
                self.stage.cache.reset()
                self.thumb.cache.reset()
                self.note = "笔迹已打开 · 可继续修改"
            else:
                self.note = "已保存可编辑笔迹 · 不含 PDF 正文"
            d.saved = d.snapshot()

    @objc.python_method
    def export(self):
        if self.job or self.live or not self.deck.exportable:
            return
        personal = self.deck.personal
        practice = False
        covered = bool(self.public_page().steps.count)
        if covered and not personal:
            choice = C.alert("导出哪一种 PDF？",
                "「练习版」把所有讲解框替换为编号留白，逐页生成图片。"
                "「完整版」显示所有答案和公开批注。两种都不含个人笔记，请在分享前检查各页。",
                ("练习版…","完整版（含答案）…","取消"))
            if choice not in (0,1):
                return
            practice = choice==0
        if practice:
            title = self.deck.title[:48]+" · 练习版.pdf"
        elif personal:
            title = self.deck.source.title[:44]+" · 个人对照笔记.pdf"
        elif covered:
            title = self.deck.title[:48]+" · 完整版（含答案）.pdf"
        else:
            title = self.deck.title[:54]+(".pdf" if self.deck.whiteboard else " · 批注.pdf")
        order = self.public_page().order
        prefix = f"按清单仅导出 {len(order)} 页。" if order else ""
        if order:
            title = "清单 · "+title
        path = Paint.save_location(title,"pdf",prefix+(
             "讲解框内改为编号留白。图像版不能选择文字，框外的公开批注仍可见。请先检查各页。" if practice else
             "含个人笔记、公开批注和所有答案。只分享练习时请回到原稿导出练习版。" if personal and covered else
             "包含个人笔记、原稿和公开批注。请妥善保管。只分享课件时请回到原稿导出副本。" if personal else
             "完整版会显示所有答案和公开批注，不含私人笔记或讲解框。请另存为新文件。" if covered else
             "导出白板页和笔迹。若要继续编辑，请另存为白板文件。" if self.deck.whiteboard else
             "仅导出静态页面和已完成的笔迹，链接、原有交互批注和表单不保留。请另存为新文件。"))
        if not path:
            return
        output = Worksheet(self.deck) if practice else Notes.Handout(self.deck) if personal else self.deck
        self.job = D.Export(output,path,order=order or None)
        try:
            self.writer = A.NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
                .02,self,"writePage:",None,True)
            if not self.writer:
                raise RuntimeError("无法开始导出")
        except Exception:
            self.cancel_export()
            raise

    @objc.python_method
    def cancel_export(self):
        if self.writer:
            self.writer.invalidate()
            self.writer = None
        if self.job:
            job,self.job = self.job,None
            job.cancel()
            self.note = "已取消导出 · 批注仍保留"
            self.refresh()

    def writePage_(self, timer):
        if not self.job or self.writer != timer:
            return
        try:
            if not self.job.step():
                self.view.setNeedsDisplay_(True)
                return
            total = len(self.job.order)
            self.note = ("已导出练习版 · 分享前请先检查各页" if isinstance(self.job.deck,Worksheet) else
                         "对照 PDF 含个人笔记 · 编辑版请另存" if self.deck.personal else
                         f"已导出 {total} 页 · 可编辑白板未保存"
                         if self.deck.whiteboard and self.deck.dirty else
                         f"已导出 {total} 页 · 原稿已保留")
        except Exception as exc:
            self.note = "导出失败 · 批注仍保留"
            C.alert("导出失败",str(exc) if isinstance(exc,ValueError) else
                    "请检查文件权限和可用空间。尚未替换目标文件。")
        finally:
            if self.job and self.job.ctx is None:
                self.writer.invalidate()
                self.writer = self.job = None
                self.refresh()


def create(on_hide=None, log=None):
    if not hasattr(SDK,"dp_layout"):
        raise RuntimeError("请先打开配套的 Mipad DP Touch 预览版。")
    return MDPTouchStage.alloc().init().configure(log,on_hide)
