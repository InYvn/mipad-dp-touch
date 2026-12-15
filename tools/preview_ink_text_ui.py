#!/usr/bin/env python3
"""Hidden TouchInk / TouchStage panels. Synthetic strokes only. No Vision or clipboard calls."""
from pathlib import Path
from types import SimpleNamespace
import argparse
import tempfile
import threading
from unittest.mock import Mock, patch

from preview_extensions_ui import A, SDK, LAYOUT, plugin, click, render, validate_buttons
from probe_ink_text import marks, HELLO, DIGITS, XIAOMI
import dptouch_ink_text as T
import dptouch_ink_text_ui as UI


class Job:
    error = ""
    result = None
    cancelled = False

    def __init__(self,data,key):
        assert data[:4]==b"INK1"
        self.key = key
        self.done = threading.Event()

    def start(self):
        self.started = True

    def cancel(self):
        self.cancelled = True
        self.done.set()


def complete(panel,*,error="",empty=False):
    job = panel.worker
    assert job.started and not job.cancelled
    job.error = error
    job.result = T.Result(() if empty else (
        (T.Fragment((.055,.667,.439,.238),("小米","小来","水米")),),
        (T.Fragment((.082,.362,.867,.233),("HELLO","HELL0")),),
        (T.Fragment((.058,.061,.841,.226),("12345","1234S")),)))
    job.done.set()
    panel.poll_(panel.timer)
    assert panel.worker is None


def edit(panel,value):
    panel.editor.setString_(value)
    panel.textDidChange_(None)


def review(panel,owner,host,out,suffix):
    assert host._ink_text_ui is panel and not panel.win.isVisible()
    b = panel.buttons
    assert owner.transcribing and not b["apply"].isEnabled() and panel.worker.key=="zh"
    old = panel.worker
    click(b["retry"])
    assert old.cancelled and not panel.worker
    panel.poll_(panel.timer)
    panel.language.selectItemAtIndex_(1)
    click(b["retry"])
    assert panel.worker.key=="tw"
    complete(panel,error="本次尝试失败")
    assert panel.warning and panel.message=="本次尝试失败"
    panel.language.selectItemAtIndex_(0)
    click(b["retry"])
    complete(panel,empty=True)
    assert panel.warning and not panel.result.parts
    click(b["retry"])
    complete(panel)
    assert panel.sample.skipped==1 and panel.sample.strokes==24
    assert panel.editor.string()=="小米\nHELLO\n12345"
    assert b["apply"].isEnabled() and b["next"].isEnabled() and not b["back"].isEnabled()
    assert not b["restore"].isEnabled() and not b["2"].isHidden()
    assert not panel.win.isVisible()
    validate_buttons(b,panel.view)
    render(panel.view,out,"touchink-text"+suffix)
    assert not panel.omitted
    hidden = panel.result
    panel.result = T.Result(hidden.lines[:1]+hidden.lines[-1:])
    panel.omitted = panel.result.outside(panel.sample)
    assert len(panel.omitted)==len(HELLO)
    panel.replace("橙点附近可能漏字，请对照补全或重试。")
    render(panel.view,out,"touchink-gap"+suffix)
    panel.result,panel.omitted = hidden,()
    panel.replace("内容已更新")
    click(b["1"])
    assert str(panel.editor.string()).startswith("小来")
    click(b["0"])
    click(b["next"])
    click(b["back"])
    assert panel.index==0
    hit = UI.project(panel.image,panel.result.parts[2])
    panel.hit(A.NSMakePoint(A.NSMidX(hit),A.NSMidY(hit)))
    assert panel.index==2 and not b["next"].isEnabled() and b["2"].isHidden()
    edit(panel,"人工校正")
    assert not b["0"].isEnabled() and b["restore"].isEnabled()
    click(b["restore"])
    assert panel.warning and panel.editor.string()=="人工校正"
    click(b["restore"])
    assert panel.editor.string()=="小米\nHELLO\n12345"
    click(b["thick"])
    edit(panel,"校正内容")
    click(b["retry"])
    assert panel.warning and panel.worker is None
    click(b["retry"])
    assert panel.worker
    complete(panel,error="选择的语言不可用")
    assert panel.editor.string()=="校正内容"
    edit(panel,"x"*(T.MAX_TEXT+1))
    assert not b["apply"].isEnabled()
    edit(panel,"答复\nHELLO")
    real = UI.publish
    board = Mock()
    with patch.object(UI,"publish",side_effect=lambda value:real(value,pasteboard=board)):
        panel.editor.setSelectedRange_(A.NSMakeRange(0,2))
        panel.editor.copy_(None)
        item = board.writeObjects_.call_args.args[0][0]
        assert str(item.stringForType_(A.NSPasteboardTypeString))=="答复"
        board.writeObjects_.return_value = False
        click(b["apply"])
        assert panel.warning and panel.copied is None
        board.writeObjects_.return_value = True
        click(b["apply"])
        assert panel.copied=="答复\nHELLO" and not panel.warning
        board.prepareForNewContentsWithOptions_.assert_called_with(A.NSPasteboardContentsCurrentHostOnly)
        item = board.writeObjects_.call_args.args[0][0]
        assert str(item.stringForType_(A.NSPasteboardTypeString))=="答复\nHELLO"
    edit(panel,"未保存")
    click(b["close"])
    assert owner.transcribing and panel.warning
    timer,editor = panel.timer,panel.editor
    click(b["close"])
    assert not owner.transcribing and not host._ink_text_ui and not timer.isValid()
    assert not panel.result and not panel.sample and editor.string()==""
    panel.poll_(timer)


