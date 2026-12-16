"""A bounded projective map of one observed quadrilateral to a known rectangle.

Coordinates refer only to user-entered marks. No pixels are sampled. Metric
values are meaningful only for an undistorted view of one flat rectangle.
"""
from dataclasses import dataclass
import math


MIN_EDGE = 36.
MAX_DEPTH = 6.
MARGIN = 1.e-7


def _sub(p,q):
    return p[0]-q[0],p[1]-q[1]


def _cross(p,q):
    return p[0]*q[1]-p[1]*q[0]


def _solve(a,b,c):
    det = _cross(a,b)
    if abs(det)<1e-10 or not math.isfinite(det):
        raise ValueError("四角过于接近或透视过强，请重新标定。")
    return _cross(c,b)/det,_cross(a,c)/det


@dataclass(frozen=True)
class Plane:
    no: int
    width: float
    height: float
    unit: str
    corners: tuple
    a: tuple
    b: tuple
    g: float
    h: float

    @classmethod
    def build(cls,number,corners,width,height,unit):
        if (type(number)!=int or number<1 or unit not in ("mm","cm","m") or
                not all(type(k) in (int,float) and .0001<=k<=1e6 for k in (width,height)) or
                max(width,height)>min(width,height)*30):
            raise ValueError("请核对矩形长宽和单位，长宽比上限为 30 倍。")
        if (not isinstance(corners,(tuple,list)) or len(corners)!=4 or
                not all(isinstance(p,(tuple,list)) and len(p)==2 and all(
                    type(x) in (int,float) and 0<=x<=100000 for x in p) for p in corners)):
            raise ValueError("请沿矩形四角依次标出四个点。")
        quad = tuple(tuple(p) for p in corners)
        sign = 0
        for i,p in enumerate(quad):
            left,right = _sub(quad[i-1],p),_sub(quad[(i+1)%4],p)
            u,v = math.hypot(*left),math.hypot(*right)
            if min(u,v)<MIN_EDGE:
                raise ValueError("四角基准过小，请选每边至少 36 pt 的矩形。")
            k = _cross(left,right)/(u*v)
            if abs(k)<.18 or k*sign<0:
                raise ValueError("需要凸四边形，夹角不能过小。请沿四角依次取点。")
            sign = k
        # Normalize at the first corner. A point (u,v) on the unit square
        # maps to O + (a*u+b*v)/(1+g*u+h*v), including the affine case g=h=0.
        origin,p1,p2,p3 = quad
        e,f = _sub(p1,p2),_sub(p3,p2)
        g,h = _solve(e,f,_sub(_sub(origin,p1),_sub(p3,p2)))
        depths = (1.,1.+g,1.+h,1.+g+h)
        if min(depths)<=0 or max(depths)>MAX_DEPTH*min(depths):
            raise ValueError("透视过强，请选更正对画面的底图。")
        a = tuple(x*(1+g) for x in _sub(p1,origin))
        b = tuple(y*(1+h) for y in _sub(p3,origin))
        plane = cls(number,width,height,unit,quad,a,b,g,h)
        for i,p in enumerate(quad):
            wanted = ((0,0),(1,0),(1,1),(0,1))[i]
            if math.dist(plane.normalized(p),wanted)>MARGIN:
                raise ValueError("无法稳定计算四角，请换用变形较小的画面。")
        return plane

    def observed(self,u,v):
        d = 1+self.g*u+self.h*v
        return tuple(o+(x*u+y*v)/d for o,x,y in zip(self.corners[0],self.a,self.b))

    def normalized(self,p):
        r = _sub(p,self.corners[0])
        a = tuple(t-self.g*x for t,x in zip(self.a,r))
        b = tuple(t-self.h*x for t,x in zip(self.b,r))
        u,v = _solve(a,b,r)
        if not all(-MARGIN<=z<=1+MARGIN for z in (u,v)):
            raise ValueError("请把测点放在四角基准内。")
        return tuple(max(0.,min(1.,z)) for z in (u,v))

    def points(self,points):
        return tuple((u*self.width,(1.-v)*self.height) for u,v in map(self.normalized,points))

    def guide(self,steps=4):
        for i in range(1,steps):
            u = i/steps
            yield self.observed(0.,u),self.observed(1.,u)
            yield self.observed(u,0.),self.observed(u,1.)

    def label(self):
        return f"{self.width:.10g} × {self.height:.10g} {self.unit}"
