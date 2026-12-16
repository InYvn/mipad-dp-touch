"""Offline host tests for independent release downloads and compatibility."""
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
from urllib.error import HTTPError
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import dptouch_plugin as P
import dptouch_extensions as X

PID = "dpfixture"
HOST = "2.5.0"


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.rec = self.root / PID / "installed.json"
        self.item = dict(name="测试", brand="Test", id=PID, min_host=HOST, entry=PID+"_plugin",
                         repo="InYvn/Test", access="test only",
                         asset_re=r"^dpfixture-plugin-[0-9]+\.[0-9]+\.[0-9]+\.zip$")
        self.entry = self.root / PID / "1.0.0" / (PID+"_plugin") / "__init__.py"
        self.blob = self.package()
        for change in [patch.dict(os.environ, DPTOUCH_PLUGINS_DIR=tmp.name),
                       patch.object(P, "PLUGINS", [self.item]),
                       patch.object(P, "DISPLAY_PLUGINS", [self.item])]:
            change.start()
            self.addCleanup(change.stop)
        self.addCleanup(sys.modules.pop, PID+"_plugin", None)
        self.app = Mock(_plug_busy="", _plug_ctls={})

    def package(self, version="1.0.0", extra=None, **changes):
        manifest = dict(self.item, version=version, api=1)
        manifest.update(changes)
        members = {"plugin.json": json.dumps(manifest).encode(),
                   PID+"_plugin/__init__.py": f"VERSION = '{version}'\n".encode()}
        target = io.BytesIO()
        with zipfile.ZipFile(target, "w") as archive:
            for path, data in {**members, **(extra or {})}.items():
                archive.writestr(path, data)
        return target.getvalue()

    def check(self, blob=None, version="1.0.0", change=None):
        data = blob or self.blob
        name = f"{PID}-plugin-{version}.zip"
        digest = hashlib.sha256(data).hexdigest()
        asset = dict(name=name, size=len(data), digest="sha256:" + digest,
                     browser_download_url=P.releases_page(PID)+f"/download/v{version}/{name}")
        release = dict(tag_name="v"+version, body=f"{name}  sha256: {digest}", assets=[asset])
        if change:
            change(release, asset)
        def respond(url, timeout):
            self.assertEqual(url, "https://api.github.com/repos/InYvn/Test/releases/latest")
            return json.dumps(release)
        return P.check(PID, opener=respond)

    def put(self, data=None, version="1.0.0", host=HOST, before=None):
        data = self.blob if data is None else data
        result = self.check(data, version)
        self.assertTrue(result["ok"], result)
        return P.install_release(result, host, PID, before or P.installed(PID),
                                 opener=lambda url, timeout: data)

    def test_reject_wrong_source_tag_digest_size_or_prerelease(self):
        for bad in (lambda r,a: r.update(draft=True),
                    lambda r,a: r.update(prerelease=True),
                    lambda r,a: r.update(body=""),
                    lambda r,a: r.update(body="old-"+r["body"]),
                    lambda r,a: r.update(body=r["body"]+"\n"+a["name"]+" "+"f"*64),
                    lambda r,a: r.update(tag_name="v2.0.0"),
                    lambda r,a: r.update(assets=[a,a]),
                    lambda r,a: a.update(name="dpfixture-plugin-1.0.1.zip"),
                    lambda r,a: a.update(size=0),
                    lambda r,a: a.update(size=P.MAX_ZIP_BYTES+1),
                    lambda r,a: a.update(digest="sha256:"+"0"*64),
                    lambda r,a: a.update(browser_download_url="https://example.invalid/"+a["name"])):
            self.assertFalse(self.check(change=bad)["ok"])
        self.assertFalse(self.rec.exists())

    def test_network_errors_do_not_block_installed_version(self):
        before = self.put()
        for code in (403, 404, 429, 502):
            def error(url, timeout):
                raise HTTPError(url, code, "error", {}, None)
            self.assertFalse(P.check(PID, opener=error)["ok"])
            self.assertEqual(P.installed(PID), before)
        self.assertEqual(P.load(PID).VERSION, "1.0.0")

    def test_install_is_explicit_and_does_not_load_anything(self):
        result = self.check()
        with patch.object(P, "_open") as query:
            record = P.install_release(result, HOST, PID, None, opener=lambda u,t:self.blob)
            self.assertTrue(P.display_ready(PID, record))
            self.assertNotIn(PID+"_plugin", sys.modules)
            self.assertIsNone(P.page_meta(PID))
            self.assertFalse(P.needs_repair(PID, record))
            self.assertNotIn(str(self.entry.parents[1]), sys.path)
            query.assert_not_called()
        with self.assertRaises(P.PluginError):
            P.install_from_zip(self.blob, "preview", HOST, pid=PID)

    def test_download_rechecks_record_and_cleans_up(self):
        release = self.check()
        def intervening_install(url, timeout):
            self.put()
            return self.blob
        with self.assertRaisesRegex(P.PluginError, "改变"):
            P.install_release(release, HOST, PID, None, opener=intervening_install)
        before = P.installed(PID)
        for sample in (b"", b"X"+self.blob[1:], self.blob+b"z"):
            with self.assertRaises(P.PluginError):
                P.install_release(release, HOST, PID, before, opener=lambda *args:sample)
        self.assertEqual(P.installed(PID), before)
        with self.assertRaises(P.PluginError):
            self.put(host="2.0.0")
        self.assertFalse(list(self.rec.parent.glob(".install-*")))

    def test_version_entry_and_payload_validation_before_replacing(self):
        before = self.put()
        for bad in (self.package("1.0.1"), self.package(id="wrong"), self.package(api=2),
                    self.package(min_host="9.0.0"), self.package(min_host="later"),
                    self.package(entry="other_plugin"), self.package(extra={"../other": b""}),
                    self.package(extra={"other.py": b""}),
                    self.package(extra={PID+"_plugin/bad.py": b"def foo("}),
                    self.package(extra={PID+"_plugin/__INIT__.py": b""})):
            with self.assertRaises((P.PluginError, SyntaxError)):
                self.put(bad)
            self.assertEqual(P.installed(PID), before)
            self.assertFalse(P.needs_repair(PID, before))

    def test_same_version_damage_repair_and_untrusted_marker(self):
        record = self.put()
        self.entry.write_text("VERSION = '0'")
        self.assertTrue(P.needs_repair(PID, record))
        with self.assertRaises(P.PluginError):
            P.load(PID)
        self.assertNotIn(PID+"_plugin", sys.modules)
        self.assertFalse(P.needs_repair(PID, self.put()))
        self.assertFalse(P.display_ready(PID, dict(record, source="local")))
        self.assertFalse(P.display_ready(PID, dict(record, id="wrong")))
        self.assertFalse(P.display_ready(PID, dict(record, sha256=None)))
        self.assertFalse(P.display_ready(PID, dict(record, version="data")))

    def test_legacy_offline_open_then_unpinned_upgrade_keeps_data_and_session(self):
        first = self.put()
        data = self.rec.parent / "data"
        data.mkdir()
        (data / "keep").write_bytes(b"saved")
        legacy = dict(first, source="preview")
        tree = legacy.pop("tree_sha256")
        self.rec.write_text(json.dumps(legacy))
        with patch.dict(P.LEGACY_INSTALLS, {PID:("1.0.0", first["sha256"], tree)}):
            old = self.rec.read_bytes()
            self.assertTrue(P.display_ready(PID, legacy))
            self.assertFalse(P.display_ready(PID, dict(legacy, sha256="f"*64)))
            self.assertFalse(P.needs_repair(PID, legacy))
            self.assertEqual(P.load(PID).VERSION, "1.0.0")
            self.assertEqual(old, self.rec.read_bytes())
            record = self.put(self.package("3.2.1"), "3.2.1")
        self.assertTrue(P.display_ready(PID, record))
        self.assertTrue(P.restart_required(PID, record))
        self.assertEqual((data/"keep").read_bytes(), b"saved")
        with self.assertRaisesRegex(P.PluginError, "重新启动"):
            P.load(PID)
        sys.modules.pop(PID+"_plugin")
        self.assertEqual(P.load(PID).VERSION, "3.2.1")
        self.assertTrue(P.uninstall(PID))
        self.assertEqual((data/"keep").read_bytes(), b"saved")


    def test_import_reuses_verified_source_without_searching_other_files(self):
        self.put()
        meta_path = tuple(sys.meta_path)
        original = P._verify_display_directory
        def checked(pid, record, root):
            files = original(pid,record,root)
            self.entry.write_text("VERSION = 'stale'")
            return files
        with patch.object(P,"_verify_display_directory",side_effect=checked):
            package = P.load(PID)
            self.assertEqual(package.VERSION,"1.0.0")
        self.assertEqual(tuple(sys.meta_path),meta_path)
        self.assertFalse(list(self.entry.parent.rglob("*.pyc")))
        self.assertFalse(package.__path__)
        with self.assertRaises(P.PluginError):
            P.load(PID)

    def test_display_import_error_removes_loader_and_partial_entry(self):
        name = PID+"_plugin"
        loader = P._DisplayLoader(name,self.root,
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

    def test_tick_and_screen_change_only_for_known_displays(self):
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
        with patch.object(P,"DISPLAY_PLUGINS",[{"id":p} for p in ("touchstage","touchink","touchport")]):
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
        with patch.object(P,"DISPLAY_PLUGINS",[meta,{"id":"touchink","name":"屏幕批注"}]):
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
        with patch.object(P,"DISPLAY_PLUGINS",[{"id":p} for p in ("touchtrace","touchink")]):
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
    def test_manual_check_is_read_only_and_independent_per_project(self):
        installed = {"touchstage": "0.9.0", "touchkeys": "0.1.2", "touchink": "0.4.0",
                     "custom": "0.1.0"}
        def query(pid):
            if pid == "touchink":
                raise TimeoutError()
            return dict(ok=True, version="v" + installed[pid])
        with (patch.object(P, "installed", side_effect=installed.get),
              patch.object(P, "check", side_effect=query) as request,
              patch.object(P, "download") as download):
            ids = P.installed_projects()
            self.assertEqual(set(ids), {"touchstage", "touchkeys", "touchink"})
            self.assertEqual(P.check_projects(ids),
                             {"touchstage":"v0.9.0", "touchkeys":"v0.1.2", "touchink":None})
            self.assertEqual(request.call_count, 3)
            download.assert_not_called()

    def test_independent_repositories(self):
        names = ["TouchPort", "TouchInk", "TouchStage", "TouchTrace", "TouchView",
                 "TouchProof", "TouchMeasure"]
        self.assertEqual([m["brand"] for m in P.DISPLAY_PLUGINS], names)
        with patch.object(P, "local_plugins", return_value=[]):
            ids = P.plugin_ids()
        self.assertEqual(len(ids), len(set(ids)))
        for name in names:
            pid = name.lower()
            self.assertIn(pid, ids)
            meta = P.get(pid)
            self.assertEqual(meta["repo"], "InYvn/" + name)
            self.assertEqual(meta["entry"], pid + "_plugin")
            self.assertFalse(set(meta) & {"version","sha256","files","asset"})
            response = dict(tag_name="v1.4.9", body=f"{pid}-plugin-1.4.9.zip sha256: " + "1"*64,
                            assets=[dict(name=f"{pid}-plugin-1.4.9.zip", size=999,
                                         browser_download_url=f"https://github.com/InYvn/{name}/releases/download/v1.4.9/{pid}-plugin-1.4.9.zip")])
            opener = Mock(return_value=json.dumps(response))
            self.assertTrue(P.check(pid, opener=opener)["ok"])
            opener.assert_called_once_with(f"https://api.github.com/repos/InYvn/{name}/releases/latest", P.API_TIMEOUT)

    def test_gallery_entries_fit_offscreen_preview(self):
        import plugin_icons
        for meta in P.DISPLAY_PLUGINS:
            key = meta["id"]
            for index,lo,hi in ((plugin_icons.ICONS,192,192),(plugin_icons.LARGE,360,800)):
                raw = base64.b64decode(index[key],validate=True)
                self.assertEqual(raw[:8],b"\x89PNG\r\n\x1a\n",key)
                width = int.from_bytes(raw[16:20],"big")
                self.assertTrue(lo<=width<=hi,(key,width))


if __name__ == "__main__":
    unittest.main()
