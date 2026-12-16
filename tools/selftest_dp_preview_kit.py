"""Kit assembly checks using disposable plugin archives. No installation or GUI."""
from pathlib import Path
import plistlib
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile, ZipInfo

import package_dp_preview as kit


class PreviewKit(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.items = kit.packages.builds()
        for meta, blob in self.items:
            (self.root / meta["asset"]).write_bytes(blob)
        artifacts = patch.object(kit, "ARTIFACTS", self.root)
        artifacts.start()
        self.addCleanup(artifacts.stop)

    def data(self):
        return kit.contents(self.items, "0.1.2", "Mac · arm64", "a"*40, "b"*64)

    def test_only_distributed_files_and_digests(self):
        (self.root / "private.mdpnotes").write_bytes(b"personal")
        (self.root / "private.pdf").write_bytes(b"%PDF-personal")
        (self.root / "extra-plugin-0.1.zip").write_bytes(b"other")
        data = self.data()
        guide = data["先读我.txt"].decode()
        self.assertIn("Mac · arm64", guide)
        self.assertIn("0.1.2", guide)
        self.assertIn("a"*40, guide)
        self.assertIn("b"*64, guide)
        self.assertIn("此包只包含 Mac 端", guide)
        self.assertIn("docs/dp-in-exercises.txt", data)
        self.assertIn("a"*40, data["tablet/README.md"].decode())
        self.assertEqual({s for s in data if s.endswith((".mdpnotes", ".mdpboard", ".mdpproof",".pdf"))},
                         set(kit.SAMPLES))
        self.assertEqual({s for s in data if s.endswith(".pdf")},
                         {"assets/plugin-previews/沿江漫步-A.pdf","assets/plugin-previews/沿江漫步-B.pdf"})
        for sample in kit.SAMPLES:
            if sample.endswith(".pdf"):
                self.assertTrue(data[sample].startswith(b"%PDF-"))
        self.assertEqual({s for s in data if s.endswith(".zip")},
                         {"Plugins/" + m["asset"] for m, _ in self.items})
        for meta, blob in self.items:
            self.assertIn(meta["asset"], guide)
            self.assertEqual(kit.digest(data["Plugins/" + meta["asset"]]), meta["sha256"])
        manifest = data.pop("Plugins.sha256").decode().splitlines()
        self.assertEqual(len(manifest), len(data))
        for line in manifest:
            digest, filename = line.split("  ", 1)
            self.assertEqual(kit.digest(data.pop(filename)), digest)
        self.assertFalse(data)

    def test_combined_kit_pairs_app_and_tablet_only(self):
        module = self.root / "mipad-dp-touch-module-v2.5.0.zip"
        files = {"module.prop": b"version=2.5.0", "customize.sh": b"installer",
                 "lib/fullsplit-v4.so": b"legacy"}

        def write(source):
            with ZipFile(module, "w") as archive:
                for name in sorted(source):
                    info = ZipInfo(name)
                    info.external_attr = kit.tablet.file_mode(name) << 16
                    archive.writestr(info, source[name])

        write(files)
        with patch.object(kit.tablet, "module_files", return_value=("2.5.0", files)) as expected:
            data = kit.contents(self.items, "2.5.0", "Mac · arm64", None, "0"*64, module)
            path = "tablet/" + module.name
            self.assertEqual(data[path], module.read_bytes())
            self.assertIn(kit.digest(data[path]) + "  " + path, data["Plugins.sha256"].decode())
            self.assertIn(path, data["先读我.txt"].decode())
            self.assertIn("无需打开模块页", data["先读我.txt"].decode())
            for meta, blob in self.items:
                self.assertEqual(data["Plugins/" + meta["asset"]], blob)
                self.assertIn(meta["version"], meta["asset"])
            with self.assertRaises(ValueError):
                kit.module_bytes(module, "2.4.1")
            expected.return_value = ("2.4.1", files)
            with self.assertRaises(ValueError):
                kit.module_bytes(module, "2.5.0")
            expected.return_value = ("2.5.0", files)
            for changed in ({"customize.sh": b"outdated"}, {"extra": b"private"}):
                write({**files, **changed})
                with self.assertRaises(ValueError):
                    kit.module_bytes(module, "2.5.0")

    def test_stale_zip_and_symlink(self):
        meta, blob = self.items[-1]
        path = self.root / meta["asset"]
        path.write_bytes(blob[:-1] + b"x")
        with self.assertRaises(ValueError):
            self.data()
        path.unlink()
        original = self.root / "other.zip"
        original.write_bytes(blob)
        path.symlink_to(original)
        with self.assertRaises(ValueError):
            self.data()

    def test_host_must_match_actual_catalog(self):
        catalog = kit.packages.CATALOG.read_bytes()
        info = self.root / "Contents/Info.plist"
        info.parent.mkdir()
        fields = dict(CFBundleIdentifier="io.github.inyvn.xiaomi-dptouch",
                      CFBundleExecutable="MipadDPTouch", CFBundleShortVersionString="2.5.0",
                      CFBundleVersion="2.5.0")
        with patch.object(kit.subprocess, "run") as verify:
            for expected in (None, "0"*64, kit.digest(catalog)):
                if expected:
                    fields["DPPreviewCatalogSHA256"] = expected
                info.write_bytes(plistlib.dumps(fields))
                if expected == kit.digest(catalog):
                    self.assertEqual(kit.verify_host(self.root, catalog), "2.5.0")
                else:
                    with self.assertRaises(ValueError):
                        kit.verify_host(self.root, catalog)
            self.assertEqual(verify.call_count, 3)
            self.assertTrue(verify.call_args.kwargs["check"])
            fields["CFBundleVersion"] = "2.4.1"
            info.write_bytes(plistlib.dumps(fields))
            with self.assertRaises(ValueError):
                kit.verify_host(self.root, catalog)

    def test_no_implicit_document_export(self):
        (self.root / "docs").mkdir()
        (self.root / "LICENSE").touch()
        guide = self.root / kit.GUIDES[0]
        with patch.object(kit, "ROOT", self.root):
            for link in ("../../personal.png", "../assets/plugin-previews/private.mdpnotes",
                         "../assets/plugin-previews/private.pdf",
                         "../assets/dp-no-file.png", "file:///tmp/local.jpg"):
                guide.write_text("[link](%s)" % link)
                with self.assertRaises(ValueError):
                    kit.documents(None)
            for revision in ("HEAD", "../build", "f"*7, "f"*41):
                with self.assertRaises(ValueError):
                    kit.publish(self.root, revision)


if __name__ == "__main__":
    unittest.main()
