"""Self-contained presenter-only examples. The slider only moves the illustration."""
import math
import AppKit as A
import objc
from . import _chrome as C
from .views import MDPStageButton

VIOLET = 0x6654CF
STEPS = {
    "turn": ("整页翻页","两指一起向左滑动",("抬手后进入下一页。","向右滑动可回到上一页。",
                              "放大时，滑动只移动视野。"),"下一页"),
    "zoom": ("局部精写","两根手指向外张开",("抬手在指间放大一档。","捏合缩小，最多放大到 4 倍。",
                              "观众看到的页面大小不变。"),"放大到 2 倍"),
    "drag": ("移动视野","放大后双指一起移动",("纸面会跟着移动的方向走。","抬手定位，随后就可以落笔。",
                              "小图中的方框指示当前位置。"),"向右上方移动"),
}


def dot(x,y,r,color):
    color.setFill()
    A.NSBezierPath.bezierPathWithOvalInRect_(C.R(x-r,y-r,r*2,r*2)).fill()


def stroke(points,width,color,fill=False):
    path = A.NSBezierPath.bezierPath()
    path.setLineCapStyle_(A.NSRoundLineCapStyle)
    path.setLineJoinStyle_(A.NSRoundLineJoinStyle)
    for i,point in enumerate(points):
        (path.lineToPoint_ if i else path.moveToPoint_)(point)
    if fill:
        color.setFill()
        path.closePath()
        path.fill()
    else:
        path.setLineWidth_(width)
        color.setStroke()
        path.stroke()


def landscape(x,y,w,h,second=False):
    def path(rgb,*points,size=0):
        stroke([(x+u*w,y+v*h) for u,v in points],size,C.rgb(rgb),not size)
    def box(u,v,b,d,rgb):
        C.box(C.R(x+w*u,y+h*v,w*b,h*d),0,C.rgb(rgb))
    box(0,0,1,1,0xF5DFC0 if second else 0xD9ECEF)
    dot(x+w*(.26 if second else .72),y+h*.72,h*.105,C.rgb(0xFFAE60))
    path(0x93BEB4,(0,.39),(.14,.66),(.31,.5),(.43,.62),(.68,.4),(1,.56),(1,.28),(0,.29))
    path(0x456D73,(0,.31),(.22,.46),(.37,.39),(.64,.46),(.75,.42),(1,.58),(1,.2),(0,.2))
    box(0,0,1,.36,0x5497A5)
    for i,(u,v,b) in enumerate(((.12,.23,.08),(.3,.14,.14),(.58,.24,.10),(.74,.13,.13),(.21,.31,.17))):
        path(0xB4DAD3,(u,v),(u+b,v),size=2)
    if second:
        path(0x9D352B,(.42,.38),(.7,.38),(.65,.27),(.47,.27))
        path(0xFAF4DC,(.54,.78),(.54,.42),(.38,.42))
        path(0xE86F44,(.56,.71),(.56,.42),(.70,.42))
        path(0x2A404B,(.55,.35),(.55,.81),size=2)
    else:
        path(0x355360,(.24,.27),(.36,.4),(.48,.42),(.57,.27))
        path(0xFFFBF3,(.365,.39),(.39,.72),(.447,.72),(.47,.39))
        path(0xEA6750,(.372,.45),(.377,.52),(.461,.52),(.467,.45))
        path(0xEA6750,(.384,.59),(.389,.655),(.451,.655),(.456,.59))
        box(.373,.704,.09,.036,0x2C4753)
        box(.391,.74,.054,.066,0x3E555A)
        box(.405,.753,.026,.039,0xFFDA83)
        path(0xBE513B,(.371,.799),(.42,.861),(.464,.799))
    for u,v in ((.15,.74),(.235,.815),(.87,.64)):
        path(0x345563,(u-.022,v+.017),(u,v-.007),(u+.022,v+.017),size=1.5)


def illustrate(rect,key,t):
    x,y,w,h = rect
    A.NSGraphicsContext.saveGraphicsState()
    try:
        A.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(C.R(x,y,w,h),12,12).addClip()
        C.box(C.R(x,y,w,h),0,C.rgb(0x213845))
        if key=="turn":
            landscape(x-t*.52*w,y,w,h)
            landscape(x+w+7-t*.52*w,y,w,h,True)
            paths = [((.73,.39),(.30,.39)),((.73,.61),(.30,.61))]
        elif key=="zoom":
            z = 1.+t
            landscape(x-w*.43*t,y-h*.54*t,w*z,h*z)
            paths = [((.47,.47),(.24,.35)),((.59,.58),(.82,.70))]
        else:
            landscape(x+w*(.22*t-.72),y+h*(.22*t-.71),w*2,h*2)
            paths = [((.36,.26),(.62,.55)),((.54,.44),(.8,.73))]
        for (u,v),(a,b) in paths:
            start,target = (x+u*w,y+v*h),(x+a*w,y+b*h)
            angle = math.atan2(target[1]-start[1],target[0]-start[0])
            line = [start,target]
            arrow = [(target[0]-12*math.cos(angle+i),target[1]-12*math.sin(angle+i))
                     for i in (-.55,.55)]
            for weight,tint in ((6,0xFFFFFF),(3,VIOLET)):
                stroke(line,weight,C.rgb(tint,.96))
                stroke((arrow[0],target,arrow[1]),weight,C.rgb(tint,.96))
            u,v = x+(u+(a-u)*t)*w,y+(v+(b-v)*t)*h
            dot(u,v,13,C.rgb(0x40396C,.4))
            dot(u,v,10,C.rgb(0xFFFFFF))
            dot(u,v,7,C.rgb(VIOLET))
    finally:
        A.NSGraphicsContext.restoreGraphicsState()


