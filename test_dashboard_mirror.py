import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from mirror_dashboard import mirror, STATIC_JSON, STATIC_ASSETS, OTHER

class DashboardMirrorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.paths = [Path(self.temp.name) / name for name in ("static", "signals", "adaptive", "trend", "independent", "private")]
        for path in self.paths: path.mkdir()
        static, signals, adaptive, trend, independent, _ = self.paths
        for name, keys in STATIC_JSON.items():
            self.put(static / name, json.dumps(dict.fromkeys(keys, [] )).encode())
        for name in STATIC_ASSETS:
            self.put(static / name, b"\x89PNG\r\n\x1a\nfixture" if name.endswith(".png") else b"{}" if name.endswith(".webmanifest") else b"fixture")
        for root, name in zip((signals, adaptive, trend, independent), OTHER):
            self.put(root / name, json.dumps(dict.fromkeys(OTHER[name], [])).encode())

    def put(self, path, blob):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(blob)

    def test_exact_copy_and_repeated_run(self):
        self.assertEqual(mirror(*self.paths)["assets"], len(STATIC_JSON)+len(STATIC_ASSETS)+len(OTHER))
        target = self.paths[-1] / "dashboard"
        manifest = json.loads((target / "manifest.json").read_text())
        for name, info in manifest.items():
            blob = (target / name).read_bytes()
            self.assertEqual(info["sha256"], hashlib.sha256(blob).hexdigest())
            self.assertEqual(info["bytes"], len(blob))
        self.assertEqual((target / "static" / "index.html").read_bytes(), (self.paths[0] / "index.html").read_bytes())
        self.assertEqual(mirror(*self.paths)["changed"], 0)

    def test_missing_source_no_write(self):
        (self.paths[0] / "sector-performance.json").unlink()
        with self.assertRaises(ValueError): mirror(*self.paths)
        self.assertFalse((self.paths[-1] / "dashboard").exists())

    def test_invalid_shape_no_write(self):
        self.put(self.paths[0] / "etf-catalog.json", b"{}")
        with self.assertRaises(ValueError): mirror(*self.paths)
        self.assertFalse((self.paths[-1] / "dashboard").exists())

    def test_symlink_source_no_write(self):
        path = self.paths[0] / "index.html"
        path.unlink()
        path.symlink_to(self.paths[0] / "v4.html")
        with self.assertRaises(ValueError): mirror(*self.paths)
        self.assertFalse((self.paths[-1] / "dashboard").exists())

    def test_unsafe_destination_no_write(self):
        (self.paths[-1] / "dashboard").symlink_to(self.paths[0], target_is_directory=True)
        with self.assertRaises(ValueError): mirror(*self.paths)
        self.assertFalse((self.paths[0] / "manifest.json").exists())
