"""Exercise AppKit launch choices with hidden UI and synthetic controllers."""
import sys
from pathlib import Path
from unittest.mock import Mock, patch
import types
import unittest

import AppKit as A

sys.path[:0] = [str(Path(__file__).resolve().parents[1]/'runtime')]
sys.modules['product'] = types.SimpleNamespace(
    BRAND='TouchInk', NAME='屏幕批注', ACTION='覆盖所选屏幕', ROLE='overlay',
    PROMPT='在哪块屏幕上批注？',DETAIL='仅覆盖选中屏幕的可用区域。',ACCESS='不会截屏。')
import application as app
import dptouch_sdk as sdk
from displays import Desktop, Screen
import permission

class Controller:
    def __init__(self,on_hide=None):
        self.hide = on_hide
        self.is_visible = False
        self.shown = []
        self.unsaved = False
        self.task = None

    def show(self):
        self.shown.append(sdk.dp_layout())
        self.is_visible = True

    def suspend(self, reason):
        self.is_visible = False
        self.hide()

    def close(self):
        self.hide()


class Gate(unittest.TestCase):
    def setUp(self):
        self.launcher = app.Launcher.alloc().init()
        self.launcher.setup(Controller,testing=True)
        self.c = self.launcher.controller
        f = (0,0,1440,900)
        self.first = Screen(1,'Display',f,f,f,True,10,1,0,2)
        f = (1440,0,1440,900)
        self.second = Screen(2,'Display',f,f,f,False,20,2,0,2)
        self.desktop = Desktop(1,(self.first,self.second)).checked([1,2])
        self.launcher.screen.read=lambda:self.desktop
        self.addCleanup(self.launcher.applicationWillTerminate_,None)

    def test_double_confirmation(self):
        panel,popup,handler=app.chooser(self.desktop)
        self.assertFalse(panel.window().isVisible())
        self.assertFalse(handler.go.isEnabled())
        self.assertNotEqual(popup.itemAtIndex_(1).title(),popup.itemAtIndex_(2).title())
        popup.selectItemAtIndex_(1)
        handler.selected_(popup)
        self.assertTrue(handler.go.isEnabled())

    def test_cancel_then_confirm(self):
        with patch.object(app,'A',wraps=A) as ns:
            ns.NSApp=Mock(modalWindow=lambda:None)
            with patch.object(app,'ask_display',return_value=None):
                self.launcher.show_(None)
                self.assertEqual(self.c.shown,[])
                self.assertIsNone(sdk.dp_layout())
            with patch.object(app,'ask_display',return_value=2):
                self.launcher.show_(None)
                self.assertEqual(self.c.shown[0]['selected'],2)
                self.assertTrue(self.c.is_visible)
            self.launcher.sleep_(None)
            self.assertFalse(self.c.is_visible)
            self.assertIsNone(sdk.dp_layout())

    def test_sleep_during_selection(self):
        def pick(desktop):
            self.launcher.sleep_(None)
            return 1
        with patch.object(app,'A',wraps=A) as ns, patch.object(
                app,'ask_display',side_effect=pick), patch.object(app,'alert') as msg:
            ns.NSApp=Mock(modalWindow=lambda:None)
            self.launcher.show_(None)
            self.assertEqual(self.c.shown,[])
            self.assertIsNone(sdk.dp_layout())
            self.assertTrue(msg.called)

    def test_reconfiguration_interrupts(self):
        self.launcher.screen.select(self.desktop,1)
        self.launcher.bound=True
        self.c.show()
        self.desktop = Desktop(1,(self.first,))
        self.launcher.changed_(None)
        self.assertFalse(self.c.is_visible)
        self.assertIsNone(sdk.dp_layout())

    def test_preview_does_not_bind_public_output(self):
        self.desktop = Desktop(1,(self.first,))
        with patch.object(app.P,'ROLE','pair'), patch.object(app,'ask_display') as picker:
            self.launcher.show_(None)
            picker.assert_not_called()
            self.assertEqual(self.c.shown,[None])

    def test_do_not_quit_with_pending_work(self):
        self.c.unsaved=True
        with patch.object(app,'alert',return_value=False):
            self.assertEqual(self.launcher.applicationShouldTerminate_(None),A.NSTerminateCancel)

    def test_rejected_access_never_requests(self):
        with patch.object(permission,'AX') as ax, patch.object(permission,'A') as ns:
            ns.NSAlert.alloc.return_value.init.return_value.runModal.return_value = 1001
            ns.NSAlertFirstButtonReturn=1000
            ax.AXIsProcessTrusted.return_value=False
            permission.explain()
            ax.AXIsProcessTrustedWithOptions.assert_not_called()
            ns.NSWorkspace.assert_not_called()
            self.assertFalse(ns.NSWorkspace.sharedWorkspace.called)


if __name__ == '__main__':
    A.NSApplication.sharedApplication().setActivationPolicy_(A.NSApplicationActivationPolicyProhibited)
    unittest.main()
