"""Platform-independent tests for selection, event routing and storage boundaries."""
import sys
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import types
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'runtime'))
from displays import Screen, Desktop, Binding, Unavailable
from gestures import Navigation


def demo():
    a = Screen(22,'Panel',(0,0,1704,1136),(0,0,1704,1100),
               (0,0,1704,1136),False,25001,4,0,2)
    b = Screen(2,'Panel',(-2560,-152,2560,1440),(-2560,-152,2560,1415),
               (-2560,-152,2560,1440),True,1,2,0,1)
    return Desktop(22,(a,b))


class Safety(unittest.TestCase):
    def test_blank_is_not_consent(self):
        d=demo()
        binding=Binding(lambda:d)
        self.assertEqual(d.recommended(),22)
        self.assertIsNone(binding.layout())
        for target in (None,0,99):
            with self.assertRaises(Unavailable):
                binding.select(d,target)
            self.assertIsNone(binding.layout())

    def test_recommendation_is_not_a_name_match(self):
        a,b=demo().screens
        self.assertIsNone(Desktop(22,(replace(a,name='小米平板',vendor=99),b)).recommended())
        self.assertIsNone(Desktop(22,(a,replace(a,id=23))).recommended())
        self.assertIsNone(Desktop(22,(replace(a,builtin=True),b)).recommended())

    def test_single_display(self):
        a=demo().screens[0]
        d=Desktop(a.id,(a,)).checked([a.id])
        b=Binding(lambda:d)
        self.assertIsNone(b.layout())
        b.select(d,a.id)
        self.assertEqual(b.layout()['screens'][0]['work'],(0,36,1704,1100))

    def test_preserve_real_builtin_and_coordinates(self):
        d=demo().checked([22,2])
        b=Binding(lambda:d)
        b.select(d,2)
        result=b.layout()
        self.assertEqual(result['primary'],22)
        self.assertEqual(result['selected'],2)
        self.assertTrue(result['screens'][1]['builtin'])
        self.assertEqual(result['screens'][1]['work'],(-2560,-127,2560,1415))
        result['screens'].clear()
        self.assertEqual(len(b.layout()['screens']),2)
        b.clear()
        self.assertIsNone(b.layout())

    def test_no_rebinding_after_change(self):
        d=demo()
        a,c=d.screens
        for changed in (None,Desktop(22,(a,)),Desktop(2,(a,c)),
                        Desktop(22,(a,replace(c,id=47))),
                        Desktop(22,(replace(a,scale=1),c)),
                        Desktop(22,(replace(a,rotation=90),c)),
                        Desktop(22,(replace(a,model=55),c)),
                        Desktop(22,(a,replace(c,visible=(-2560,-152,2560,1410))))):
            with self.subTest(changed=changed):
                b=Binding(lambda:d)
                b.select(d,22)
                b.read=lambda:changed
                self.assertIsNone(b.layout())
                with self.assertRaises(Unavailable):
                    b.select(d,22)
                b.read=lambda:d
                self.assertIsNone(b.layout())

    def test_refuse_ambiguous_and_overlapping_desktops(self):
        a,b=demo().screens
        for screens in ((a,a),(b,), (a,replace(b,id=0)),
                        (a,replace(b,frame=a.frame,visible=a.visible,bounds=a.bounds)),
                        (a,replace(b,visible=(0,0,20,20))),
                        (a,replace(b,rotation=91)),(a,replace(b,scale=float('nan'))),
                        (a,replace(b,bounds=(1,2,3,4)))):
            with self.assertRaises(Unavailable):
                Desktop(22,screens).checked([s.id for s in screens])
        with self.assertRaises(Unavailable):
            demo().checked([22,2,13])

    def test_sleep_mirror_and_failure(self):
        import displays
        for mode in ('unavailable','mirror','mirroredOther','sleep','inactive'):
            api=types.SimpleNamespace(
                CGGetOnlineDisplayList=lambda *args:(mode=='unavailable',[2,22],2),
                CGDisplayIsInMirrorSet=lambda i:mode=='mirror',
                CGDisplayMirrorsDisplay=lambda i:mode=='mirroredOther',
                CGDisplayIsAsleep=lambda i:mode=='sleep',
                CGDisplayIsActive=lambda i:mode!='inactive')
            with patch.dict(sys.modules,{'Quartz':api,'AppKit':types.SimpleNamespace()}):
                with self.assertRaises(Unavailable):
                    displays.read()
                b=Binding(demo)
                b.select(demo(),22)
                b.read=displays.read
                self.assertIsNone(b.layout())
                self.assertIsNone(b.target)


class Gestures(unittest.TestCase):
    def setUp(self):
        self.nav=Navigation()

    def test_disabled_cancel_and_stop(self):
        n=self.nav
        n.request('check')
        n.update('scroll','begin',(50,100),(-100,0),False)
        self.assertFalse(n.request('poll')['ok'])
        n.request('start')
        n.update('scroll','begin',(50,100),(-100,0),False)
        self.assertEqual(n.request('poll')['preview'],'next')
        n.request('cancel')
        n.update('scroll','end',(50,100),(-100,0),False)
        self.assertNotIn('command',n.request('poll'))
        n.request('stop')
        self.assertFalse(n.request('poll')['ok'])

    def test_one_action_per_complete_gesture(self):
        for kind, delta, zoomed, cmd in (
                ('scroll',(-80,0),False,'next'),('scroll',(80,0),False,'prev'),
                ('scroll',(-80,20),True,'pan'),('scroll',(-80,150),False,None),
                ('pinch',(.17,0),False,'in'),('pinch',(-.18,0),True,'out'),
                ('pinch',(-.18,0),False,None),('scroll',(2,0),False,None)):
            n=self.nav
            n.request('start')
            n.update(kind,'begin',(60,80),delta,zoomed)
            self.assertNotIn('command',n.request('poll'))
            n.update(kind,'end',(60,80),(0,0),zoomed)
            answer=n.request('poll')
            self.assertEqual(answer.get('command'),cmd)
            if cmd=='pan':
                self.assertEqual(answer['target'],(-20,100))
            self.assertNotIn('command',n.request('poll'))


class LocalData(unittest.TestCase):
    def test_identity_isolation(self):
        with TemporaryDirectory() as temp, patch.dict(sys.modules,{'product':types.SimpleNamespace(BRAND='TouchCanvas')}):
            import dptouch_sdk as sdk
            with patch.object(sdk,'_test_root',Path(temp)):
                root = Path(sdk.data_dir('touchcanvas'))
                self.assertEqual(root,Path(temp)/'TouchCanvas')
                self.assertEqual(root.stat().st_mode & 0o077,0)
                for name in ('touchport','../TouchCanvas','canvas','TouchCanvas',None):
                    with self.assertRaises(PermissionError):
                        sdk.data_dir(name)
                root.rmdir()
                root.symlink_to(Path(temp))
                with self.assertRaises(PermissionError):
                    sdk.data_dir('touchcanvas')


if __name__=='__main__':
    unittest.main()
