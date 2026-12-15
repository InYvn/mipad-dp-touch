"""Small native illustrations for the device workbench. No screen contents."""
import AppKit as A
import objc

import dptouch_quick as Q
from dptouch_surface_ui import R,_color as color,_box as box,_text as text


def line(points,ink,width=1,alpha=1.):
    p = A.NSBezierPath.bezierPath()
    for i,pt in enumerate(points):
        (p.moveToPoint_ if i==0 else p.lineToPoint_)(pt)
    p.setLineWidth_(width)
    p.setLineCapStyle_(A.NSRoundLineCapStyle)
    p.setLineJoinStyle_(A.NSRoundLineJoinStyle)
    color(ink,alpha).setStroke()
    p.stroke()


def dot(x,y,r,ink,alpha=1.):
    color(ink,alpha).setFill()
    A.NSBezierPath.bezierPathWithOvalInRect_(R(x-r,y-r,2*r,2*r)).fill()


def symbol(name,rect,size,ink):
    im = A.NSImage.imageWithSystemSymbolName_accessibilityDescription_(name,None)
    if not im:
        im = A.NSImage.imageWithSystemSymbolName_accessibilityDescription_("square.grid.2x2",None)
    if not im:
        return
    cfg = A.NSImageSymbolConfiguration.configurationWithPointSize_weight_(size,.16)
    cfg = cfg.configurationByApplyingConfiguration_(
        A.NSImageSymbolConfiguration.configurationWithPaletteColors_([ink]))
    im = im.imageWithSymbolConfiguration_(cfg)
    w,h = im.size()
    factor = min(1,rect.size.width/max(w,1),rect.size.height/max(h,1))
    w,h = w*factor,h*factor
    im.drawInRect_(R(round(A.NSMidX(rect)-w/2),round(A.NSMidY(rect)-h/2),w,h))


def _hills(x,y,w,h,base,highlight):
    box(R(x,y,w,h),3,color(0xF9DDB2))
    dot(x+w*.71,y+h*.7,min(w,h)*.15,highlight)
    for k,(tint,level) in enumerate(((base,.48),(0x2A5361,.24))):
        p = A.NSBezierPath.bezierPath()
        for j,(u,v) in enumerate(((.0,.04),(.0,.29),(.18+.16*k,.48),
                                  (.38+.19*k,1.),(.77,.4),(.88,.69),(1.,.23),(1.,.04))):
            (p.moveToPoint_ if j==0 else p.lineToPoint_)((x+u*w,y+level*v*h))
        p.closePath()
        color(tint,.83).setFill()
        p.fill()


def _leaf(x,y,w,h,tint):
    path = A.NSBezierPath.bezierPath()
    path.moveToPoint_((x,y))
    path.curveToPoint_controlPoint1_controlPoint2_((x+w,y+h),(x+.04*w,y+h*.75),(x+.45*w,y+h))
    path.curveToPoint_controlPoint1_controlPoint2_((x,y),(x+.9*w,y+.34*h),(x+w*.6,y))
    path.setLineWidth_(2.)
    color(tint,.13).setFill()
    color(tint).setStroke()
    path.fill()
    path.stroke()
    line(((x-4,y-6),(x+w*.77,y+h*.76)),tint,1.45)
    for v in (.2,.38,.56):
        line(((x+w*v,y+h*v),(x+w*v,y+h*(v+.21))),tint,1.2)


