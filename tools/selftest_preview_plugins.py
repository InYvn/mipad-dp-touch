"""Official local-only previews. Install to a disposable directory, never run live apps."""
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import dptouch_plugin as P
import dptouch_extensions as X
import package_dp_plugins as B

PID = "dpfixture"
HOST = "2.5.0"


class PreviewTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.rec = self.root / PID / "installed.json"
        self.file = self.root / "demo.zip"
        self.item = dict(name="测试", brand="Test", id=PID, version="1.0.0", source="preview", api=1,
                         min_host=HOST, entry=PID+"_plugin", asset=self.file.name, access="test only")
        self.entry = self.root / PID / "1.0.0" / (PID+"_plugin") / "__init__.py"
        members = {"plugin.json": json.dumps(self.item).encode(),
                   PID+"_plugin/__init__.py": b"VERSION = '1.0.0'\n"}
        target = io.BytesIO()
        with zipfile.ZipFile(target, "w") as archive:
            for path, data in members.items():
                archive.writestr(path, data)
        self.blob = target.getvalue()
        self.file.write_bytes(self.blob)
        self.item.update(files={p:hashlib.sha256(v).hexdigest() for p,v in members.items()},
                         size=len(self.blob), sha256=hashlib.sha256(self.blob).hexdigest())
        for change in [patch.dict(os.environ, DPTOUCH_PLUGINS_DIR=tmp.name),
                       patch.object(P, "PREVIEWS", [self.item])]:
            change.start()
            self.addCleanup(change.stop)
        self.addCleanup(sys.modules.pop, PID+"_plugin", None)
        self.app = Mock(_plug_busy="", _plug_ctls={})

    def put(self):
        return P.install_from_zip(self.blob, "preview", HOST, pid=PID)

    def test_user_import_does_not_open_or_fetch_code(self):
        with patch.object(X, "choose", return_value=self.file), patch.object(P, "_open") as get:
            self.app._ask.return_value = 1
            X.install(self.app, PID, HOST)
            self.assertFalse(self.rec.exists())
            self.assertFalse(self.app._plug_busy)
            self.app._ask.side_effect = lambda *a: self.file.write_bytes(b"") # change after check
            X.install(self.app, PID, HOST)
            record = P.installed(PID)
            self.assertTrue(X.matches(self.item, record))
            self.assertNotIn(PID+"_plugin", sys.modules)
            self.app._plug_ensure.assert_not_called()
            self.assertIsNone(P.page_meta(PID))
            self.assertFalse(P.check(PID)["ok"])
            self.assertEqual(P.load(PID).VERSION, "1.0.0")
            self.assertNotIn(str(self.entry.parents[1]), sys.path)
            get.assert_not_called()
            self.assertTrue(P.uninstall(PID))

    def test_frozen_kit_only_suggests_a_sibling_without_reading_it(self):
        suffix = "Mipad DP Touch.app/Contents/MacOS/MipadDPTouch"
        with patch.object(sys, "frozen", True, create=True), patch.object(Path, "is_file") as read:
            for name in ("Mipad-DP-Touch-Preview-abcdef1", "Mipad-DP-Touch-Preview-abcdef1 2",
                         "Mipad-DP-Touch-Preview-2.5.0-abcdef1", "Mipad-DP-Touch-Preview-2.5.0-abcdef1 (2)",
                         "Mipad-DP-Touch-Preview-abcdef1 (2)", "Mipad-DP-Touch-Preview-" + "7"*40):
                with patch.object(sys, "executable", str(self.root / name / suffix)):
                    self.assertEqual(X.companion_dir(self.app), self.root / name / "Plugins")
            for folder in ("Applications", "Downloads", "Mipad-DP-Touch-Preview-abcdef",
                           "Mipad-DP-Touch-Preview-2.5.0", "Mipad-DP-Touch-Preview-2-5-0-abcdef1",
                           "Mipad-DP-Touch-Preview-abcdefg", "Mipad-DP-Touch-Preview-abcdef1.old"):
                with patch.object(sys, "executable", str(self.root / folder / suffix)):
                    self.assertIsNone(X.companion_dir(self.app))
            read.assert_not_called()
        with patch.object(sys, "executable", str(self.root / "Mipad-DP-Touch-Preview-abcdef1" / suffix)):
            self.assertIsNone(X.companion_dir(self.app))

    def test_confirmation_is_required_for_each_paired_install(self):
        self.app._preview_folder = self.root
        with patch.object(X, "choose") as choose, patch.object(P, "_open") as get:
            for choice in (None, 1):
                self.app._ask.return_value = choice
                X.install(self.app, PID, HOST)
                self.assertFalse(self.rec.exists())
                self.assertFalse(self.app._plug_busy)
                details = self.app._ask.call_args.args[1]
                for field in (str(self.file), "1.0.0", "KB", "test only", "SHA-256"):
                    self.assertIn(field, details)
            self.app._ask.side_effect = lambda *a: self.file.write_bytes(b"")
            X.install(self.app, PID, HOST)
            self.assertTrue(X.matches(self.item, P.installed(PID)))
            choose.assert_not_called()
            get.assert_not_called()
            self.assertNotIn(PID+"_plugin", sys.modules)
            self.assertNotIn(str(self.root), self.rec.read_text())

    def test_user_selected_kit_or_plugins_folder_is_session_only(self):
        folder = self.root / "试用包" / "Plugins"
        folder.mkdir(parents=True)
        (folder / self.file.name).write_bytes(self.blob)
        for selected in (folder.parent, folder, folder / self.file.name):
            app = Mock(_plug_busy="")
            with patch.object(X, "choose", return_value=selected) as choose:
                app._ask.return_value = 1
                X.install(app, PID, HOST)
                self.assertIsNone(X.companion_dir(app))
                app._ask.return_value = 0
                X.install(app, PID, HOST)
                self.assertEqual(X.companion_dir(app), folder)
                self.assertIsNone(X.companion_dir(self.app))
                self.assertTrue(X.matches(self.item, P.installed(PID)))
                self.assertTrue(P.uninstall(PID))
                X.install(app, PID, HOST)
                self.assertEqual(choose.call_count, 2)
                self.assertTrue(P.uninstall(PID))

    def test_invalid_companion_offers_explicit_selection_without_installing(self):
        self.app._preview_folder = self.root / "Plugins"
        self.app._preview_folder.mkdir()
        candidate = self.app._preview_folder / self.file.name
        with patch.object(X, "choose", return_value=None) as choose:
            X.install(self.app, PID, HOST)
            candidate.write_bytes(b"X" + self.blob[1:])
            X.install(self.app, PID, HOST)
            candidate.unlink()
            candidate.symlink_to(self.file)
            X.install(self.app, PID, HOST)
            with self.assertRaises(P.PluginError):
                P.preview_bytes(PID, candidate)
            candidate.unlink()
            os.mkfifo(candidate)
            X.install(self.app, PID, HOST)
            candidate.unlink()
            self.app._preview_folder.rmdir()
            self.app._preview_folder.symlink_to(self.root, target_is_directory=True)
            X.install(self.app, PID, HOST)
            self.assertEqual(choose.call_count, 5)
            self.assertIn("校验", choose.call_args.args[1])
            self.app._ask.assert_not_called()
            self.assertFalse(self.rec.exists())
            self.assertFalse(self.app._plug_busy)
            choose.return_value = self.file
            self.app._ask.return_value = 0
            X.install(self.app, PID, HOST)
            self.assertTrue(X.matches(self.item, P.installed(PID)))
            self.assertIn("本地预览包", self.app._ask.call_args.args[1])
            self.assertEqual(X.companion_dir(self.app), self.root)

    def test_paired_install_rechecks_version_and_does_not_nest(self):
        self.app._preview_folder = self.root
        def another_install(*args):
            X.install(self.app, PID, HOST)
            self.put()
            return 0
        self.app._ask.side_effect = another_install
        with patch.object(P, "install_from_zip", wraps=P.install_from_zip) as install:
            X.install(self.app, PID, HOST)
            install.assert_called_once()
            self.app._ask.assert_called_once()
            self.app._warn.assert_called_once()
            self.assertFalse(self.app._plug_busy)


    def test_wrong_zip_modified_files_and_wrong_host(self):
        for sample in (b"", b"X"+self.blob[1:], self.blob+b"z"):
            self.file.write_bytes(sample)
            with patch.object(X, "choose", return_value=self.file):
                X.install(self.app, PID, HOST)
            self.app._ask.assert_not_called()
            self.assertFalse(self.rec.exists())
        with self.assertRaises(P.PluginError):
            P.install_from_zip(self.blob, "preview", "2.0.0", pid=PID)
        with self.assertRaises(P.PluginError):
            P.install_from_zip(self.blob, "preview", HOST, pid=PID, sha256="0"*64)
        self.put()
        self.entry.write_text("VERSION = '0'")
        with self.assertRaises(P.PluginError):
            P.load(PID)
        self.assertNotIn(PID+"_plugin", sys.modules)

    def test_import_reuses_verified_source_without_searching_other_files(self):
        self.put()
        meta_path = tuple(sys.meta_path)
        original = P._verify_preview_directory
        def checked(meta, root):
            files = original(meta,root)
            self.entry.write_text("VERSION = 'stale'")
            return files
        with patch.object(P,"_verify_preview_directory",side_effect=checked):
            package = P.load(PID)
            self.assertEqual(package.VERSION,"1.0.0")
        self.assertEqual(tuple(sys.meta_path),meta_path)
        self.assertFalse(list(self.entry.parent.rglob("*.pyc")))
        self.assertFalse(package.__path__)
        with self.assertRaises(P.PluginError):
            P.load(PID)

    def test_preview_import_error_removes_loader_and_partial_entry(self):
        name = PID+"_plugin"
        loader = P._PreviewLoader(name,self.root,
                                  {name+"/__init__.py":b"from . import missing\n"})
        meta_path = tuple(sys.meta_path)
        with self.assertRaises(ImportError):
            loader.load()
        self.assertNotIn(name,sys.modules)
        self.assertEqual(tuple(sys.meta_path),meta_path)

    def test_record_write_failure_rolls_back_same_version(self):
        self.put()
        first = self.rec.read_bytes()
        data = self.rec.parent / "data"
        data.mkdir()
        (data / "draft").write_bytes(b"keep")
        self.entry.write_bytes(b"previous")
        original = os.replace
        def fail(src, dst):
            if Path(dst) == self.rec:
                raise OSError("disk full")
            return original(src, dst)
        with patch.object(os, "replace", side_effect=fail):
            with self.assertRaises(OSError):
                self.put()
        self.assertEqual(self.rec.read_bytes(), first)
        self.assertEqual(self.entry.read_bytes(), b"previous")
        self.assertEqual((data / "draft").read_bytes(), b"keep")
        self.assertFalse(list(self.rec.parent.glob(".install-*")))
        self.put()
        self.assertEqual(P.load(PID).VERSION, "1.0.0")
        self.assertTrue(P.uninstall(PID))
        self.assertTrue((data / "draft").exists())

    def test_tick_and_screen_change_only_for_known_previews(self):
        ctl = Mock(is_visible=True)
        third = Mock(is_visible=True)
        self.app._plug_ctls = {PID:ctl, "third":third}
        log = Mock()
        for kind in ("tick", "display", "exit"):
            X.notify(self.app, kind, log)
        ctl.tick.assert_called_once()
        ctl.suspend.assert_called_once_with("display")
        ctl.close.assert_called_once()
        self.assertFalse(third.mock_calls)
        ctl.is_visible = False
        X.notify(self.app, "tick", log)
        ctl.tick.assert_called_once()
        ctl.is_visible = True
        ctl.tick.side_effect = ValueError("document info")
        X.notify(self.app, "tick", log)
        ctl.hide.assert_called_once()
        self.assertNotIn("document info", str(log.mock_calls))

    def test_cancel_quit_or_uninstall_keeps_pending_ink(self):
        self.app._plug_ctls = {"third": Mock(unsaved=True), PID: Mock(unsaved=False)}
        self.assertTrue(X.may_quit(self.app))
        self.app._ask.assert_not_called()
        self.app._plug_ctls[PID].unsaved = True
        for answer in (None,0,1):
            self.app._ask.return_value = answer
            self.assertEqual(X.may_quit(self.app),answer==1)
            self.assertIn("测试",self.app._ask.call_args.args[1])
            self.assertEqual(X.may_uninstall(self.app,self.item),answer==1)
            self.assertIn("未导出",self.app._ask.call_args.args[1])
        self.assertTrue(self.app._plug_ctls[PID].unsaved)
        self.app._plug_ctls[PID].close.assert_not_called()

    def test_digitizer_conflict_never_loads_or_changes_visible_tools(self):
        self.app._digitizer_ui = Mock(routing=True)
        ctl = Mock(is_visible=False)
        X.toggle(self.app,PID,ctl)
        ctl.toggle.assert_not_called()
        self.app._warn.assert_called_once()
        ctl.is_visible = True
        X.toggle(self.app,PID,ctl)
        ctl.toggle.assert_called_once()

    def test_switch_preserves_sessions_and_never_stops_live_output(self):
        with patch.object(P,"PREVIEWS",[{"id":p} for p in ("touchstage","touchink","touchport")]):
            stage = Mock(is_visible=True,live=True,job=None)
            ink = Mock(is_visible=False,exporting=False)
            other = Mock(is_visible=True)
            self.app._plug_ctls = dict(touchstage=stage,touchink=ink,other=other)
            X.toggle(self.app,"touchink",ink)
            self.app._warn.assert_called_once()
            ink.toggle.assert_not_called()
            stage.live = False
            X.toggle(self.app,"touchink",ink)
            ink.toggle.assert_called_once()
            stage.hide.assert_not_called()  # cancelled before display
            ink.toggle.side_effect = lambda:setattr(ink,"is_visible",True)
            X.toggle(self.app,"touchink",ink)
            stage.hide.assert_called_once()
            stage.close.assert_not_called()
            other.hide.assert_not_called()
            stage.live = True
            X.toggle(self.app,"touchstage",stage)
            stage.toggle.assert_called_once()

    def test_parked_reviews_and_pending_report(self):
        meta = {"id":"touchproof","name":"双屏校对"}
        with patch.object(P,"PREVIEWS",[meta,{"id":"touchink","name":"屏幕批注"}]):
            proof = Mock(is_visible=False,unsaved=True,choosing=False,review_job=None)
            ink = Mock(is_visible=False,unsaved=False)
            self.app._plug_ctls = dict(touchproof=proof,touchink=ink)
            self.app._ask.return_value = 0
            self.assertFalse(X.may_quit(self.app))
            self.assertIn("双屏校对",self.app._ask.call_args.args[1])
            self.assertFalse(X.may_uninstall(self.app,meta))
            self.assertIn("暂存",self.app._ask.call_args.args[1])
            proof.is_visible,proof.review_job = True,object()
            X.toggle(self.app,"touchink",ink)
            ink.toggle.assert_not_called()
            proof.hide.assert_not_called()
            proof.review_job = None
            X.toggle(self.app,"touchink",ink)
            ink.toggle.assert_called_once()

    def test_digitizer_allows_only_the_passive_light_table(self):
        with patch.object(P,"PREVIEWS",[{"id":p} for p in ("touchtrace","touchink")]):
            trace = Mock(is_visible=False,choosing=False)
            ink = Mock(is_visible=False)
            self.app._digitizer_ui = Mock(routing=True)
            self.app._plug_ctls = dict(touchtrace=trace,touchink=ink)
            X.toggle(self.app,"touchtrace",trace)
            trace.toggle.assert_called_once()
            self.app._warn.assert_not_called()
            trace.is_visible = True
            X.toggle(self.app,"touchink",ink)
            self.app._digitizer_ui = None
            trace.choosing = True
            X.toggle(self.app,"touchink",ink)
            ink.toggle.assert_not_called()
            trace.hide.assert_not_called()
            trace.choosing = False
            ink.toggle.side_effect = lambda:setattr(ink,"is_visible",True)
            X.toggle(self.app,"touchink",ink)
            trace.hide.assert_called_once()


