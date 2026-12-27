"""Kit assembly checks with no bundled plugin archives. No installation or GUI."""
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
        artifacts = patch.object(kit, "ARTIFACTS", self.root)
        artifacts.start()
        self.addCleanup(artifacts.stop)

    def data(self):
        return kit.contents("0.1.2", "Mac · arm64", "a"*40, "b"*64)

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
        self.assertTrue({"audio/README.md", "audio/mic/README.md", "docs/dp-in-microphone.md"} <= data.keys())
        self.assertFalse(any(s.endswith((".dex", ".so", ".jar")) for s in data))
        self.assertIn("a"*40, data["tablet/README.md"].decode())
        self.assertEqual({s for s in data if s.endswith((".mdpnotes", ".mdpboard", ".mdpproof",".pdf"))},
                         set(kit.SAMPLES))
        self.assertEqual({s for s in data if s.endswith(".pdf")},
                         {"assets/plugin-previews/沿江漫步-A.pdf","assets/plugin-previews/沿江漫步-B.pdf"})
        for sample in kit.SAMPLES:
            if sample.endswith(".pdf"):
                self.assertTrue(data[sample].startswith(b"%PDF-"))
        self.assertFalse(any(s.endswith(".zip") or s.startswith("Plugins/") for s in data))
        self.assertIn("下载并安装", guide)
        self.assertNotIn("导入 ZIP", guide)
        manifest = data.pop("SHA256SUMS").decode().splitlines()
        self.assertEqual(len(manifest), len(data))
        for line in manifest:
            digest, filename = line.split("  ", 1)
            self.assertEqual(kit.digest(data.pop(filename)), digest)
        self.assertFalse(data)

    def test_preview_filenames_are_portable(self):
        folder = self.root / "Preview"
        folder.mkdir()
        archive = self.root / "preview.zip"
        with ZipFile(archive, "w") as z:
            z.writestr("Preview/Test.app/Contents/app", b"unchanged")
        docs = self.data()
        kit.append_documents(archive, folder, docs)
        with ZipFile(archive) as z:
            self.assertEqual(z.read("Preview/Test.app/Contents/app"), b"unchanged")
            for name, blob in docs.items():
                info = z.getinfo("Preview/" + name)
                self.assertEqual(z.read(info), blob)
                if not name.isascii():
                    self.assertTrue(info.flag_bits & 0x800)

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
            data = kit.contents("2.5.0", "Mac · arm64", None, "0"*64, module)
            path = "tablet/" + module.name
            self.assertEqual(data[path], module.read_bytes())
            self.assertIn(kit.digest(data[path]) + "  " + path, data["SHA256SUMS"].decode())
            self.assertIn(path, data["先读我.txt"].decode())
            self.assertIn("无需打开模块页", data["先读我.txt"].decode())
            self.assertIn("自动提供 USB 麦克风", data["先读我.txt"].decode())
            self.assertIn("自动开麦默认关闭", data["先读我.txt"].decode())
            self.assertNotIn("选择带麦克风的模式", data["先读我.txt"].decode())
            self.assertEqual([s for s in data if s.endswith(".zip")], [path])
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

    def test_ignores_stale_plugin_files_and_links(self):
        before = self.data()
        path = self.root / "touchink-plugin-0.4.0.zip"
        path.write_bytes(b"unrelated")
        self.assertEqual(before, self.data())
        (self.root / "touchport-plugin-0.3.2.zip").symlink_to(path)
        self.assertEqual(before, self.data())

    def test_host_must_match_actual_registry(self):
        registry = kit.REGISTRY.read_bytes()
        info = self.root / "Contents/Info.plist"
        info.parent.mkdir()
        fields = dict(CFBundleIdentifier="io.github.inyvn.xiaomi-dptouch",
                      CFBundleExecutable="MipadDPTouch", CFBundleShortVersionString="2.5.0",
                      CFBundleVersion="2.5.0")
        with patch.object(kit.subprocess, "run") as verify:
            for expected in (None, "0"*64, kit.digest(registry)):
                if expected:
                    fields["DPPluginRegistrySHA256"] = expected
                info.write_bytes(plistlib.dumps(fields))
                if expected == kit.digest(registry):
                    self.assertEqual(kit.verify_host(self.root, registry), "2.5.0")
                else:
                    with self.assertRaises(ValueError):
                        kit.verify_host(self.root, registry)
            self.assertEqual(verify.call_count, 3)
            self.assertTrue(verify.call_args.kwargs["check"])
            fields["CFBundleVersion"] = "2.4.1"
            info.write_bytes(plistlib.dumps(fields))
            with self.assertRaises(ValueError):
                kit.verify_host(self.root, registry)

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