class MDPStageHandsGuide(A.NSView):
    @objc.python_method
    def setup(self,owner):
        self.owner = owner
        self.key = "turn"
        self.ready,self.reason = False,""
        self.buttons = {}
        for key,caption in [*((k,v[0]) for k,v in STEPS.items()),("enable","在平板上启用"),("exit","返回讲稿")]:
            b = C.button(MDPStageButton,self,owner,(0,0,60,36),key,caption,
                         action="guideHands:",style="plain",accent=VIOLET)
            self.buttons[key] = b
        self.slider = A.NSSlider.alloc().initWithFrame_(C.R(0,0,180,30))
        self.slider.setMinValue_(0.)
        self.slider.setMaxValue_(1.)
        self.slider.setDoubleValue_(.43)
        self.slider.setContinuous_(True)
        self.slider.setAccessibilityLabel_("预览双指移动过程")
        self.slider.setTarget_(owner)
        self.slider.setAction_("guideHands:")
        self.addSubview_(self.slider)
        self.setAccessibilityRole_(A.NSAccessibilityGroupRole)
        self.setAccessibilityLabel_("双指控页，示意图可在离线环境中操作")
        self.fit()
        return self

    @objc.python_method
    def fit(self):
        self.setFrame_(self.owner.view.bounds())
        width,height = self.bounds().size
        w,h = min(872,width-32),min(578,height-26)
        x,y = round((width-w)*.5),round((height-h)*.5)
        self.card = x,y,w,h
        self.fig = x+23,y+150,w-291,h-282
        for i,key in enumerate(STEPS):
            self.buttons[key].setFrame_(C.R(x+23+i*110,y+h-118,104,34))
        self.buttons["exit"].setFrame_(C.R(x+w-121,y+h-58,98,34))
        self.buttons["enable"].setFrame_(C.R(x+w-170,y+24,145,39))
        self.slider.setFrame_(C.R(x+26,y+111,w-297,27))
        self.update_state(self.ready,self.reason)

    @objc.python_method
    def update_state(self,ready,reason):
        self.ready,self.reason = ready,reason
        C.state(self.buttons["enable"],enabled=ready,active=ready)
        self.buttons["enable"].setToolTip_(reason or "开始双指控页，纸面只接收专业笔书写")
        for key in STEPS:
            C.state(self.buttons[key],active=key==self.key)
        self.setNeedsDisplay_(True)

    def drawRect_(self,dirty):
        dark = C.dark()
        C.box(self.bounds(),0,C.rgb(0x161722 if dark else 0xEDEEF6))
        x,y,w,h = self.card
        quiet = A.NSColor.secondaryLabelColor()
        accent = C.rgb(0xB8ADFF if dark else VIOLET)
        C.box(C.R(x,y,w,h),19,C.rgb(0x252632 if dark else 0xFFFFFF),A.NSColor.separatorColor())
        C.text("双指控页",C.R(x+24,y+h-58,179,36),23,bold=True)
        C.text("专业笔书写，双指控制讲稿",C.R(x+140,y+h-56,w-269,30),13.5,color=quiet)
        C.text("拖动滑杆预览手势",C.R(x+366,y+h-118,w-393,32),12,color=quiet,align="right")
        illustrate(self.fig,self.key,self.slider.doubleValue())
        u,v,b,d = self.fig
        _,heading,lines,action = STEPS[self.key]
        left = u+b+25
        C.text(heading,C.R(left,v+d-36,223,31),17,bold=True)
        for i,line in enumerate(lines):
            C.text(line,C.R(left,v+d-71-i*24,223,24),13,color=quiet)
        C.box(C.R(left,v+5,204,35),10,C.rgb(VIOLET,.11))
        C.text("抬手后  ·  "+action,C.R(left,v+5,204,35),13,bold=True,color=accent,align="center")
        C.text("只预览图示，不翻动你的课件。",C.R(left,y+112,222,27),11.7,color=quiet)
        C.box(C.R(x+23,y+101,w-46,1),0,A.NSColor.separatorColor())
        C.text(self.reason or "已就绪，点右侧按钮开始",C.R(x+24,y+65,w-49,25),13.5,bold=True)
        C.text("启用后，纸面只接收专业笔。窗口失焦即结束。",C.R(x+24,y+38,w-200,23),12.5)
        C.text("仅读取平板手指，系统手势仍可能触发。",C.R(x+24,y+16,w-200,23),12.5,color=quiet)
