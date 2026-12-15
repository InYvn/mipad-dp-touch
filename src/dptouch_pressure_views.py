"""Window-local AppKit practice strip and before/after pressure illustration."""
import math
import AppKit as A
import objc

import dptouch_pressure as P
from dptouch_surface_ui import R,_box,_text,_color,action


W,H = 646,510
LEFT,RIGHT = 55,W-55
TRACK = R(22,87,W-44,86)
BLUE,TEAL,GREY = 0x2770E0,0x0B9489,0x8697B2
EXAMPLES = (("习惯轻写",(98,255,535)),("力度集中",(351,445,572)),("习惯重写",(382,695,873)))
PROMPTS = (("轻写","像写铅笔草稿，轻轻划过。"),
           ("日常力度","用平时写字的力度，不必刻意加重。"),
           ("稍重","比平时稍重一些即可，不需要用力按压。"))


def _path(points,tone,width):
    path = A.NSBezierPath.bezierPath()
    for i,p in enumerate(points):
        (path.lineToPoint_ if i else path.moveToPoint_)(p)
    path.setLineWidth_(width)
    path.setLineCapStyle_(A.NSRoundLineCapStyle)
    path.setLineJoinStyle_(A.NSRoundLineJoinStyle)
    tone.setStroke()
    path.stroke()


def _dot(x,y,r,tone):
    tone.setFill()
    A.NSBezierPath.bezierPathWithOvalInRect_(R(x-r,y-r,2*r,2*r)).fill()


def _curve(lesson):
    x,y,w,h = 43,219,164,115
    dim = A.NSColor.secondaryLabelColor()
    _box(R(22,188,206,174),13,_color(GREY,.065),_color(GREY,.16))
    for k in range(5):
        _path(((x,y+h*k/4),(x+w,y+h*k/4)),_color(GREY,.23),1.)
        _path(((x+w*k/4,y),(x+w*k/4,y+h)),_color(GREY,.23),1.)
    _text("出墨",R(x-1,y+h+3,136,19),11,fg=dim)
    _text("用力",R(x+w-85,y-24,85,20),11,fg=dim,align="right")
    _text("0",R(x-1,y-24,24,20),11,fg=dim)
    for curve,tone,size in ((lesson.original,GREY,2.25),(lesson.response,BLUE,2.8)):
        if curve:
            _path(((x+w*i/96,y+curve.curve(i/96)*h) for i in range(97)),_color(tone),size)
    for i,level in enumerate(lesson.values):
        if level is not None:
            _dot(x+level/1000*w,y+P.TARGETS[i]*h,6,_color(BLUE,.20))
            _dot(x+level/1000*w,y+P.TARGETS[i]*h,3.6,_color(BLUE))


def _wave(x,y,w,pattern,curve,tone):
    ribbon = []
    for i,p in enumerate(pattern):
        t = i/(len(pattern)-1)
        mid = y+math.sin(t*math.pi*3.5)*14+math.sin(t*math.pi*7)*3
        radius = .65+curve.curve(p)*10
        ribbon.append((x+w*t,mid,radius))
    path = A.NSBezierPath.bezierPath()
    for i,(px,py,r) in enumerate(ribbon):
        (path.lineToPoint_ if i else path.moveToPoint_)((px,py+r))
    for px,py,r in reversed(ribbon):
        path.lineToPoint_((px,py-r))
    path.closePath()
    _color(tone).setFill()
    path.fill()


def _compare(lesson):
    dim = A.NSColor.secondaryLabelColor()
    _box(R(241,188,W-263,174),13,_color(GREY,.065),_color(GREY,.16))
    if lesson.reviewing:
        _path(((258,275),(W-39,275)),_color(GREY,.24),1)
        for i,(label,tone,curve) in enumerate((("原笔感",GREY,lesson.original),
                                                ("建议笔感",BLUE,lesson.response))):
            y = 321-87*i
            _dot(264,y,4.5,_color(tone))
            _text(label,R(276,y-13,66,25),13,bold=True)
            _wave(347,y,249,lesson.pattern,curve,tone)
    else:
        _text("三笔取样",R(262,322,160,24),14,bold=True)
        _text("自然力度",R(366,322,98,24),11.5,fg=dim,align="right")
        _text("目标出墨",R(479,322,113,24),11.5,fg=dim,align="right")
        for i,level in enumerate(lesson.values):
            y = 300-i*42
            tone = BLUE if i==lesson.stage else TEAL
            _text(P.LEVELS[i],R(262,y-13,65,25),13,bold=i==lesson.stage)
            _box(R(321,y-3,90,6),3,_color(GREY,.2))
            if level:
                _box(R(321,y-3,max(4,90*level/1000),6),3,_color(tone,.88))
            _text(f"{level/10:g}%" if level else "—",R(411,y-13,54,25),12,align="right")
            _text(f"{round(P.TARGETS[i]*100)}%",R(495,y-13,97,25),13,bold=True,align="right")


