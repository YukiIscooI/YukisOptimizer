import csv
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import optimizer_tools as tools


class ToolTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name).resolve()

    def tearDown(self):
        self.temp.cleanup()

    def test_settings_defaults_for_invalid_data(self):
        self.assertEqual(tools.normalize_settings(None), tools.DEFAULT_SETTINGS)
        self.assertEqual(tools.normalize_settings({"opacity": "bad", "animations": "no"}), tools.DEFAULT_SETTINGS)

    def test_settings_clamped(self):
        self.assertEqual(tools.normalize_settings({"opacity": 0})["opacity"], 85)
        self.assertEqual(tools.normalize_settings({"opacity": 1000})["opacity"], 100)
        self.assertFalse(tools.normalize_settings({"animations": False})["animations"])

    def test_settings_roundtrip(self):
        with patch.object(tools, "APP_DIR", self.root):
            tools.save_settings({"opacity": 90, "live_metrics": False})
            self.assertEqual(tools.load_settings()["opacity"], 90)
            self.assertFalse(tools.load_settings()["live_metrics"])
            self.assertFalse((self.root / "settings.tmp").exists())

    def test_settings_bad_json(self):
        (self.root / "settings.json").write_text("broken", encoding="utf-8")
        with patch.object(tools, "APP_DIR", self.root):
            self.assertEqual(tools.load_settings(), tools.DEFAULT_SETTINGS)

    def make_files(self):
        (self.root / "a.txt").write_bytes(b"abc")
        (self.root / "b.txt").write_bytes(b"abc")
        (self.root / "c.txt").write_bytes(b"xyz")
        (self.root / "empty").touch()
        return tools.folder_scan(self.root)

    def test_folder_totals(self):
        report = self.make_files()
        self.assertEqual(report["bytes"], 9)
        self.assertEqual(len(report["files"]), 4)
        self.assertFalse(report["limited"])

    def test_folder_scan_bound(self):
        self.make_files()
        self.assertTrue(tools.folder_scan(self.root, limit=1)["limited"])

    def test_folder_symlinks_skipped(self):
        self.make_files()
        try:
            (self.root / "alias").symlink_to(self.root / "a.txt")
            (self.root / "loop").symlink_to(self.root, target_is_directory=True)
        except OSError:
            self.skipTest("Symlink privileges not available")
        self.assertEqual(len(tools.folder_scan(self.root)["files"]), 4)

    def test_folder_file_rejected(self):
        path = self.root / "a.txt"
        path.write_bytes(b"abc")
        with self.assertRaises(ValueError):
            tools.folder_scan(path)

    def test_sha256(self):
        path = self.root / "a.txt"
        path.write_bytes(b"abc")
        self.assertEqual(tools.file_sha256(path), "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")

    def test_hash_size_limit(self):
        path = self.root / "a.txt"
        path.write_bytes(b"abc")
        with self.assertRaises(ValueError):
            tools.file_sha256(path, max_bytes=2)

    def test_hash_symlink_rejected(self):
        path = self.root / "a.txt"
        path.write_bytes(b"abc")
        link = self.root / "alias"
        try:
            link.symlink_to(path)
        except OSError:
            self.skipTest("Symlink privileges not available")
        with self.assertRaises(ValueError):
            tools.file_sha256(link)

    def test_exact_duplicates(self):
        files = self.make_files()["files"]
        result = tools.duplicate_scan(files)
        self.assertEqual(len(result["groups"]), 1)
        self.assertEqual(len(result["groups"][0]["paths"]), 2)
        self.assertEqual(result["skipped"], 0)
        self.assertEqual(len(list(self.root.iterdir())), 4)

    def test_duplicate_budget(self):
        result = tools.duplicate_scan(self.make_files()["files"], budget=2)
        self.assertEqual(result["groups"], [])
        self.assertEqual(result["skipped"], 3)
        self.assertLessEqual(result["bytes_hashed_budget"], 2)

    def test_changed_duplicate_skipped(self):
        files = self.make_files()["files"]
        (self.root / "a.txt").write_bytes(b"changed")
        result = tools.duplicate_scan(files)
        self.assertEqual(result["groups"], [])
        self.assertEqual(result["skipped"], 1)

    def test_export_json(self):
        path = self.root / "rows.json"
        tools.export_rows(path, [{"name": "example", "size": 3}])
        self.assertEqual(json.loads(path.read_text())[0]["size"], 3)

    def test_csv_formula_neutralized(self):
        path = self.root / "rows.csv"
        tools.export_rows(path, [{"name": "=FORMULA()", "value": "  @example"}])
        with path.open(encoding="utf-8-sig", newline="") as handle:
            row = list(csv.DictReader(handle))[0]
        self.assertEqual(row["name"], "'=FORMULA()")
        self.assertTrue(row["value"].startswith("'"))

    def test_history_limit_and_bad_line(self):
        lines = [json.dumps({"event": str(i)}) for i in range(5)]
        (self.root / "history.jsonl").write_text("bad\n" + "\n".join(lines), encoding="utf-8")
        with patch.object(tools, "APP_DIR", self.root):
            self.assertEqual([x["event"] for x in tools.history_entries(limit=2)], ["3", "4"])

    def test_missing_history(self):
        with patch.object(tools, "APP_DIR", self.root):
            self.assertEqual(tools.history_entries(), [])

    def test_metric_cpu_delta(self):
        sampler = tools.MetricSampler()
        with patch.object(tools, "cpu_counters", side_effect=[(100, 80), (200, 100)]), \
                patch.object(tools, "memory_info", return_value=(100, 25)):
            self.assertIsNone(sampler.sample()["cpu_percent"])
            self.assertEqual(sampler.sample()["cpu_percent"], 80)

    def test_cpu_guest_not_double_counted(self):
        with patch.object(tools.platform, "system", return_value="Linux"), \
                patch.object(Path, "read_text", return_value="cpu 10 20 30 40 5 6 7 8 9 10\n"):
            self.assertEqual(tools.cpu_counters(), (126, 45))

    def test_csv_nested_data(self):
        path = self.root / "rows.csv"
        tools.export_rows(path, [{"details": {"x": 1}}])
        with path.open(encoding="utf-8-sig", newline="") as handle:
            row = list(csv.DictReader(handle))[0]
        self.assertEqual(json.loads(row["details"]), {"x": 1})


if __name__ == "__main__":
    unittest.main()
