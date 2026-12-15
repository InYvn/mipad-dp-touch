"""Opt-in, foreground-only pressure lesson on the verified tablet screen."""
import math
import time

import AppKit as A
import objc

import dptouch_input_check as C
import dptouch_plugin_screens as Screens
import dptouch_pressure as P
import dptouch_pressure_views as V
import dptouch_pro_pen as PP
from dptouch_check_ui import input_blocker
from dptouch_sdk import pen_pressure


def binding(app,win):
    reason = input_blocker(app)
    if reason:
        return None,reason
    if getattr(getattr(app,"_input_check_ui",None),"area",None) is not None:
        return None,"请先结束触控检查。"
    if app.cfg.get("pro_pen") is not True:
        return None,"请先启用专业笔模式，再打开笔感向导。"
    screen = C.screen(Screens.current(app))
    if not screen:
        return None,"请连接已识别的小米平板，使用扩展桌面。"
    if any(a<b for a,b in zip(screen.size,win.frame().size)):
        return None,"平板可用空间不足，请先调整显示档位。"
    source = app.engine.input_check_source(screen)
    if not source or source.screen!=screen or source.blocker(C.PEN):
        return None,"请确认已接入一支专业笔，且笔尖指向小米平板。"
    return source,""


def _located(win,source):
    if not (A.NSApp.isActive() and win.isVisible() and win.isKeyWindow()):
        return False
    screen = win.screen()
    return bool(screen and int(screen.deviceDescription()["NSScreenNumber"])==source.screen.tablet
                and A.NSEqualRects(screen.frame(),V.R(*source.screen.frame))
                and A.NSEqualRects(screen.visibleFrame(),V.R(*source.screen.visible))
                and A.NSContainsRect(screen.visibleFrame(),win.frame()))


