#!/usr/bin/env python3
"""Draft, cancel, offline save, reconnect and apply to simulated windows only."""
import argparse
import tempfile
from pathlib import Path
from unittest.mock import patch,Mock

from preview_extensions_ui import A,SDK,LAYOUT,plugin,render,validate_buttons,click


def run(root,out,style):
    m = plugin("touchport",root)
    ctl = m.create()
    V = m.Studio
    apps = [m.W.App(990+i,121.+i,name,"org.example.app%d"%i)
            for i,name in enumerate(("预览","备忘录","日历","浏览器"))]
    windows = {}
    for i,app in enumerate(apps):
        win = Mock(app=app)
        win.minimized.return_value = False
        win.read.return_value = (32+i*40,118,730,472)
        def write(key,val,target=win):
            prev = target.read.return_value
            target.read.return_value = prev[:2]+val if key=="size" else val+prev[2:]
        win.write.side_effect = write
        windows[app] = win

    def check(name):
        ed = ctl.editor
        assert ed is not None,ctl.message
        assert ed.view==ctl.win.contentView()
        validate_buttons(ed.controls,ed.view)
        for s in ed.areas.values():
            assert A.NSContainsRect(ed.view.bounds(),A.NSMakeRect(*s.card))
            assert A.NSContainsRect(A.NSMakeRect(*s.card),A.NSMakeRect(*s.frame))
        render(ed.view,out,"studio"+name+style)
        return ed,ed.controls

    def drag(before,after):
        view = ctl.editor.view
        for method,pt in ((view.mouseDown_,before),(view.mouseDragged_,after),(view.mouseUp_,after)):
            event = Mock()
            event.locationInWindow.return_value = view.convertPoint_toView_(A.NSMakePoint(*pt),None)
            method(event)

    def assign(ctrl,n):
        click(ctrl["slot%d"%n])
        pick.return_value = (apps[n].bundle,apps[n].name)
        click(ctrl["assign"])

    def finish():
        for _ in range(36):
            ctl.advance_(ctl.timer)
        assert not ctl.task and not ctl.timer,ctl.message

    with tempfile.TemporaryDirectory(dir=root) as data, \
            patch.object(SDK,"data_dir",return_value=data), \
            patch.object(SDK,"dp_layout",return_value=None) as layout, \
            patch.object(m.W,"front",return_value=None), \
            patch.object(m.W,"choices",return_value=apps) as choices, \
            patch.object(m.W,"Window",side_effect=windows.__getitem__) as bind, \
            patch.object(ctl.desk,"menu") as pick, \
            patch.object(m.WV,"_prompt",return_value="阅读和写作"), \
            patch.object(m.C,"alert",return_value=0) as alert, \
            patch.object(V,"size",return_value=V.PREFERRED) as size:
        try:
            ctl.build()
            b = ctl.controls
            click(b["workspace"])
            validate_buttons(b,ctl.view)
            assert b["design"].isEnabled() and not b["apply"].isEnabled()
            click(b["design"])
            ed,c = check("Empty")
            assert not ed.model.connected and not c["done"].isEnabled()
            choices.assert_not_called()
            bind.assert_not_called()
            click(c["rotate"])
            assert ed.model.areas["tablet"][3]>ed.model.areas["tablet"][2]
            click(c["tile"])
            check("Portrait")
            for i in range(3):
                assign(c,i)
            assert c["done"].isEnabled() and choices.call_count==3
            click(c["rotate"])
            click(c["tile"])
            click(c["insert"])
            assert not c["done"].isEnabled() and len(ed.model.tiles)==4
            assign(c,3)
            click(c["tile"])
            assert ctl.unsaved
            m0 = ed.model.tiles
            d = next(x for x,_ in V.division(ed.model,ed.areas) if x.axis==0)
            origin = ed.areas[d.side].point(d.center)
            drag(origin,origin)
            assert ed.model.tiles[1].rect[2]==1132
            click(c["undo"])
            assert ed.model.tiles==m0
            drag(origin,(origin[0]+51,origin[1]))
            m1 = ed.model.tiles
            assert m0!=m1
            assert m1[1].rect[2]>m0[1].rect[2]
            click(c["undo"])
            assert ed.model.tiles==m0
            click(c["redo"])
            assert ed.model.tiles==m1
            check("Four")
            click(c["slot2"])
            grip = V.handle(ed.areas["tablet"].rect(m1[2].rect))
            point = grip[0]+grip[2]/2,grip[1]+grip[3]/2
            drag(point,(point[0]-33,point[1]+16))
            assert ed.model.tiles[2].rect[2]<m1[2].rect[2]
            assert ed.model.tiles[2].rect[3]<m1[2].rect[3]
            click(c["undo"])
            card = ed.areas["tablet"].rect(m1[2].rect)
            middle = card[0]+card[2]/2,card[1]+card[3]/2
            drag(middle,(0,2))
            assert ed.model.tiles==m1
            drag(middle,ed.areas["mac"].point((700,500)))
            assert ed.model.tiles[2].side=="mac"
            click(c["columns"])
            check("Spread")
            click(c["undo"])
            click(c["undo"])
            pick.return_value = 0
            click(c["swap"])
            assert ed.model.tiles[0].app[0]==apps[2].bundle
            click(c["undo"])
            assert ed.model.tiles==m1
            click(c["cancel"])
            assert alert.called and ctl.editor is ed
            alert.return_value = 1
            click(c["done"])
            assert not ctl.editor and ctl.view==ctl.win.contentView()
            assert not b["apply"].isEnabled() and b["save"].isEnabled()
            assert ctl.desk.plan.members[2].bundle==apps[2].bundle
            assert not ctl.desk.plan.tiled
            click(b["save"])
            assert not ctl.unsaved and ctl.desk.name=="阅读和写作"
            assert ctl.desk.sample and not ctl.desk.preview and not b["apply"].isEnabled()
            render(ctl.view,out,"studioOffline"+style)
            bind.assert_not_called()
            old = ctl.desk.plan
            size.return_value = V.MINIMUM
            click(b["design"])
            ed,c = check("Small")
            assert not ed.model.dirty
            click(c["remove"])
            layout.return_value = LAYOUT
            ctl.tick()
            assert ed.stale
            click(c["cancel"])
            assert ctl.desk.plan==old and not ctl.editor
            assert b["apply"].isEnabled()
            bind.assert_not_called()
            render(ctl.view,out,"studioWorkspace"+style)
            size.return_value = V.PREFERRED
            click(b["design"])
            ed,c = check("Connected")
            assert ed.model.connected and c["rotate"].isHidden()
            assert not ed.model.dirty and ed.model.result()==old
            click(c["done"])
            ctl.design_(c["done"])
            assert not ctl.editor and ctl.desk.plan==old
            bind.assert_not_called()
            validate_buttons(b,ctl.view)
            expected = ctl.desk.preview
            before = [w.read() for w in windows.values()]
            click(b["apply"])
            finish()
            assert [w.read() for w in windows.values()]==[frame for _,frame in expected],ctl.message
            click(b["undo"])
            finish()
            assert before==[w.read() for w in windows.values()]
            click(b["design"])
            assert ctl.editor
            ctl.suspend("display")
            assert not ctl.is_visible
        finally:
            ctl.close()
    print("PASS",style,"· studio surface, linked resizing, portrait, saved layout, mock reconnect/apply/restore")


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--out",type=Path)
    folder = p.parse_args().out
    app = A.NSApplication.sharedApplication()
    app.setActivationPolicy_(A.NSApplicationActivationPolicyProhibited)
    with tempfile.TemporaryDirectory() as root:
        for style,mode in (("Light",A.NSAppearanceNameAqua),("Dark",A.NSAppearanceNameDarkAqua)):
            app.setAppearance_(A.NSAppearance.appearanceNamed_(mode))
            run(root,folder,style)