def run_plugin(pid,base,out,suffix):
    mod = plugin(pid,base)
    ctl = mod.create()
    host = SimpleNamespace(_plug_ctls={pid:ctl})
    stage = pid=="touchstage"
    ctl.build()
    try:
        ctl.layout = LAYOUT
        board = ctl.deck.board if stage else ctl.board
        rows,(w,h) = marks(XIAOMI,HELLO,DIGITS)
        size = ctl.stage.paper()[2:] if stage else ctl.size
        r = .86*min(size[0]/w,size[1]/h)
        def rescale(points):
            return tuple((.045+x*w*r/size[0],.04+y*h*r/size[1],p) for x,y,p in points)
        ink = tuple(mod.I.Stroke("pen",0,.003,rescale(m.points)) for m in rows)
        line = mod.I.Stroke("marker",1,.007,((.1,.08,.2),(.8,.53,.8)))
        buttons = ctl.bar.buttons
        board.strokes = (line,)
        ctl.refresh()
        click(buttons["select"])
        click(buttons["selAll"])
        assert not buttons["selText"].isEnabled()
        board.strokes = ink+(line,)
        ctl.refresh()
        click(buttons["selAll"])
        assert buttons["selText"].isEnabled()
        ctl.layout = dict(LAYOUT,mirrored=True)
        ctl.refresh()
        assert not buttons["selText"].isEnabled()
        ctl.layout = LAYOUT
        ctl.refresh()
        if stage:
            ctl.live = LAYOUT
            ctl.refresh()
            assert not buttons["selText"].isEnabled()
            ctl.live = None
            ctl.refresh()
            assert UI.source(host,ctl) is None
            view = ctl.view
        else:
            view = ctl.strip
        validate_buttons(buttons,view)
        assert UI.request(host,None,"open")
        assert not ctl.is_visible
        def fake_visible(self):
            return True
        with (patch.object(type(ctl),"is_visible",property(fake_visible)),
              patch.object(SDK._PLUG,"host",return_value=host),
              patch.object(ctl,"_located",return_value=True,create=True),
              patch.object(T,"Worker",Job),patch.object(UI,"present") as show):
            assert UI.source(host,ctl)
            click(buttons["selText"])
            show.assert_called_once()
            panel = host._ink_text_ui
            assert panel and not panel.win.isVisible()
            before = board.strokes
            click(buttons["selDelete"])
            assert before is board.strokes
            review(panel,ctl,host,out,("Stage" if stage else "")+suffix)
            click(buttons["selText"])
            panel = host._ink_text_ui
            timer,job = panel.timer,panel.worker
            ctl.bar.selection.close()
            panel.poll_(timer)
            assert job.cancelled and host._ink_text_ui is None and not ctl.transcribing
            assert not timer.isValid()
            ctl.refresh()
            click(buttons["select"])
            click(buttons["selAll"])
            mini = UI.MDPInkTextController.alloc().init().build(host,ctl,UI.source(host,ctl),
                                                                (0,0,566,498))
            validate_buttons(mini.buttons,mini.view)
            assert A.NSContainsRect(mini.view.bounds(),mini.scroll.frame())
            mini.begin()
            complete(mini)
            render(mini.view,out,"touchink-compact"+suffix)
            mini.dispose()
            click(buttons["selText"])
            panel = host._ink_text_ui
            other = SimpleNamespace()
            UI.request(host,other,"close")
            assert not panel.closing
            ctl.hide()
            assert panel.closing and not ctl.transcribing
    finally:
        ctl.close()
    print("PASS",pid,suffix)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out",type=Path)
    args = parser.parse_args()
    app = A.NSApplication.sharedApplication()
    app.setActivationPolicy_(A.NSApplicationActivationPolicyProhibited)
    with tempfile.TemporaryDirectory() as base,patch.object(SDK,"dp_layout",return_value=LAYOUT):
        for title,style in (("Light",A.NSAppearanceNameAqua),("Dark",A.NSAppearanceNameDarkAqua)):
            app.setAppearance_(A.NSAppearance.appearanceNamed_(style))
            for pid in ("touchink","touchstage"):
                run_plugin(pid,base,args.out,title)


if __name__=="__main__":
    main()