class CatalogTests(unittest.TestCase):
    def test_plugin_version_is_independent_of_host_and_matches_entry(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(B, "SOURCE", Path(tmp)):
            root = Path(tmp) / PID
            entry = root / (PID + "_plugin")
            entry.mkdir(parents=True)
            manifest = dict.fromkeys(B.FIELDS, "fixture")
            manifest.update(id=PID, api=1, entry=entry.name, version="0.3.7", min_host="2.4.1")
            (root / "plugin.json").write_text(json.dumps(manifest))
            source = entry / "__init__.py"
            source.write_text("VERSION = '0.3.7'\n")
            item, _ = B.package(PID)
            self.assertEqual(item["asset"], PID + "-plugin-0.3.7.zip")
            self.assertEqual(item["min_host"], "2.4.1")
            source.write_text("VERSION = '2.5.0'\n")
            with self.assertRaisesRegex(ValueError, "VERSION and plugin.json"):
                B.package(PID)

    def test_gallery_entries_fit_offscreen_preview(self):
        import plugin_icons
        for meta in P.PREVIEWS:
            key = meta["id"]
            for index,lo,hi in ((plugin_icons.ICONS,192,192),(plugin_icons.LARGE,360,800)):
                raw = base64.b64decode(index[key],validate=True)
                self.assertEqual(raw[:8],b"\x89PNG\r\n\x1a\n",key)
                width = int.from_bytes(raw[16:20],"big")
                self.assertTrue(lo<=width<=hi,(key,width))

    def test_deterministic_zip_and_bundled_pins(self):
        items = B.builds()
        self.assertEqual([m for m, _ in items], P.PREVIEWS)
        self.assertEqual(B.catalog(items), B.CATALOG.read_text(encoding="utf-8"))
        self.assertEqual(B.builds(), items)
        for item, blob in items:
            self.assertLess(len(blob), P.MAX_ZIP_BYTES)
            with zipfile.ZipFile(io.BytesIO(blob)) as z:
                self.assertIsNone(z.testzip())
                self.assertEqual(set(z.namelist()), set(item["files"]))
                self.assertNotIn("__pycache__", str(z.namelist()))


if __name__ == "__main__":
    unittest.main()
