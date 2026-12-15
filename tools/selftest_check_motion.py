"""Replays made-up device reports. No reads or delivery to a system event stream."""
from dataclasses import replace
import itertools
import math
import random
import unittest

from selftest_input_check import C,SOURCE,norm,snapshot


def raw(src,p):
    x,y = norm(src.screen,p,src.mapping.angle)
    # Apply bars in the rotated image before the inverse panel transform.
    if src.mapping.bars:
        a,b,w,h = src.mapping.viewport
        u,v = norm(src.screen,p)
        return C.MAP.PanelMap((-src.mapping.angle)%360).point(a+w*u,b+h*v)
    return x,y


def route(model,steps=49):
    for a,b in zip(model.goals,model.goals[1:]):
        for k in range(steps):
            yield tuple(u+(v-u)*k/steps for u,v in zip(a,b))
    yield model.goals[-1]


def spread(model,factor=1.,ids=(0,1)):
    x,y = model.center
    return tuple((i,x+s*model.span*.5*factor,y) for i,s in zip(ids,(-1,1)))


def sample(src,points):
    return tuple((i,*raw(src,(x,y))) for i,x,y in points)


def sweep():
    return [1+k*.012 for k in range(64)]+[1+k*.012 for k in reversed(range(64))]


def replay(exercise,done=True):
    src = exercise.source
    model = exercise.motion
    if exercise.task==C.LINE:
        for k,p in enumerate(route(model)):
            x,y = p
            touch = ((0,x+2*math.sin(k/9),y+4*math.sin(k/5)),)
            if k==106 and not done:
                model.put(())
            model.mouse("drag" if k else "down",(x+3,y+1.8))
            exercise.observe(replace(snapshot(()),frames=(sample(src,touch),)))
            if k==128 and not done:
                break
        if done:
            model.mouse("up",model.goals[-1])
    else:
        for j,f in enumerate(sweep()):
            points = sample(src,spread(model,f))
            exercise.observe(replace(snapshot(()),frames=(points,),active=points))
            if j==32 and not done:
                break


