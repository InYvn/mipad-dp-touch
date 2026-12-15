"""Opt-in DP-in check. Reuse the host's tick, even across a disconnect."""
import platform
import time
from types import SimpleNamespace

import AppKit as A
import objc

import dptouch_display as DP
import dptouch_link as L
import dptouch_link_views as V


def copy_report(text,pasteboard=None):
    if not text:
        return False
    item = A.NSPasteboardItem.alloc().init()
    if not item.setString_forType_(text,A.NSPasteboardTypeString):
        return False
    if pasteboard is None:
        pasteboard = A.NSPasteboard.generalPasteboard()
    pasteboard.prepareForNewContentsWithOptions_(A.NSPasteboardContentsCurrentHostOnly)
    return bool(pasteboard.writeObjects_([item]))


def sample(app,infos,st):
    return L.capture(infos,st,app.cfg,app.enabled,app.icon_check_ready())


class MDPLinkPanel(A.NSObject):
    @objc.python_method
    def configure(self,app,version):
        self.app,self.version = app,version
        self.timeline = None
        self.comparison = None
        self.report_text = self.report_time = self.note = ""
        self.observing = False
        self.win,self.view,self.buttons,self.scroll,self.editor = V.make_panel(self)
        return self

    @objc.python_method
    def show(self):
        if self.app._quitting:
            return
        self.app.win._focus_left = 0
        if self.timeline is None:
            self.restart()
            self.win.center()
        if not self.observing:
            nc = A.NSWorkspace.sharedWorkspace().notificationCenter()
            for name in (A.NSWorkspaceWillSleepNotification,A.NSWorkspaceScreensDidSleepNotification,
                         A.NSWorkspaceSessionDidResignActiveNotification):
                nc.addObserver_selector_name_object_(self,"linkPaused:",name,None)
            self.observing = True
        self.win.makeKeyAndOrderFront_(None)

    @objc.python_method
    def restart(self):
        try:
            infos = DP.input_displays()
        except Exception:
            infos = ()
        self.timeline = L.Timeline(time.monotonic(),sample(self.app,infos,self.app.engine.status()))
        self.back()

    @objc.python_method
    def update(self,infos,st,now):
        run = self.timeline
        if run and not run.ended and run.observe(now,sample(self.app,infos,st)):
            if not self.report_text:
                self.refresh()

    @objc.python_method
    def back(self):
        self.comparison = None
        self.report_text = self.report_time = self.note = ""
        self.editor.setString_("")
        self.scroll.setHidden_(True)
        self.refresh()

    @objc.python_method
    def preview(self):
        self.report_text = self.timeline.report(self.version,platform.mac_ver()[0])
        self.report_time = L.stamp(self.timeline.elapsed)
        self.editor.setString_(self.report_text)
        self.scroll.setHidden_(False)
        self.editor.scrollRangeToVisible_((0,0))
        self.refresh()

    @objc.python_method
    def refresh(self):
        run = self.timeline
        summary = bool(self.report_text)
        self.warn_lock = bool(self.app.cfg.get("lock_on_disconnect") and self.app.enabled)
        b = self.buttons
        for key,button in b.items():
            button.setHidden_(key!="apply" and (summary!=(key=="back")))
        b["apply"].update_label("复制到本机" if summary else "完成",True)
        if summary:
            b["back"].update_label("返回回放",True)
            description = self.report_text if self.comparison else "检查摘要"
            self.view.setAccessibilityHelp_(description+" "+self.note)
            b["apply"].setAccessibilityHelp_(description)
        else:
            b["prev"].update_label("上一处",run.step(-1) is not None)
            b["next"].update_label("下一处",run.step(1) is not None)
            b["live"].update_label("回到末次" if run.ended else "回到当前",run.cursor is not None)
            b["pause"].update_label("已结束采样" if run.ended else "结束采样",not run.ended)
            b["restart"].update_label("重新采样",True)
            b["restart"].setToolTip_("清除本轮记录，从当前连接状态重新开始")
            b["keyboard"].update_label("去图标键自检…",True)
            b["keyboard"].setToolTip_("打开悬浮键盘设置，需手动开始自检。可自检不代表键盘已连接。")
            b["summary"].update_label("查看摘要…",True)
            b["compare"].update_label("与最新对照…" if run.cursor is not None else "首尾对照…",
                                      run.selected.frame is not None and run.points[-1].frame is not None and
                                      (run.selected.t if run.cursor is not None else 0)<run.elapsed)
            b["compare"].setToolTip_("点按时间轴选择起点，再与最新读数对照。采样空档不能作为对照。")
            b["apply"].setAccessibilityHelp_("")
            title,detail,dest = V.recommendation(run)
            b["route"].setHidden_(not dest)
            b["route"].update_label("打开"+V.DESTINATIONS.get(dest,"")+"…",bool(dest))
            self.view.setAccessibilityElement_(False)
            cur = run.selected
            info = "，".join(cur.frame.labels()) if cur.frame else "采样空档"
            self.view.setAccessibilityHelp_("。".join((L.stamp(cur.t),title,info,detail,run.losses())))
            b["live"].setAccessibilityHelp_(self.view.accessibilityHelp())
        self.view.setNeedsDisplay_(True)

    @objc.python_method
    def destination(self,key):
        if key in V.DESTINATIONS:
            self.app.win.onNav_(SimpleNamespace(key=key))
            self.app.win.show()

    def linkAction_(self,sender):
        key = str(sender.identifier())
        if not self.timeline or sender.isHidden() or not sender.isEnabled():
            return
        run = self.timeline
        if key=="prev" or key=="next":
            index = run.step(-1 if key=="prev" else 1)
            if index is not None:
                run.cursor = index
        elif key=="live":
            run.cursor = None
        elif key=="pause":
            run.ended = True
        elif key=="restart":
            return self.restart()
        elif key=="route":
            return self.destination(V.recommendation(run)[2])
        elif key=="keyboard":
            return self.destination("keyboard")
        elif key=="summary":
            return self.preview()
        elif key=="compare":
            self.comparison = run.comparison()
            if self.comparison:
                self.report_text = self.comparison.report()
        elif key=="back":
            return self.back()
        elif key=="apply":
            if not self.report_text:
                return self.stop()
            try:
                copied = copy_report(self.report_text)
            except Exception:
                copied = False
            self.note = "已复制到本机剪贴板" if copied else "复制失败，请在上方选择所需文字。"
        self.refresh()

    def linkPaused_(self,notification):
        self.stop()

    def windowWillClose_(self,notification):
        self.stop()

    @objc.python_method
    def stop(self):
        self.timeline = None
        self.comparison = None
        self.report_text = self.report_time = self.note = ""
        self.editor.setString_("")
        self.scroll.setHidden_(True)
        self.view.setAccessibilityHelp_("")
        self.view.has_drag = False
        self.buttons["live"].setAccessibilityHelp_("")
        self.buttons["apply"].setAccessibilityHelp_("")
        if self.observing:
            A.NSWorkspace.sharedWorkspace().notificationCenter().removeObserver_(self)
            self.observing = False
        self.win.orderOut_(None)
        self.view.setNeedsDisplay_(True)


def open_panel(app,version):
    panel = getattr(app,"_link_panel",None)
    if panel is None:
        app._link_panel = panel = MDPLinkPanel.alloc().init().configure(app,version)
    panel.show()


def close(app):
    panel = getattr(app,"_link_panel",None)
    if panel:
        panel.stop()


def tick(app,infos,st):
    panel = getattr(app,"_link_panel",None)
    if panel and panel.timeline:
        try:
            if app._quitting or not panel.win.isVisible():
                panel.stop()
            else:
                panel.update(infos,st,time.monotonic())
        except Exception:
            # A reporting problem must never hold up input, layout or audio.
            panel.stop()