class MDPPressurePanel(A.NSObject):
    @objc.python_method
    def configure(self,app):
        self.app = app
        self.lesson = self.source = self.expected = None
        self.observing = self.applied = False
        self.win,self.view,self.buttons = V.make_panel(self)
        return self

    @objc.python_method
    def prepare(self,source,reason="",example=0):
        if self.lesson:
            self.lesson.discard()
        self.expected = PP.PenFeel.from_config(self.app.cfg)
        self.reason,self.source,self.applied = reason,source,False
        self.lesson = P.Lesson(self.expected,None if source else V.EXAMPLES[example][1])
        self.started = time.monotonic()
        self.refresh()

    @objc.python_method
    def show(self):
        if self.app._quitting:
            return
        owner = getattr(self.app,"win",None)
        if owner:
            owner._focus_left = 0
        source,reason = binding(self.app,self.win)
        self.prepare(source,reason)
        if not self.observing:
            nc = A.NSWorkspace.sharedWorkspace().notificationCenter()
            for name in (A.NSWorkspaceWillSleepNotification,A.NSWorkspaceScreensDidSleepNotification,
                         A.NSWorkspaceSessionDidResignActiveNotification,
                         A.NSWorkspaceActiveSpaceDidChangeNotification):
                nc.addObserver_selector_name_object_(self,"pressurePaused:",name,None)
            self.observing = True
        if source:
            x,y,w,h = source.screen.visible
            width,height = self.win.frame().size
            self.win.setFrameOrigin_((round(x+(w-width)/2),round(y+(h-height)/2)))
        else:
            self.win.center()
        self.win.makeKeyAndOrderFront_(None)
        A.NSApp.activateIgnoringOtherApps_(True)

    @objc.python_method
    def refresh(self):
        lesson,b = self.lesson,self.buttons
        if not lesson:
            return
        idle = lesson.stroke is None
        for i,name in enumerate(P.LEVELS):
            if lesson.example:
                label,levels = V.EXAMPLES[i]
                b[str(i)].update_label(label,True,lesson.example.levels==levels)
            else:
                chosen = lesson.stage==i
                enabled = idle and not self.applied and (not i or lesson.values[i-1] is not None)
                label = f"{i+1}   {name}" if lesson.values[i] is None else f"{name}   {lesson.values[i]/10:g}%"
                b[str(i)].update_label(label,enabled,chosen)
        b["close"].update_label("完成" if self.applied else "关闭",True)
        b["restart"].setHidden_(bool(lesson.example or self.applied))
        b["restart"].update_label("重新开始",idle and not lesson.example and not self.applied)
        if lesson.example:
            self.note = "轻写、日常、稍重，分别对应约 20%、50% 和 80% 的输出。"
            b["apply"].update_label("重查设备",True)
        elif self.applied:
            self.note = "当前窗口关闭前可恢复原曲线和原来的软硬设置。"
            b["apply"].update_label("恢复原笔感",True)
        else:
            self.note = ("应用后软硬微调归零，保留稳笔强度。可在本窗口恢复原笔感。" if lesson.reviewing
                         else "只接收此窗口内的专业笔。切换窗口或超过 3 分钟会结束试写。")
            b["apply"].update_label("应用到专业笔",bool(idle and lesson.reviewing and lesson.response))
        self.view.setToolTip_(lesson.hint or self.note)
        if lesson.reviewing:
            values = "、".join(f"{name} {level/10:g}%" for name,level in zip(P.LEVELS,lesson.values))
            description = f"{values}，建议分别对应约 20%、50%、80% 出墨。"
        else:
            description = f"请在试写区从左往右划线。{V.PROMPTS[lesson.stage][1]}"
        self.view.setAccessibilityHelp_(description+(lesson.hint or self.note))
        self.view.setNeedsDisplay_(True)

    @objc.python_method
    def remaining(self):
        return max(0,math.ceil(self.started+P.TIME_LIMIT-time.monotonic()))

    @objc.python_method
    def valid(self):
        if not self.source or not self.lesson or self.lesson.example:
            return False
        try:
            return (time.monotonic()-self.started<P.TIME_LIMIT and _located(self.win,self.source)
                    and PP.PenFeel.from_config(self.app.cfg)==self.expected
                    and binding(self.app,self.win)[0]==self.source)
        except Exception:
            return False

    @objc.python_method
    def read_event(self,kind,event):
        lesson = self.lesson
        if not lesson or not self.source or lesson.example or self.applied:
            return
        if kind!="down" and lesson.stroke is None:
            return
        if kind in ("down","up") and not self.valid():
            self.stop()
            return
        point = self.view.convertPoint_fromView_(event.locationInWindow(),None)
        output = pen_pressure(event)
        if not A.NSPointInRect(point,V.TRACK) or output is None:
            if lesson.stroke or kind=="down":
                lesson.stroke = None
                lesson.hint = ("请用平板专业笔在试写区内划线。" if output is None
                               else "请保持在下方试写区内，从左向右划一笔。")
                self.refresh()
            return
        x = min(1.,max(0.,(point.x-V.LEFT)/(V.RIGHT-V.LEFT)))
        if kind=="down":
            lesson.start(x,output)
        elif kind=="up":
            lesson.finish()
        else:
            lesson.feed(x,output)
            self.view.setNeedsDisplayInRect_(V.TRACK)
            return
        self.refresh()

    @objc.python_method
    def commit(self):
        lesson = self.lesson
        if (not lesson or lesson.example or not lesson.reviewing or
                lesson.stroke or not lesson.response):
            return
        if not self.valid():
            self.stop()
            return
        proposed = (lesson.original if self.applied else
                    PP.PenFeel(0,lesson.original.steady,lesson.response))
        saved = self.app.apply_pen_profile(self.source,self.expected,proposed)
        if saved is None:
            lesson.hint = "未更改设置。请先抬笔，并确认专业笔连接正常。"
        else:
            self.expected,self.applied = proposed,not self.applied
            lesson.hint = ("已应用个人笔感。" if self.applied else "已恢复原笔感。")
            if not saved:
                lesson.hint += "当前已生效，但未能保存到磁盘。"
        self.refresh()

    def guideAction_(self,sender):
        if not self.lesson or not sender.isEnabled():
            return
        key = str(sender.identifier())
        if key=="close":
            self.stop()
        elif self.lesson.example:
            if key=="apply":
                self.show()
            elif key in ("0","1","2"):
                self.prepare(None,self.reason,int(key))
        elif not self.valid():
            self.stop()
        elif key=="apply":
            self.commit()
        elif not self.applied and not self.lesson.stroke:
            if key=="restart":
                self.prepare(self.source)
            elif key in ("0","1","2"):
                self.lesson.choose(int(key))
                self.refresh()

    def windowDidResignKey_(self,notification):
        self.stop()

    def windowWillClose_(self,notification):
        self.stop()

    def pressurePaused_(self,notification):
        self.stop()

    @objc.python_method
    def stop(self):
        if self.lesson:
            self.lesson.discard()
        else:
            return
        self.lesson = self.source = self.expected = None
        self.reason = self.note = ""
        self.applied = False
        if self.observing:
            A.NSWorkspace.sharedWorkspace().notificationCenter().removeObserver_(self)
            self.observing = False
        self.win.orderOut_(None)
        # Clear transient values from the controls and their accessibility state.
        for i,label in enumerate(P.LEVELS):
            self.buttons[str(i)].update_label(label,False)
        self.view.setToolTip_("")
        self.view.setAccessibilityHelp_("")
        self.view.setNeedsDisplay_(True)


def open_panel(app):
    panel = getattr(app,"_pressure_ui",None)
    if panel is None:
        app._pressure_ui = panel = MDPPressurePanel.alloc().init().configure(app)
    panel.show()


def close(app):
    panel = getattr(app,"_pressure_ui",None)
    if panel:
        panel.stop()


def tick(app):
    panel = getattr(app,"_pressure_ui",None)
    if panel and panel.source:
        if not panel.valid():
            panel.stop()
        elif panel.remaining()<=30:
            panel.view.setNeedsDisplayInRect_(V.R(0,V.H-60,V.W,60))
