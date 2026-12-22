"""Original vector artwork for the standalone macOS bundles (no font dependencies)."""
import sys
import subprocess
from pathlib import Path
import AppKit as A

PALETTES = {
    'TouchPort': (0x3C93FF, 0x243FA8, 0xA9F7FF),
    'TouchStage': (0x9178F7, 0x46209B, 0xFFDE83),
    'TouchInk': (0xFF8657, 0xD83754, 0xFFE395),
    'TouchProof': (0x27BCB4, 0x005B78, 0xFFDE7C),
    'TouchMeasure': (0xFFC251, 0xCF5B1E, 0x652E1C),
    'TouchView': (0x448FC3, 0x17336A, 0x7EF4DF),
    'TouchTrace': (0x51D19D, 0x106654, 0xCAFF8A),
    'TouchCanvas': (0x6599E9, 0x36449B, 0xFFC157),
}
WHITE = 0xFFFFFF


def color(hexcode, alpha=1):
    return A.NSColor.colorWithSRGBRed_green_blue_alpha_(
        (hexcode >> 16)/255, (hexcode >> 8 & 255)/255, (hexcode & 255)/255, alpha)


def rect(x, y, w, h, r):
    return A.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
        A.NSMakeRect(x,y,w,h),r,r)


def box(x,y,w,h,r,fill=WHITE,alpha=1):
    color(fill,alpha).setFill()
    rect(x,y,w,h,r).fill()


def stroke(path,w,paint=WHITE,alpha=1):
    path.setLineWidth_(w)
    path.setLineJoinStyle_(1)
    path.setLineCapStyle_(1)
    color(paint,alpha).setStroke()
    path.stroke()


def line(points, w, paint=WHITE):
    p = A.NSBezierPath.bezierPath()
    p.moveToPoint_(points[0])
    for point in points[1:]:
        p.lineToPoint_(point)
    if w:
        stroke(p,w,paint)
    else:
        p.closePath()
        color(paint).setFill()
        p.fill()


def draw(brand):
    bright, dark, accent = PALETTES[brand]
    plate = rect(100,100,824,824,182)
    A.NSGradient.alloc().initWithStartingColor_endingColor_(
        color(bright),color(dark)).drawInBezierPath_angle_(plate,-66)
    stroke(rect(105,105,814,814,177),10,WHITE,.17)
    if brand == 'TouchPort':
        box(210,318,345,398,60,WHITE,.35)
        box(466,318,348,398,60,WHITE,.96)
        box(514,623,250,38,19,dark,.42)
        line([(275,500),(628,500)],50,dark)
        line([(558,584),(646,500),(558,416)],52,dark)
        line([(268,500),(440,500)],50,accent)
    elif brand == 'TouchStage':
        line([(512,444),(512,303)],45)
        line([(354,228),(512,324),(670,228)],44)
        box(218,375,588,382,54)
        box(190,736,644,69,32,accent)
        line([(449,656),(449,458),(616,557)],0,dark)
    elif brand in ('TouchInk','TouchCanvas'):
        if brand == 'TouchCanvas':
            box(263,204,466,615,56)
            for y in range(314,776,108):
                box(219,y,88,30,15,accent)
            for y in [331,425,519,613,707]:
                box(369,y,239,19,9,dark,.22)
        else:
            curve = A.NSBezierPath.bezierPath()
            curve.moveToPoint_((213,363))
            curve.curveToPoint_controlPoint1_controlPoint2_((366,430),(328,658),(545,675))
            curve.curveToPoint_controlPoint1_controlPoint2_((647,316),(227,197),(467,287))
            stroke(curve,48,accent)
        t=A.NSAffineTransform.transform()
        t.translateXBy_yBy_(*( (645,541) if brand=='TouchCanvas' else (601,575) ))
        t.rotateByDegrees_(-38)
        t.concat()
        box(-74,-193,148,475,43,dark)
        box(-60,-171,120,437,37,accent if brand=='TouchCanvas' else WHITE)
        box(-66,154,132,31,12,dark)
        line([(-68,-206),(68,-206),(0,-328)],0,dark)
        line([(-56,-207),(55,-207),(0,-304)],0,WHITE)
        line([(-25,-263),(25,-263),(0,-309)],0,dark)
    elif brand == 'TouchProof':
        box(202,276,367,500,48,WHITE,.6)
        box(438,237,374,501,48)
        for y in (607,515,423):
            box(256,y,133,24,12,dark,.62)
        line([(520,475),(596,400),(737,581)],56,dark)
        box(526,292,193,28,14,accent)
    elif brand == 'TouchView':
        stroke(rect(217,339,437,388,70),44)
        box(392,268,427,357,63,accent)
        box(438,537,335,31,15,dark,.62)
        line([(557,483),(557,346),(674,415)],0,dark)
    elif brand == 'TouchTrace':
        for i, y in enumerate([211,359,507]):
            p=[(512,y),(809,y+153),(512,y+306),(215,y+153)]
            if i==2:
                line(p,0,accent)
                line([(385,y+138),(509,y+206),(632,y+141)],27,dark)
            else:
                line(p[-1:]+p[:2],45)
    elif brand == 'TouchMeasure':
        t=A.NSAffineTransform.transform()
        t.translateXBy_yBy_(512,512)
        t.rotateByDegrees_(42)
        t.concat()
        box(-335,-145,670,290,48)
        for i in range(11):
            length = 126 if i%5 == 0 else (86 if i%2 == 0 else 51)
            box(-276+53*i,145-length,24,length,8,accent)
        box(-282,-99,60,60,30,dark)


def write(brand, folder):
    bundle=folder/'AppIcon.iconset'
    bundle.mkdir(exist_ok=True)
    for base in (16,32,128,256,512):
        for scale in (1,2):
            size=base*scale
            image=A.NSBitmapImageRep.alloc().initWithBitmapDataPlanes_pixelsWide_pixelsHigh_bitsPerSample_samplesPerPixel_hasAlpha_isPlanar_colorSpaceName_bytesPerRow_bitsPerPixel_(
                None,size,size,8,4,True,False,A.NSDeviceRGBColorSpace,0,0)
            ctx=A.NSGraphicsContext.graphicsContextWithBitmapImageRep_(image)
            A.NSGraphicsContext.saveGraphicsState()
            A.NSGraphicsContext.setCurrentContext_(ctx)
            t=A.NSAffineTransform.transform()
            t.scaleBy_(size/1024)
            t.concat()
            draw(brand)
            A.NSGraphicsContext.restoreGraphicsState()
            data=image.representationUsingType_properties_(A.NSBitmapImageFileTypePNG,{})
            name=f'icon_{base}x{base}'+('@2x' if scale==2 else '')+'.png'
            (bundle/name).write_bytes(bytes(data))
    subprocess.run(['iconutil','-c','icns',bundle,'-o',folder/'AppIcon.icns'],check=True)


if __name__ == '__main__':
    write(sys.argv[1],Path(sys.argv[2]))