def _miniature(group,x,y,w,h,tint,tablet):
    box(R(x,y,w,h),4,color(0xFDFBF5))
    if group=="desk":
        box(R(x,y,w,h),4,color(0xDCEBF5))
        for j,(ax,aw) in enumerate(((.055,.53),(.625,.32)) if tablet else ((.075,.85),)):
            tx = x+w*ax
            box(R(tx,y+h*.095,w*aw,h*.81),3,color(0xFFFFFF),color(0x182936,.08))
            box(R(tx+3,y+h*.72,w*aw-6,h*.15),2,color(tint,.13))
            for z,l in enumerate((.63,.78,.53)):
                line(((tx+7,y+h*(.60-z*.12)),(tx+aw*w*l,y+h*(.60-z*.12))),tint,2,.43)
            if j==0:
                box(R(tx+7,y+h*.16,w*aw*.43,h*.095),2,color(tint))
    elif group=="draw":
        if not tablet:
            box(R(x,y,w*.12,h),3,color(0x375553))
            for i in range(4):
                dot(x+w*.06,y+h*(.86-i*.126),2.7,0xCADDD2)
        _leaf(x+w*.36,y+h*.22,w*.35,h*.55,tint)
        for i,t in enumerate((tint,0xE0873E,0xB04A57)):
            dot(x+w*.88,y+h*(.84-i*.12),3.,t)
    elif group=="compare":
        _hills(x+w*.075,y+h*.22,w*.85,h*.54,0x88BDAE,0xDA6041 if tablet else 0xE8AD3F)
        line(((x+w*.08,y+h*.87),(x+w*.43,y+h*.87)),0x1C3E41,4)
        line(((x+w*.08,y+h*.12),(x+w*.76,y+h*.12)),0x1C3E41,2,.45)
        rect = A.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
            R(x+w*.565,y+h*.46,w*.21,h*.26),3,3)
        color(0xC62053).setStroke()
        rect.setLineWidth_(1.6)
        rect.stroke()
    elif group=="input":
        if tablet:
            for i in range(3):
                for j in range(7):
                    box(R(x+w*(.075+.124*j),y+h*(.11+.16*i),w*.105,h*.13),2,
                        color(tint,.7 if (i,j) in ((1,3),(1,5)) else .22))
        for u,sign in ((.4,-1),(.6,1)):
            cy = y+h*(.77 if tablet else .5)
            dot(x+w*u,cy,8,tint,.22)
            dot(x+w*u,cy,4,tint)
            a = x+w*u+sign*13
            line(((a,cy),(a+sign*13,cy)),tint,2.)
            line(((a+sign*8,cy+4),(a+sign*13,cy),(a+sign*8,cy-4)),tint,2.)
    elif group=="check":
        if tablet:
            for i in (.21,.5,.79):
                for j in (.21,.5,.79):
                    dot(x+w*i,y+h*j,5,tint,.22)
                    dot(x+w*i,y+h*j,2.6,tint)
            line(tuple((x+w*i,y+h*j) for i,j in ((.21,.21),(.5,.5),(.79,.21),(.79,.5),(.5,.79))),tint,1.45)
        else:
            for i,t in enumerate((.2,.36,.12,.26)):
                by = y+h*(.76-i*.2)
                box(R(x+8,by,w-16,8),3,color(0x169485,.82))
                box(R(x+8,by,w*t,8),3,color(0xD5842B))
            line(((x+w*.64,y+6),(x+w*.64,y+h-6)),0x2354BF,2)
    elif group=="teach":
        box(R(x,y,w,h),4,color(0x172C43))
        line(((x+w*.13,y+h*.82),(x+w*.54,y+h*.82)),0xFFFFFF,4.)
        line(tuple((x+w*i,y+h*j) for i,j in
                   ((.21,.23),(.21,.59),(.54,.23),(.21,.23),(.21,.31),(.27,.31),(.27,.23))),0x82CAB9,2)
        if tablet:
            box(R(x+w*.64,y+6,w*.32,h-12),2,color(0xFFF4DA))
            for i in range(4):
                line(((x+w*.69,y+h*(.73-i*.13)),(x+w*.90,y+h*(.73-i*.13))),0xAC522F,2,.85)
        else:
            for i in range(3):
                box(R(x+w*.65,y+h*(.26+i*.15),w*(.19-i*.02),4),2,color(0xFFDBAD))
    else:
        for j,n in enumerate(("pencil.tip","macwindow","hand.tap")):
            r = R(x+w*(.078+.30*j),y+h*.35,w*.24,w*.24)
            box(r,7,color(tint,.11))
            symbol(n,r,15,color(tint))


def _setup(group,x,y,ink):
    box(R(x-10,y-3,318,9),4,color(0x263041,.08))
    box(R(x+72,y+5,31,22),3,color(0x89A0AE))
    box(R(x+56,y+4,63,5),2,color(0x71828E))
    box(R(x,y+21,180,116),9,color(0x344253),color(0x25313A,.4))
    _miniature(group,x+6,y+28,168,103,ink,False)
    if group=="desk":
        for a in range(4):
            dot(x+187+a*5,y+84,1.4,ink,.6)
    box(R(x+151,y+1,151,105),12,color(0x1F2B39),color(0x566069))
    _miniature(group,x+157,y+7,139,93,ink,True)
    if group in ("draw","teach","check"):
        line(((x+242,y+41),(x+308,y+114)),0x1D3342,5,.20)
        line(((x+242,y+43),(x+250,y+52)),0x53606C,3.)
        line(((x+249,y+51),(x+307,y+116)),0x7F919F,8.)
        line(((x+249,y+51),(x+307,y+116)),0xF6F8F3,6.)


class MDPQuickIllustration(A.NSView):
    group = Q.FIRST
    title = ""
    body = ()
    status = ""
    searching = False

    @objc.python_method
    def update(self,group,title,body,status,searching):
        value = group,title,body,status,searching
        if value!=(self.group,self.title,self.body,self.status,self.searching):
            self.group,self.title,self.body,self.status,self.searching = value
            self.setAccessibilityLabel_("。".join((title,*body,status)))
            self.setNeedsDisplay_(True)

    def drawRect_(self,rect):
        w,h = self.bounds().size
        ink = Q.GROUPS[self.group].color
        path = box(self.bounds(),17,color(ink,.11))
        A.NSGraphicsContext.saveGraphicsState()
        try:
            path.addClip()
            for i in reversed(range(1,4)):
                dot(w-110,50,66*i,ink,.055)
            _setup(self.group,w-341,22,ink)
        finally:
            A.NSGraphicsContext.restoreGraphicsState()
        text(self.title,R(22,h-52,w-379,34),21,bold=True)
        for j,s in enumerate(self.body):
            text(s,R(23,h-87-j*22,w-381,22),13.5)
        text(self.status,R(23,12,w-382,25),12.5,bold=True,fg=A.NSColor.secondaryLabelColor())
