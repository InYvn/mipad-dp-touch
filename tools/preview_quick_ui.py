#!/usr/bin/env python3
"""Off-screen workbench navigation, native button dispatch and menu tests."""
import argparse
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from selftest_settings_studio import A,D,DP,Host,W
from preview_extensions_ui import click,render
import dptouch_quick_ui as UI
import dptouch_quick as Q


def verify_menu():
    # Route callbacks are intercepted even when the simulated menu is selected.
    host = SimpleNamespace(cfg={},win=object(),_menu_open=False)
    def add_item(parent,title,action,tag=0):
        it = A.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title,action,"")
        it.setTag_(tag)
        parent.addItem_(it)
        return it
    host._sub = lambda m,t:D.DPApp._sub(host,m,t)
    host._mk = add_item
    menu = A.NSMenu.alloc().initWithTitle_("Test")
    UI.add_menu(host,menu)
    with patch.object(UI,"launch") as launch:
        assert all(it.isHidden() for it in host.mi_quick)
        host.cfg["dp_quick"] = ["audio","desk","pad"]
        UI.sync_menu(host)
        assert host.mi_quick[1].title()=="平板摆放…"
        UI.menu_pin(host,host.mi_quick[2])
        launch.assert_called_once_with(host.win,"pad",menu=True)
        launch.reset_mock()
        host._menu_open = True
        host.cfg["dp_quick"] = ["pad"]
        UI.sync_menu(host)
        UI.menu_pin(host,host.mi_quick[0])
        UI.menu_pin(host,host.mi_quick[2])
        launch.assert_not_called()
        host._menu_open = False
        UI.sync_menu(host)
        assert host.mi_quick[1].isHidden()
        UI.menu_pin(host,host.mi_quick[0])
        launch.assert_called_once_with(host.win,"pad",menu=True)
    assert D.save_cfg(dict(D.DEFAULTS,dp_quick=[False,{},'desk','desk','unknown','pen','audio','screen']))
    assert D.load_cfg()["dp_quick"]==["desk","pen","audio"]


