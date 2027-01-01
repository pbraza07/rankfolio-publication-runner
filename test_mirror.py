import json
import tempfile
from pathlib import Path
import unittest
from mirror_published import mirror

class MirrorTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.market, self.signals, self.target = [Path(temp.name)/x for x in ("market", "signals", "target")]
        for d in (self.market, self.signals, self.target):
            d.mkdir()
        self.put(self.market/"market.json", {"stocks":{"X":{}}, "funds":{"Y":{}}, "groups":[1,2,3], "updated":"Dec 29, 2026 12:00:00 PM EST"})
        self.put(self.signals/"entry-performance.json", {"rows":[], "updatedAt":20})
        self.put(self.signals/"scorecards.json", {"X":{"5M":{"time":20}}})
        self.put(self.signals/"recent.json", [{"time":20}])
        for name in ("X","Y"):
            self.put(self.market/"charts"/f"{name}.json", {"series":{}})
        self.put(self.market/"funds"/"Y.json", {"holdings":[]})
    def put(self, path, value):
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(json.dumps(value, indent=2))
    def run_mirror(self):
        return mirror(self.market,self.signals,self.target)
    def test_complete_and_exact(self):
        self.assertEqual(self.run_mirror(), {"stocks":1,"funds":1,"files":7,"changed":7})
        self.assertEqual((self.target/"charts/X.json").read_bytes(), (self.market/"charts/X.json").read_bytes())
        self.assertEqual(self.run_mirror()["changed"],0)
    def test_missing_asset_no_write(self):
        (self.market/"charts/X.json").unlink()
        with self.assertRaises(ValueError): self.run_mirror()
        self.assertEqual(list(self.target.iterdir()),[])
    def test_bad_symbol_no_write(self):
        p=self.market/"market.json"; d=json.loads(p.read_text()); d["stocks"]={"../X":{}};self.put(p,d)
        with self.assertRaises(ValueError): self.run_mirror()
        self.assertEqual(list(self.target.iterdir()),[])
    def test_old_publication_no_write(self):
        self.run_mirror()
        self.put(self.signals/"entry-performance.json", {"rows":[],"updatedAt":19})
        with self.assertRaises(ValueError): self.run_mirror()
        self.assertEqual(json.loads((self.target/"entry-performance.json").read_text())["updatedAt"],20)
    def test_wrong_asset_shape_no_write(self):
        self.put(self.market/"funds/Y.json", {"series":{}})
        with self.assertRaises(ValueError): self.run_mirror()
        self.assertEqual(list(self.target.iterdir()),[])
    def add_futures(self):
        p = self.market / "market.json"
        d = json.loads(p.read_text())
        d["futures"] = {r: {"history": {}} for r in ("ES", "YM", "NQ")}
        self.put(p, d)
        for root in d["futures"]:
            self.put(self.market / "charts" / (root + "=F.json"), {"series": {"1M": [[1, 100], [2, 101]]}})

    def test_futures_are_copied_exactly(self):
        self.add_futures()
        self.assertEqual(self.run_mirror()["files"], 10)
        for root in ("ES", "YM", "NQ"):
            rel = Path("charts") / (root + "=F.json")
            self.assertEqual((self.target / rel).read_bytes(), (self.market / rel).read_bytes())
        self.assertEqual(self.run_mirror()["changed"], 0)

    def test_missing_futures_chart_no_write(self):
        self.add_futures()
        (self.market / "charts" / "ES=F.json").unlink()
        with self.assertRaises(ValueError):
            self.run_mirror()
        self.assertEqual(list(self.target.iterdir()), [])

    def test_unsupported_future_no_write(self):
        self.add_futures()
        p = self.market / "market.json"
        d = json.loads(p.read_text())
        d["futures"]["../unsafe"] = {}
        self.put(p, d)
        with self.assertRaises(ValueError):
            self.run_mirror()
        self.assertEqual(list(self.target.iterdir()), [])

    def test_missing_signal_no_write(self):
        (self.signals/"recent.json").unlink()
        with self.assertRaises(ValueError): self.run_mirror()
        self.assertEqual(list(self.target.iterdir()),[])
if __name__ == "__main__":
    unittest.main()