def _track(lesson,disabled,reason):
    dim = A.NSColor.secondaryLabelColor()
    if disabled:
        _box(TRACK,14,_color(TEAL if not lesson.example else GREY,.09))
        title = "离线示例只用于对比，没有采集或写入笔感。" if lesson.example else "已应用个人曲线，稳笔强度保持不变。"
        _text(title,R(31,130,W-62,28),14,bold=True,align="center")
        _text(reason or "关闭窗口后仍可在「笔感与试写」调整软硬或恢复默认值。",R(30,100,W-60,26),
              12.5,fg=dim,align="center")
        return
    _box(TRACK,14,_color(BLUE,.045),_color(BLUE,.30))
    y = 130
    for x in range(LEFT+18,RIGHT-10,10):
        _dot(x,y,1.3,_color(GREY,.44))
    for x in (LEFT,RIGHT):
        _dot(x,y,15,_color(BLUE,.12))
        _dot(x,y,6,_color(BLUE,.75))
    if lesson.stroke:
        for i,p in enumerate(lesson.stroke.bins):
            if p:
                h = 4+p*51
                _box(R(LEFT+(i+.5)/P.SAMPLES*(RIGHT-LEFT)-3,y-h/2,6,h),3,_color(BLUE,.8))
    else:
        _text("起笔",R(35,92,40,21),11,fg=dim,align="center")
        _text("抬笔",R(RIGHT-20,92,40,21),11,fg=dim,align="center")
        _text("在这里由轻到重试写，对比两条曲线" if lesson.reviewing else "保持相近力度，从左向右划一笔",
              R(84,137,W-168,26),12.5,fg=dim,align="center")


class MDPPressureView(A.NSView):
    def mouseDown_(self,event):
        self.window().delegate().read_event("down",event)

    def mouseDragged_(self,event):
        self.window().delegate().read_event("drag",event)

    def tabletPoint_(self,event):
        self.window().delegate().read_event("pressure",event)

    def mouseUp_(self,event):
        self.window().delegate().read_event("up",event)

    def drawRect_(self,dirty):
        A.NSColor.windowBackgroundColor().setFill()
        A.NSRectFill(self.bounds())
        panel = self.window().delegate()
        if not panel or not panel.lesson:
            return
        lesson = panel.lesson
        dim = A.NSColor.secondaryLabelColor()
        if lesson.reviewing:
            title = "对比两种笔感" if not panel.applied else "已换用新笔感"
            if lesson.example:
                caption = "选择一种书写习惯，看看同样的力度怎样改变线条粗细。"
            else:
                caption = "同一组力度分别出墨。点击任一档可以重写。" if not panel.applied else "两条示意线使用相同的力度，关闭前可以恢复原笔感。"
        else:
            title,caption = PROMPTS[lesson.stage]
            title = f"第 {lesson.stage+1} 笔 · {title}"
        _text(title,R(22,H-50,365,35),20,bold=True)
        _text(caption,R(22,H-79,W-44,26),13,fg=dim)
        badge = "离线示例" if lesson.example else "已应用" if panel.applied else "平板专业笔"
        hue = TEAL if panel.applied else BLUE
        if not lesson.example and panel.remaining()<=30:
            badge,hue = f"{panel.remaining()} 秒后关闭",0xBC6817
        _box(R(W-125,H-45,103,25),9,_color(hue,.12))
        _text(badge,R(W-125,H-45,103,25),12,bold=True,align="center")
        _curve(lesson)
        _compare(lesson)
        _track(lesson,lesson.example or panel.applied,panel.reason)
        note = lesson.hint or panel.note
        _text(note,R(23,53,W-46,24),12.5,fg=dim if not lesson.hint else None)
        _text("仅保存三档力度，不保存笔迹" if not lesson.example else "示例不会用于专业笔",
              R(23,13,W-374,33),11.5,fg=dim)


class MDPPressureWindow(A.NSPanel):
    def canBecomeKeyWindow(self):
        return True

    def cancelOperation_(self,sender):
        if self.delegate():
            self.delegate().stop()


def make_panel(owner):
    flags = A.NSWindowStyleMaskTitled|A.NSWindowStyleMaskClosable
    win = MDPPressureWindow.alloc().initWithContentRect_styleMask_backing_defer_(
        R(0,0,W,H),flags,A.NSBackingStoreBuffered,False)
    win.setTitle_("笔感向导")
    win.setReleasedWhenClosed_(False)
    win.setHidesOnDeactivate_(False)
    win.setFloatingPanel_(True)
    win.setDelegate_(owner)
    view = MDPPressureView.alloc().initWithFrame_(R(0,0,W,H))
    win.setContentView_(view)
    controls = {str(i):action(view,owner,R(22+i*203,376,196,40),str(i),"guideAction:")
                for i in range(3)}
    for key,x,w in (("restart",W-341,96),("close",W-239,82),("apply",W-151,129)):
        controls[key] = action(view,owner,R(x,12,w,35),key,"guideAction:")
    return win,view,controls