def check(out):
    app = Host()
    app._quick_screen = "extended"
    app._plug_busy = app._quitting = False
    app.remember_quick = lambda values:D.DPApp.remember_quick(app,values)
    panels = dict(link="ConnectionCheck",test="InputCheck",desk="DisplayPlacement",
                  pressure="PressureGuide",pad="Digitizer",picture="PictureCheck")
    for method in (*panels.values(),"PluginToggle","PluginInstall"):
        setattr(app,"act"+method+"_",Mock())
    installed = {}
    def previous(pid):
        version, digest, _ = UI.PLUG.LEGACY_INSTALLS[pid]
        return dict(id=pid, version=version, sha256=digest, source="preview")
    with patch.object(DP,"displays",lambda:app.screens), \
            patch.object(DP,"current",lambda did:app._disp_modes[1]), \
            patch.object(UI.PLUG,"installed",lambda pid="touchkeys",**kw:installed.get(pid)), \
            patch.object(D,"save_cfg",return_value=True) as save:
        win = app.win = W.SettingsWindow.alloc().initWithApp_appName_version_(
            app,"Mipad DP Touch",D.APP_VERSION)
        win.show = show = Mock(return_value=True)
        win.toast = toast = Mock()
        win._last_st = app.st
        win._disp_wh = (1704,1136)
        win._relayout(animate=False)
        def tap(key):
            b = win.c[key]
            assert not b.isHidden(),key
            click(b)
        def search(q):
            field = win.c["quick_search"]
            field.setStringValue_(q)
            click(field)
        def screenshot(name):
            view = win.win.contentView()
            problems = W.check_layout(view)
            assert not problems, (name,problems)
            render(view,out,"dp-quick-"+name)
            assert not app.log_errors,app.log_errors
        try:
            tap("wb_quick")
            for name,group in Q.SECTIONS.items():
                tap("quick_"+name)
                win._refresh(app.st,True)
                for n in range(0,len(group),3):
                    if n:
                        tap("quick_later")
                    for i,key in enumerate(group[n:n+3]):
                        b = win.c["quick_open%d"%i]
                        assert b.data[1]==key and b.accessibilityLabel()
                        assert win.c["quick_pin%d"%i].action()
                    screenshot(name+("-"+str(n//3+1) if n else ""))
            tap("quick_saved")
            screenshot("empty")
            search("xyzzy")
            assert not win.c["quick_empty"].isHidden()
            screenshot("none")
            search("屏")
            assert win.c["quick_later"].isEnabled()
            tap("quick_later")
            assert win._quick_page==1
            screenshot("query")
            tap("quick_earlier")
            search("Ｆ６")
            assert not win.c["quick_search"].recentsAutosaveName()
            assert not win.c["quick_search"].maximumRecents()
            assert win.c["quick_open0"].data[1]=="keyboard"
            stale = win.c["quick_pin0"]
            tap("quick_open0")
            assert win.page=="keyboard" and not win._quick_text
            UI.pin(win,stale)
            save.assert_not_called()
            for key,spec in Q.TOOLS.items():
                if spec.page:
                    UI.launch(win,key,menu=True)
                    assert win.page==spec.page
                    if spec.section is not None:
                        assert win.c["display_sections"].selectedSegment()==spec.section
            for key in ("audio","mirror","screen"):
                UI.launch(win,key,menu=True)
                assert win.c["display_sections"].selectedSegment()==Q.TOOLS[key].section
            UI.begin(win,"desk")
            for key,method in panels.items():
                tap("quick_"+Q.group_for(key))
                tap("quick_open%d"%Q.SECTIONS[Q.group_for(key)].index(key))
                getattr(app,"act"+method+"_").assert_called_once_with(None)
            app._digitizer_ui = SimpleNamespace(routing=True)
            UI.launch(win,"pad",menu=True)
            app.actDigitizer_.assert_called_once_with(None)
            app._digitizer_ui = None
            tap("quick_teach")
            assert win.c["quick_open0"].data[5].caption=="安装插件…"
            tap("quick_open0")
            app.actPluginInstall_.assert_called_once_with("touchstage")
            installed["touchstage"] = previous("touchstage")
            tap("quick_open0")
            toast.assert_called()
            app.actPluginToggle_.assert_not_called()
            tap("quick_open0")
            app.actPluginToggle_.assert_called_once_with("touchstage")
            app._plug_ctls["touchstage"] = SimpleNamespace(is_visible=True)
            tap("quick_open0")
            assert not win.c["quick_open0"].isEnabled()
            app.actPluginToggle_.assert_called_once_with("touchstage")
            app._plug_ctls = {}
            installed["touchstage"]["version"] = "0.0.1"
            UI.refresh(win)
            assert win.c["quick_open0"].data[5].verb=="extensions"
            tap("quick_open0")
            assert win.page=="plugins"
            installed.clear()
            UI.begin(win,"draw")
            assert not win.c["quick_later"].isHidden()
            tap("quick_later")
            assert win.c["quick_open0"].data[1]=="touchmeasure"
            assert win.c["quick_open1"].isHidden()
            tap("quick_earlier")
            save.return_value = False
            tap("quick_pin1")
            assert not UI.pins(app)
            save.return_value = True
            tap("quick_pin1")
            tap("quick_teach")
            tap("quick_pin0")
            tap("quick_check")
            tap("quick_pin0")
            tap("quick_pin2")
            assert UI.pins(app)==("pad","touchstage","link")
            assert save.call_args.args[0]["dp_quick"]==list(UI.pins(app))
            tap("quick_saved")
            screenshot("saved")
            tap("quick_back")
            screenshot("pins")
            tap("wb_shortcut1")
            assert win._quick_section=="teach"
            app.actPluginInstall_.assert_called_once_with("touchstage")
            tap("quick_saved")
            tap("quick_pin1")
            assert UI.pins(app)==("pad","link")
            assert win.c["quick_open1"].data[1]=="link"
            tap("quick_back")
            tap("wb_shortcut1")
            assert app.actConnectionCheck_.call_count==2
            tap("wb_quick")
            win.onNav_(SimpleNamespace(key="tab:device"))
            assert "wb_quick" in win.c
            UI.begin(win,"compare")
            for pid in Q.PLUGINS:
                installed[pid] = previous(pid)
            app._quick_screen = "absent"
            app.enabled = False
            UI.refresh(win)
            assert win.c["quick_open0"].data[5].caption=="在 Mac 试用"
            A.NSApp.setAppearance_(A.NSAppearance.appearanceNamed_(A.NSAppearanceNameDarkAqua))
            win._relayout(animate=False)
            screenshot("dark")
            assert not win.win.isVisible() and show.called
        finally:
            win.win.orderOut_(None)


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out",type=Path)
    args = parser.parse_args()
    A.NSApplication.sharedApplication()
    A.NSApp.setActivationPolicy_(A.NSApplicationActivationPolicyProhibited)
    A.NSApp.setAppearance_(A.NSAppearance.appearanceNamed_(A.NSAppearanceNameAqua))
    verify_menu()
    check(args.out)
    print(f"PASS: {len(Q.TOOLS)} routes, {len(Q.GROUPS)} groups, live and offline status, "
          "search, local pins, stale clicks, menu and settings")
