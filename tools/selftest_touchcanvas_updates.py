"""Offline upgrade contract between the host and the independent TouchCanvas repo."""
import hashlib
from email.message import Message
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import dptouch_plugin as plug

PID = 'touchcanvas'
API = 'https://api.github.com/repos/InYvn/TouchCanvas/releases/latest'
NAME = 'touchcanvas-plugin-0.1.3.zip'
ASSET = 'https://github.com/InYvn/TouchCanvas/releases/download/v0.1.3/' + NAME


class TouchCanvasUpdate(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        env = patch.dict(os.environ, DPTOUCH_PLUGINS_DIR=tmp.name)
        env.start()
        self.addCleanup(env.stop)

    def package(self, version, host='2.3.0'):
        target = self.base / ('fixture-' + version + '.zip')
        with zipfile.ZipFile(target, 'w') as z:
            z.writestr('plugin.json', json.dumps(dict(id=PID, api=1, version=version,
                           entry='touchcanvas_plugin', min_host=host)))
            z.writestr('touchcanvas_plugin/__init__.py', '')
        return target

    def release(self, digest, **overrides):
        release = dict(tag_name='v0.1.3', body=f'{NAME} sha256: {digest}',
                       assets=[dict(name=NAME, browser_download_url=ASSET, size=1024)])
        release.update(overrides)
        def open_release(url, timeout):
            self.assertEqual(url, API)
            return json.dumps(release)
        return plug.check(PID, opener=open_release)

    def test_catalog_explicitly_owns_source(self):
        self.assertEqual(plug.get(PID)['repo'], 'InYvn/TouchCanvas')
        self.assertEqual(sum(p['id'] == PID for p in plug.registry()), 1)

    def test_no_published_release_has_clear_feedback(self):
        def missing(url, timeout):
            raise HTTPError(url, 404, 'Not Found', Message(), None)
        res = plug.check(PID, opener=missing)
        self.assertFalse(res['ok'])
        self.assertIn('暂无正式发布', res['why'])

    def test_mismatched_asset_and_missing_hash_are_not_updates(self):
        self.assertFalse(self.release('a' * 64, tag_name='v0.1.4')['ok'])
        self.assertFalse(self.release('a' * 64, body='')['ok'])

    def test_existing_local_install_upgrades_without_losing_notes(self):
        plug.install_from_zip(self.package('0.1.2'), 'local', '2.3.0', pid=PID)
        self.assertNotIn(PID, plug.local_plugins())
        note = Path(plug.plugin_root(PID)) / 'data' / 'library.json'
        note.parent.mkdir()
        note.write_bytes(b'existing notes')
        new = self.package('0.1.3')
        blob = new.read_bytes()
        res = self.release(hashlib.sha256(blob).hexdigest())
        self.assertTrue(res['ok'], res)
        self.assertTrue(plug.is_newer(res['version'], (plug.installed(PID) or {})['version']))
        dest = self.base / NAME
        plug.download(res['url'], dest, res['sha256'], opener=lambda url, timeout: blob)
        with self.assertRaises(plug.PluginError):
            plug.install_from_zip(dest, res['page'], '2.3.0', pid=PID, expected_version='v0.1.4')
        self.assertEqual((plug.installed(PID) or {})['version'], '0.1.2')
        plug.install_from_zip(dest, res['page'], '2.3.0', pid=PID,
                              sha256=res['sha256'], expected_version=res['version'])
        self.assertEqual((plug.installed(PID) or {})['version'], '0.1.3')
        self.assertEqual(note.read_bytes(), b'existing notes')

    def test_uninstall_and_reinstall_keep_library_and_attachments(self):
        plug.install_from_zip(self.package('0.1.2'), 'local', '2.3.0', pid=PID)
        root = Path(plug.plugin_root(PID))
        data = root / 'data'
        (data / 'images').mkdir(parents=True)
        note = data / 'library.json'
        note.write_bytes(b'notes')
        image = data / 'images' / 'drawing.png'
        image.write_bytes(b'drawing')
        self.assertTrue(plug.uninstall(PID))
        self.assertIsNone(plug.installed(PID))
        self.assertFalse((root / 'installed.json').exists())
        self.assertFalse((root / '0.1.2').exists())
        self.assertTrue(plug.uninstall(PID))
        plug.install_from_zip(self.package('0.1.3'), 'local', '2.3.0', pid=PID)
        self.assertEqual(note.read_bytes(), b'notes')
        self.assertEqual(image.read_bytes(), b'drawing')

    def test_version_cannot_replace_sdk_data(self):
        with self.assertRaises(plug.PluginError):
            plug.install_from_zip(self.package('data'), 'local', '2.3.0', pid=PID)
        root = Path(plug.plugin_root(PID))
        (root / 'data').mkdir()
        (root / 'installed.json').write_text('{"version":"data"}')
        self.assertFalse(plug.uninstall(PID))
        self.assertTrue((root / 'data').is_dir())


if __name__ == '__main__':
    unittest.main()
