import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

import yukis_optimizer as op


class Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name).resolve()
        self.root_patch = patch.object(op, "temp_root", return_value=self.root)
        self.audit_patch = patch.object(op, "audit")
        self.root_patch.start()
        self.audit_patch.start()

    def tearDown(self):
        self.root_patch.stop()
        self.audit_patch.stop()
        self.temp.cleanup()

    def candidate(self, name="old.tmp"):
        path = self.root / name
        path.write_text("temporary payload")
        st = path.stat()
        return {"path": str(path), "size": st.st_size, "mtime_ns": st.st_mtime_ns,
                "inode": st.st_ino, "device": st.st_dev}

    def test_delete_selected(self):
        item = self.candidate()
        self.assertIn("Removed 1", op.clean_files([item]))
        self.assertFalse(Path(item["path"]).exists())

    def test_changed_file_skipped(self):
        item = self.candidate()
        Path(item["path"]).write_text("changed contents and different size")
        self.assertIn("Skipped 1", op.clean_files([item]))
        self.assertTrue(Path(item["path"]).exists())

    def test_outside_root_skipped(self):
        with tempfile.TemporaryDirectory() as external:
            path = Path(external).resolve() / "keep.txt"
            path.write_text("keep")
            st = path.stat()
            item = {"path": str(path), "size": st.st_size, "mtime_ns": st.st_mtime_ns,
                    "inode": st.st_ino, "device": st.st_dev}
            self.assertIn("Skipped 1", op.clean_files([item]))
            self.assertTrue(path.exists())

    def test_symlink_skipped(self):
        item = self.candidate()
        link = self.root / "link.tmp"
        try:
            link.symlink_to(item["path"])
        except OSError:
            self.skipTest("Symlink privileges not available")
        linked = dict(item, path=str(link))
        self.assertIn("Skipped 1", op.clean_files([linked]))
        self.assertTrue(Path(item["path"]).exists())

    def test_scan_recent_excluded(self):
        self.candidate()
        files, limited = op.cleanup_scan()
        self.assertEqual(files, [])
        self.assertFalse(limited)

    def test_scan_old_with_future_clock(self):
        item = self.candidate()
        with patch.object(op.time, "time", return_value=time.time() + 10 * 86400):
            files, limited = op.cleanup_scan()
        self.assertEqual(len(files), 1)
        self.assertEqual(files[0]["path"], item["path"])
        self.assertFalse(limited)

    def test_scan_limit(self):
        self.candidate()
        files, limited = op.cleanup_scan(limit=0)
        self.assertTrue(limited)
        self.assertEqual(files, [])

    @unittest.skipUnless(hasattr(os, "getuid"), "Linux ownership check")
    def test_other_owner_skipped(self):
        item = self.candidate()
        with patch.object(op.os, "getuid", return_value=os.getuid() + 1):
            self.assertIn("Skipped 1", op.clean_files([item]))
        self.assertTrue(Path(item["path"]).exists())

    def test_powershell_quotes(self):
        cmd = op.removal_command({"id": "Example'Package", "kind": "appx"})
        self.assertEqual(cmd, "Remove-AppxPackage -Package 'Example''Package' -ErrorAction Stop")

    def test_native_commands_no_auto_yes(self):
        for kind in ("apt", "dnf", "pacman"):
            cmd = op.removal_command({"id": "example", "kind": kind})
            self.assertNotIn(" -y", cmd)
            self.assertIn(" -- example", cmd)

    def test_report(self):
        self.assertIn("OS:", op.system_report())


if __name__ == "__main__":
    unittest.main()
