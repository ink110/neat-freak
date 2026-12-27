"""History tests operate on disposable files, never actual Spotlight data."""

import datetime
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

if __package__:
    from . import review_history as rh
else:
    import review_history as rh


def mdls(*values, code=0):
    return SimpleNamespace(returncode=code, stdout=b"\x00".join(values))


class HistoryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.file = self.root / "示例 笔记.md"
        self.file.write_text("synthetic")
        os.utime(self.file, (942000000, 940000000))
        command = patch.object(rh.subprocess, "run", return_value=mdls(b"-"))
        self.cmd = command.start()
        self.addCleanup(command.stop)
        platform = patch.object(rh.sys, "platform", "darwin")
        platform.start()
        self.addCleanup(platform.stop)

    def test_metadata_only_no_atime_or_ctime_fallback(self):
        s = self.file.stat()
        with patch.object(Path, "open", side_effect=AssertionError("no content reads")):
            row = rh.histories([self.file])[str(self.file)]
        self.assertEqual(row["created"], getattr(s, "st_birthtime", None))
        self.assertEqual(row["modified"], s.st_mtime)
        self.assertIsNone(row["lastUsed"])
        self.assertNotIn(s.st_atime, [x["time"] for x in row["events"]])
        self.assertIn("没有", row["usageNote"])

    def test_batch_alignment_timezone_and_no_duplicate_query(self):
        date = b"2025-01-01 08:00:00 +0800"
        expected = datetime.datetime(
            2025, 1, 1, tzinfo=datetime.timezone.utc
        ).timestamp()
        self.cmd.return_value = mdls(date, b"-")
        rows = rh.histories([self.file, self.root, str(self.file)])
        self.assertEqual(rows[str(self.file)]["lastUsed"], expected)
        self.assertIsNone(rows[str(self.root)]["lastUsed"])
        self.cmd.assert_called_once()
        self.assertEqual(
            self.cmd.call_args.args[0][-2:], [str(self.file), str(self.root)]
        )
        self.assertEqual(self.cmd.call_args.args[0][0], "/usr/bin/mdls")
        self.assertLessEqual(self.cmd.call_args.kwargs["timeout"], 2)
        ev = rows[str(self.file)]["events"]
        self.assertTrue(any(e["source"].startswith("Spotlight") for e in ev))
        self.assertEqual(ev, sorted(ev, key=lambda x: -x["time"]))

    def test_creation_second_is_not_proof_of_user_opening(self):
        birth = getattr(self.file.stat(), "st_birthtime", None)
        if birth is None:
            self.skipTest("birth time unavailable")
        date = datetime.datetime.fromtimestamp(birth, datetime.timezone.utc)
        self.cmd.return_value = mdls(
            date.strftime("%Y-%m-%d %H:%M:%S %z").encode("ascii")
        )
        row = rh.histories([self.file])[str(self.file)]
        self.assertEqual(row["lastUsed"], int(birth))
        self.assertIn("不能证明", row["usageNote"])

    def test_missing_spotlight_and_unsupported_platform(self):
        self.cmd.side_effect = FileNotFoundError()
        row = rh.histories([self.file])[str(self.file)]
        self.assertIsNone(row["lastUsed"])
        self.cmd.reset_mock()
        with patch.object(rh.sys, "platform", "linux"):
            row = rh.histories([self.file])[str(self.file)]
        self.assertIsNone(row["lastUsed"])
        self.cmd.assert_not_called()

    def test_missing_protected_and_linked_paths(self):
        link = self.root / "link"
        link.symlink_to(self.root)
        secret = self.root / ".env"
        secret.touch()
        paths = [link, link / self.file.name, self.root / "gone", secret]
        values = rh.histories(paths)
        self.assertEqual(len(values), len(paths))
        self.cmd.assert_not_called()
        self.assertEqual(values[str(link)]["modified"], link.lstat().st_mtime)
        for path in paths[1:]:
            self.assertEqual(values[str(path)]["events"], [])

    def test_nested_evidence_and_no_folder_last_use_inference(self):
        nested = self.root / "深层"
        nested.mkdir()
        files = {
            str(nested / "稿件.md"): {"mtime": 10},
            str(nested / "定稿.pdf"): {"mtime": 20},
            str(nested / ".git" / "SECRET"): {"mtime": 80},
            str(nested / "构建"): {"mtime": 90, "metadata_only": True},
            str(nested / ".env"): {"mtime": 100},
        }
        self.cmd.return_value = mdls(b"-", b"-")
        with patch.object(
            Path, "iterdir", side_effect=AssertionError("no directory scan")
        ):
            rows = rh.histories([self.root, nested], files)
        for row in rows.values():
            self.assertIsNone(row["lastUsed"])
            timestamp = [e for e in row["events"] if "定稿.pdf" in e["text"]]
            self.assertEqual([x["time"] for x in timestamp], [20])

    def test_short_or_bad_response_cannot_shift_dates(self):
        self.cmd.side_effect = [
            mdls(b"2020-01-01 00:00:00 +0000"),
            mdls(b"missing", code=1),
            mdls(b"2022-01-01 00:00:00 +0000"),
        ]
        rows = rh.histories([self.file, self.root])
        self.assertIsNone(rows[str(self.file)]["lastUsed"])
        self.assertEqual(rows[str(self.root)]["lastUsed"], 1640995200)
        self.assertIsNone(rh._parse_date(b"invalid"))

    def test_query_cutoff(self):
        self.cmd.side_effect = subprocess.TimeoutExpired("mdls", 2)
        row = rh.histories([self.file])[str(self.file)]
        self.assertIsNone(row["lastUsed"])
        self.assertIn("超时", row["usageNote"])
        self.cmd.reset_mock()
        with patch.object(rh, "_BUDGET", 0):
            row = rh.histories([self.file])[str(self.file)]
        self.cmd.assert_not_called()
        self.assertIsNone(row["lastUsed"])

    def test_external_change_or_replacement(self):
        records = {str(self.file): {"stamp": [0] * 6}}
        row = rh.histories([self.file], records)[str(self.file)]
        self.assertIsNone(row["lastUsed"])
        self.cmd.assert_not_called()

        def changed(*args, **kwargs):
            self.file.write_text("changed file")
            return mdls(b"2025-01-01 00:00:00 +0000")

        self.cmd.side_effect = changed
        row = rh.histories([self.file])[str(self.file)]
        self.assertIsNone(row["lastUsed"])
        self.assertIn("变化", row["usageNote"])


if __name__ == "__main__":
    unittest.main()
