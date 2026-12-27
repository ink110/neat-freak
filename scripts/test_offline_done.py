"""Verified report refresh, with simulated actions and disposable reports only."""

import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock

import review_report
import review_server as server


class OfflineDone(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.html = self.root / "整理.html"
        self.manifest = self.root / ".review.json"
        rows = [
            {"id": name, "path": str(self.root / name), "size": 8, "tags": ["main"]}
            for name in ("a", "a/b", "ab", "keep")
        ]
        self.data = {
            "reportId": "sample",
            "items": rows,
            "charts": {},
            "completed": ["ab"],
        }
        self.original = {
            "reportId": "sample",
            "items": {
                row["id"]: {"path": row["path"], "stamp": "example", "locked": ""}
                for row in rows
            },
            "archive": str(self.root),
            "trash": str(self.root),
        }
        review_report.save(self.root, self.data, self.original, self.html.name)
        self.actions = mock.Mock()
        self.plan = [
            {"id": "a", "action": "move", "folder": "样本"},
            {"id": "keep", "action": "keep", "folder": ""},
        ]
        op = {
            "id": "a",
            "action": "move",
            "source": rows[0]["path"],
            "destination": "mock",
        }
        self.actions.prepare.return_value = self.actions.execute.return_value = {
            "ok": True,
            "errors": [],
            "operations": [op],
        }
        self.session = self.reopen()
        self.session.save_plan(self.plan)

    def reopen(self):
        return server.Session(self.root, self.actions, self.html.name)

    def run_action(self):
        preview = self.session.preview(self.plan)
        return self.session.execute(
            {
                "ticket": preview["ticket"],
                "confirmation": preview["requiredConfirmation"],
                "plan": self.plan,
            }
        )

    def test_only_completed_and_hash_change(self):
        result = self.run_action()
        self.assertEqual(result["errors"], [])
        self.assertTrue((self.root / result["log"]).exists())
        updated = review_report.read_payload(self.html.read_text())
        self.assertEqual(updated, {**self.data, "completed": ["a", "a/b", "ab"]})
        self.assertEqual(
            json.loads(self.manifest.read_text()),
            {
                **self.original,
                "htmlSha256": hashlib.sha256(self.html.read_bytes()).hexdigest(),
            },
        )
        self.assertEqual(self.session.page, self.html.read_bytes())
        self.assertEqual(self.reopen().load_plan(), self.plan[1:])

    def test_interrupted_publish_keeps_valid_pair_and_does_not_repeat(self):
        (self.root / "整理记录-test.jsonl").write_bytes(
            server.encode(
                {
                    "reportId": "sample",
                    "stage": "result",
                    **self.actions.execute.return_value,
                }
            )
        )
        replace = server.replace_private
        for fail_at in (2, 3):
            with self.subTest(fail_at=fail_at):
                calls = []

                def interrupt(path, data, calls=calls, fail_at=fail_at):
                    calls.append(path)
                    if len(calls) == fail_at:
                        raise OSError("write interrupted")
                    replace(path, data)

                self.session = self.reopen()
                patch = mock.patch.object(server, "replace_private", interrupt)
                with patch, self.assertRaises(OSError):
                    self.session._sync_offline()
                self.assertEqual(self.reopen().load_plan(), self.plan[1:])

    def test_external_edit_is_preserved(self):
        before = self.manifest.read_bytes()
        self.html.write_text("newer file")
        result = self.run_action()
        self.assertTrue(result["ok"])
        self.assertIn("离线页未同步", result["errors"][0])
        self.assertEqual(self.html.read_text(), "newer file")
        self.assertEqual(self.manifest.read_bytes(), before)
        self.assertEqual(self.session.load_plan(), self.plan[1:])

    def test_older_verified_template_is_upgraded_only_in_memory(self):
        current = self.html.read_bytes()
        for marker in (b"function pendingView(", b"function cardDecision("):
            with self.subTest(marker=marker):
                old = current.replace(marker, b"function olderView(")
                self.html.write_bytes(old)
                self.original["htmlSha256"] = hashlib.sha256(old).hexdigest()
                self.manifest.write_bytes(server.encode(self.original))
                with mock.patch.object(
                    review_report, "render", return_value="current UI"
                ):
                    self.assertEqual(self.reopen().page, b"current UI")
                self.assertEqual(self.html.read_bytes(), old)
