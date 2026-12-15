"""A connection timeline drawn entirely from sanitized snapshots."""
import AppKit as A
import objc

import dptouch_link as L
from dptouch_surface_ui import R,_color,_text,_box,action


W,H = 764,548
LEFT,RIGHT = 124,W-156
TRACK_BOTTOM,TRACK_TOP = 287,422
BLUE,TEAL,AMBER,GREY = 0x3477DA,0x169485,0xD88A31,0x8C98AA
HUES = {"on":TEAL,"check":AMBER,"unknown":GREY}
DESTINATIONS = {"display":"显示器","touch":"手指触控","gestures":"触控笔",
                "permissions":"权限","runtime":"诊断","keyboard":"悬浮键盘","general":"通用"}


def scale(timeline):
    return min(L.LIMIT,max(20,20*(int((timeline.elapsed-.001)//20)+1)))


def position(timeline,seconds):
    return LEFT+(RIGHT-LEFT)*seconds/scale(timeline)


def _stripe(x,y,width,height,hue,alpha=1):
    _color(hue,alpha).setFill()
    A.NSRectFillUsingOperation(R(x,y,width,height),A.NSCompositingOperationSourceOver)


def _draw_plot(run,dim):
    _box(R(20,250,W-40,193),15,_color(GREY,.058),_color(GREY,.18))
    t = scale(run)
    for k in range(5):
        x = round(position(run,t*k/4))
        _stripe(x,TRACK_BOTTOM,1,TRACK_TOP-TRACK_BOTTOM,GREY,.18)
        _text(L.stamp(t*k/4),R(x-27,258,54,21),11.5,fg=dim,align="center")
    cur = run.selected
    for i,name in enumerate(L.TRACKS):
        y = 400-i*35
        _text(name,R(36,y,86,23),13,bold=True)
        _box(R(LEFT,y+4,RIGHT-LEFT,15),5,_color(GREY,.105))
        for start,end,code in run.spans(i):
            x = position(run,start)
            w = max(0.,position(run,end)-x)
            if code=="gap":
                for j in range(0,int(w),6):
                    _stripe(x+j,y+10,min(3,w-j),2,GREY,.86)
            elif w:
                _box(R(x,y+4,w,15),min(w/2,4),_color(HUES[L.mood(code)],.88))
        key = cur.frame.states[i] if cur.frame else "unknown"
        hue = HUES[L.mood(key)]
        _box(R(RIGHT+23,y+7,8,8),4,_color(hue))
        _text(L.LABEL[key] if cur.frame else "采样空档",R(RIGHT+39,y,102,23),12.5)
    x = round(position(run,cur.t))
    _stripe(x-2,TRACK_BOTTOM,5,TRACK_TOP-TRACK_BOTTOM,0xFFFFFF,.8)
    _stripe(x-1,TRACK_BOTTOM,3,TRACK_TOP-TRACK_BOTTOM,BLUE)
    _box(R(x-6,TRACK_TOP-2,13,9),4,_color(BLUE))


def _summary(panel,dim):
    _text("检查摘要",R(22,490,300,38),22,bold=True)
    _text(f"截至 {panel.report_time} 的记录。复制前可检查全文，继续采样不会改变本页内容。",
          R(23,462,W-46,25),13,fg=dim)
    _text(panel.note or "不含设备标识、窗口标题、路径、键值、笔迹或触点坐标。",R(23,57,W-46,24),12.5,fg=dim)


def _compare(panel,dim):
    diff = panel.comparison
    _text("前后对照",R(22,490,300,38),22,bold=True)
    _text(diff.description(),R(23,461,W-46,26),14,bold=True)
    _text(L.loss_line(diff.lost),R(23,432,W-46,24),12.5,fg=dim)
    _box(R(22,81,W-44,337),14,_color(GREY,.06),_color(GREY,.2))
    for x,title in ((37,"检查项"),(150,L.stamp(diff.left.t)),(397,L.stamp(diff.right.t)),(666,"对比")):
        _text(title,R(x,381,90,32),13,fg=dim,bold=True)
    for i,(name,a,b) in enumerate(diff.rows()):
        y = 340-i*42
        if a!=b:
            _box(R(29,y,W-58,38),8,_color(AMBER,.145))
        elif i%2==0:
            _box(R(29,y,W-58,38),8,_color(GREY,.055))
        _text(name,R(37,y,96,38),13,bold=True)
        _text(a,R(150,y,242,38),12.5)
        _text(b,R(397,y,242,38),12.5,bold=a!=b)
        _text("变化" if a!=b else "相同",R(666,y,60,38),12.5,bold=a!=b,fg=None if a!=b else dim)
    _text(panel.note or "比较打开此页时的两次读数。未核实设备身份或键盘实物连接情况。",R(22,51,W-44,23),12.5,fg=dim)


def recommendation(run):
    frame = run.selected.frame
    if not frame:
        return "这段时间没有采样","打开菜单或系统忙碌时可能暂停采样。灰色虚线不计入断开次数。",""
    return L.guidance(frame)


class MDPLinkView(A.NSView):
    @objc.python_method
    def scrub(self,event,begin):
        panel = self.window().delegate()
        run = panel.timeline
        if not run or panel.report_text:
            return
        x,y = self.convertPoint_fromView_(event.locationInWindow(),None)
        if begin:
            self.has_drag = LEFT-9<=x<=RIGHT+9 and 250<=y<=440
        if getattr(self,"has_drag",False):
            run.seek(scale(run)*(x-LEFT)/(RIGHT-LEFT))
            panel.refresh()

    def mouseDown_(self,event):
        self.scrub(event,True)

    def mouseDragged_(self,event):
        self.scrub(event,False)

    def mouseUp_(self,event):
        self.has_drag = False

    def drawRect_(self,dirty):
        A.NSColor.windowBackgroundColor().setFill()
        A.NSRectFill(self.bounds())
        panel = self.window().delegate()
        run = panel.timeline
        if not run:
            return
        dim = A.NSColor.secondaryLabelColor()
        if panel.comparison:
            _compare(panel,dim)
            return
        if panel.report_text:
            _summary(panel,dim)
            return

        _text("DP-in 接线回放",R(22,491,275,36),22,bold=True)
        title = "已结束" if run.ended else "采样中"
        status = f"{title}    {L.stamp(run.elapsed)} / {L.stamp(L.LIMIT)}"
        _box(R(W-204,496,182,28),10,_color(GREY if run.ended else TEAL,.12))
        _text(status,R(W-204,496,182,28),12.5,align="center",bold=True)
        note = ("断开锁屏已开启，拔线可能锁定 Mac 并结束本轮检查。" if panel.warn_lock else
                "约每秒采样一次。点按或拖动时间轴回看，青色表示已识别，橙色表示待查，灰色表示未检测或未知。")
        _text(note,R(23,460,W-46,24),12.5,fg=None if panel.warn_lock else dim)
        _draw_plot(run,dim)
        cur = run.selected
        when = ("回看" if run.cursor is not None else "末次" if run.ended else "当前")
        _text(when+"  "+L.stamp(cur.t),R(24,203,132,32),14,bold=True)
        _text(run.losses(),R(23,166,W-46,29),12.5,fg=dim)

        title,detail,_ = recommendation(run)
        _box(R(20,58,W-40,105),13,_color(BLUE,.065),_color(BLUE,.11))
        _text(title,R(35,127,W-205,27),15.5,bold=True)
        _text(detail,R(35,99,W-70,24),12.5)
        info = ""
        if cur.frame:
            f = cur.frame
            info = "     ·     ".join(filter(bool,(f.resolution(),
                    "辅助功能"+f.labels()[4],"图标键"+f.labels()[5])))
        _text(info,R(35,70,W-70,22),12,fg=dim)


class MDPLinkWindow(A.NSWindow):
    def cancelOperation_(self,sender):
        panel = self.delegate()
        if panel.report_text:
            panel.back()
        else:
            panel.stop()


def make_panel(owner):
    flags = A.NSWindowStyleMaskTitled|A.NSWindowStyleMaskClosable
    window = MDPLinkWindow.alloc().initWithContentRect_styleMask_backing_defer_(
        R(0,0,W,H),flags,A.NSBackingStoreBuffered,False)
    window.setTitle_("连接诊断")
    window.setReleasedWhenClosed_(False)
    window.setDelegate_(owner)
    view = MDPLinkView.alloc().initWithFrame_(R(0,0,W,H))
    window.setContentView_(view)
    rects = {
        "prev":(301,202,92,34), "next":(399,202,92,34),
        "live":(497,202,115,34), "pause":(618,202,125,34),
        "route":(W-163,123,128,33), "restart":(20,12,99,34),
        "keyboard":(126,12,138,34), "compare":(272,12,128,34), "summary":(W-250,12,120,34),
        "apply":(W-124,12,104,34),
        "back":(20,12,125,34),
    }
    actions = {key:action(view,owner,R(*rect),key,"linkAction:") for key,rect in rects.items()}
    scroll = A.NSScrollView.alloc().initWithFrame_(R(22,91,W-44,355))
    scroll.setBorderType_(A.NSBezelBorder)
    scroll.setHasVerticalScroller_(True)
    scroll.setAutohidesScrollers_(True)
    width = scroll.contentSize().width
    editor = A.NSTextView.alloc().initWithFrame_(R(0,0,width,scroll.contentSize().height))
    editor.setEditable_(False)
    editor.setSelectable_(True)
    editor.setRichText_(False)
    editor.setAllowsUndo_(False)
    editor.setFont_(A.NSFont.systemFontOfSize_(13))
    editor.setTextContainerInset_((12,11))
    editor.setVerticallyResizable_(True)
    editor.setHorizontallyResizable_(False)
    editor.setAutoresizingMask_(A.NSViewWidthSizable)
    editor.textContainer().setContainerSize_((width,1.e7))
    editor.textContainer().setWidthTracksTextView_(True)
    editor.setAccessibilityLabel_("可复制的接线检查摘要")
    scroll.setDocumentView_(editor)
    scroll.setHidden_(True)
    view.addSubview_(scroll)
    return window,view,actions,scroll,editor