class MotionChecks(unittest.TestCase):
    def test_coordinate_systems_all_rotations_and_bars(self):
        n = 0
        for (w,h),rotation,angle,bars in itertools.product(
                ((460,460),(536,1822),(1268,777),(2688,1500)),
                range(0,360,90),range(0,360,90),(False,True)):
            screen = C.Screen(22,(-w-20,-15,w+20,h+50),(-w-7,-9,w,h),rotation)
            box = (.2,.11,.72,.75) if bars else C.MAP.FULL
            src = replace(SOURCE,screen=screen,mapping=C.MAP.PanelMap(angle,box))
            for task in C.M.TASKS:
                e = C.Exercise(src,task)
                replay(e)
                self.assertTrue(e.complete and e.result().complete,(e.result(),src))
                self.assertFalse(e.raw)
                s = C.summary(src,{task:e.result()})
                self.assertIn(C.NAMES[task],s)
                self.assertNotIn("points",s)
                self.assertNotIn(str(src.cookies[0]),s)
                self.assertNotIn(str(e.contacts),s)
                n += 1
        self.assertEqual(n,256)

    def test_two_readers_independent_and_safe_against_jumps(self):
        for sensor,window,n in ((True,False,"只见接口"),(False,True,"未完成"),
                                (False,False,"未完成")):
            m = C.M.Line((680,800))
            for i,p in enumerate(route(m)):
                if sensor:
                    m.put(((4,*p),))
                if window:
                    m.mouse("drag" if i else "down",p)
            self.assertFalse(m.findings()[-1])
            self.assertIn(n,m.findings()[0])
        for defect in ("id","release","window","gap","more","bars","skip","overflow","weak"):
            m = C.M.Line((680,800))
            for i,p in enumerate(route(m)):
                if i==125:
                    if defect=="release":
                        m.put(())
                    if defect=="more":
                        m.put(((1,*p),(2,444.,333.)))
                    if defect=="window":
                        m.mouse("up",p)
                        m.mouse("down",p)
                    if defect=="bars":
                        m.put(None)
                    if defect=="overflow":
                        m.overflow = True
                if defect!="weak" or i<155:
                    m.mouse("drag" if i else "down",p)
                if (defect=="skip" and 18<=i<=90) or (defect=="gap" and 119<=i<=137):
                    continue
                m.put(((int(defect=="id" and i>125),*p),))
            self.assertFalse(m.findings()[-1],defect)
            if defect in ("id","release"):
                self.assertEqual((m.sensor.sections,m.sensor.leaps),(2,0))
                self.assertEqual(len(m.sensor.flags),1)
            if defect=="gap":
                self.assertEqual((m.sensor.sections,m.sensor.leaps),(1,1))
            if defect=="window":
                self.assertEqual(m.window.sections,2)
        model = C.M.Line((600,630))
        for p in route(model):
            model.mouse("drag",p)
        self.assertEqual(model.window.reached,0)
        for p in model.goals:
            model.put(((2,*p),))
        self.assertEqual(model.sensor.leaps,5)
        self.assertFalse(model.findings()[-1])

    def test_spread_no_mixed_slots_no_stale_releases(self):
        self.assertTrue(replace(SOURCE,cookies=SOURCE.cookies[:4]).blocker(C.SPREAD))
        for defect in ("lift","slot","lost","palm","outside","reversed","near","jump","intact"):
            m = C.M.Spread((1500,920))
            for i,f in enumerate(sweep()):
                if i==65:
                    if defect=="lost":
                        m.put(None)
                    if defect=="lift":
                        m.put(spread(m)[:1])
                    if defect=="palm":
                        m.put(spread(m)+((8,135,209),))
                    if defect=="outside":
                        m.put(((0,10,15),(1,340,35)))
                if defect=="near":
                    f = .15
                if defect=="jump":
                    f = 2. if i==60 else 1.
                points = spread(m,f,(1,2) if defect=="slot" and i>=65 else (0,1))
                m.put(points[::-1] if defect=="reversed" and i%2 else points)
            self.assertEqual(m.done,defect in ("intact","reversed"),defect)
            if defect not in ("intact","reversed"):
                self.assertFalse(m.findings()[-1])
                m.put(())
                for f in sweep():
                    m.put(spread(m,f))
            self.assertTrue(m.done)
            m.put(())
            m.put(((0,10,25),))
            self.assertTrue(m.findings()[-1])

    def test_hid_joins_axes_and_preserves_short_lifts(self):
        for task in C.FINGERS:
            o = C.Observer(SOURCE,0.,task)
            # Firmware can reset both axes before either release marker.
            for k,(cookie,v) in enumerate(((4,400),(3,800),(1,1),(4,410),(3,810),(4,0),(3,0),
                                           (2,0),(1,0),(1,1),(4,411),(3,812),(1,0))):
                o.feed(99,cookie,v,0,1000,.1+k*.00002)
            result = o.drain(.12)
            self.assertFalse(result.active or result.overflow)
            if task in C.M.TASKS:
                self.assertTrue(((0,.81,.41),) in result.frames,result)
                self.assertTrue(((0,.812,.411),) in result.frames,result)
                self.assertEqual(sum(bool(row) for row in result.frames),2)
                self.assertFalse(o.drain(.13).frames)
            else:
                self.assertEqual(result.frames,())

    def test_batches_robust_under_load(self):
        m = C.M.Frames()
        for i in range(4000):
            m.add(((0,.4,.6),),i*.006)
        frames,over = m.drain()
        self.assertTrue(over)
        self.assertEqual(len(frames),C.M.QUEUE)
        for task in C.M.TASKS:
            e = C.Exercise(SOURCE,task)
            e.observe(replace(snapshot(()),frames=frames,overflow=over))
            replay(e)
            self.assertFalse(e.complete)
            self.assertIn("未收全",e.result().title)
        self.assertEqual(m.drain(),((),False))
        line = C.M.Line((640,640))
        rng = random.Random(981)
        line.put(((0,*line.goals[0]),))
        for k in range(20000):
            line.put(((k%2,rng.random()*230+120,230+rng.random()*210),))
        self.assertLessEqual(len(line.sensor.flags),48)
        self.assertLessEqual(len(line.sensor.points),1536)
        self.assertFalse(line.findings()[-1])

    def test_actual_observer_to_ui_handoff(self):
        for task in C.M.TASKS:
            o = C.Observer(SOURCE,0.,task)
            e = C.Exercise(SOURCE,task)
            m = e.motion
            points = ([((0,*p),) for p in route(m)] if task==C.LINE
                      else [spread(m,f) for f in sweep()])
            for i,contacts in enumerate(points):
                t = .01*i
                for index,x,y in sample(SOURCE,contacts):
                    for k,(el,value) in enumerate(((4,y),(3,x),(1,1))):
                        o.feed(SOURCE.touch,index*100+el,round(value*1e5),0,1e5,t+k*.00005)
                if task==C.LINE:
                    m.mouse("drag" if i else "down",contacts[0][1:])
                if i%4==3:
                    e.observe(o.drain(t+.004))
            e.observe(o.drain(t+.01))
            self.assertTrue(e.result().complete,e.result())


if __name__=="__main__":
    unittest.main()
