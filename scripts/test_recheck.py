"""Full review flow on a private temporary tree, with no browser or real Trash."""

import hashlib
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

if __package__:
    from . import organize_actions as actions
    from . import review_server as server
else:
    import organize_actions as actions
    import review_server as server


class Recheck(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(
            dir="/private/tmp" if sys.platform == "darwin" else "/tmp"
        )
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.report = self.base / "report"
        self.archive = self.base / "archive"
        self.project = self.base / "project"
        for directory in (self.report, self.archive, self.project):
            directory.mkdir()
        self.doc = self.base / "draft.txt"
        self.keep = self.base / "keep.txt"
        self.doc.write_text("v1")
        self.keep.write_text("keep")
        items = {}
        for path in (self.project, self.doc, self.keep):
            facts = {}
            items[path.name] = {
                "path": str(path),
                "stamp": actions.fingerprint(path, facts=facts),
                "facts": facts,
                "locked": "",
                "size": path.stat().st_size,
            }
        html = b"<!doctype html><title>Temporary report</title>"
        (self.report / "report.html").write_bytes(html)
        self.manifest = server.encode(
            {
                "reportId": "test",
                "archive": str(self.archive),
                "trash": str(self.base / ".Trash"),
                "items": items,
                "htmlSha256": hashlib.sha256(html).hexdigest(),
            }
        )
        (self.report / ".review.json").write_bytes(self.manifest)
        self.session = server.Session(self.report, actions)
        self.plan = [
            {"id": self.doc.name, "action": "move", "folder": "资料"},
            {"id": self.project.name, "action": "delete", "folder": ""},
            {"id": self.keep.name, "action": "keep", "folder": ""},
        ]
        self.call("state", plan=self.plan)

    def call(self, api, **body):
        return self.session.handle("/api/" + api, body)

    def recheck(self, result):
        self.assertFalse(result["ok"])
        self.assertEqual(result["operations"], [])
        self.assertNotIn("ticket", result)
        return self.call("recheck", plan=self.plan, recheckToken=result["recheckToken"])

    def execute(self, preview):
        return self.call(
            "execute",
            ticket=preview["ticket"],
            plan=self.plan,
            confirmation=preview["requiredConfirmation"],
        )

    def test_batch_details_and_refresh_leave_sources_and_choices_intact(self):
        self.doc.write_text("changed")
        (self.project / "new.txt").touch()
        self.keep.write_text("still kept")
        first = self.call("preview", plan=self.plan)
        changes = {c["id"]: c for c in first["changes"]}
        self.assertEqual(set(changes), {self.doc.name, self.project.name})
        self.assertIn("大小", str(changes[self.doc.name]["details"]))
        self.assertIn("new.txt", str(changes[self.project.name]["details"]))
        refreshed = self.recheck(first)
        self.assertTrue(refreshed["ok"])
        self.assertEqual(refreshed["requiredConfirmation"], "永久删除")
        self.assertEqual(len(refreshed["operations"]), 2)
        self.assertEqual(self.call("state")["plan"], self.plan)
        self.assertEqual((self.report / ".review.json").read_bytes(), self.manifest)
        self.assertFalse(list(self.report.glob("*.jsonl")))
        self.assertFalse(list(self.archive.iterdir()))
        self.assertTrue((self.project / "new.txt").exists())
        self.assertEqual(self.doc.read_text(), "changed")
        self.assertFalse(self.call("preview", plan=self.plan)["ok"])

    def test_changes_during_recheck_and_after_preview_require_new_review(self):
        self.doc.write_text("changed")
        first = self.call("preview", plan=self.plan)
        (self.project / "unseen.txt").touch()
        second = self.recheck(first)
        self.assertIn("unseen.txt", str(second["changes"]))
        preview = self.recheck(second)
        self.assertTrue(preview["ok"])
        self.doc.write_text("changed again")
        stopped = self.execute(preview)
        self.assertFalse(stopped["ok"])
        self.assertEqual(stopped["operations"], [])
        self.assertIn(self.doc.name, {c["id"] for c in stopped["changes"]})
        self.assertFalse(list(self.report.glob("*.jsonl")))
        self.assertEqual(self.doc.read_text(), "changed again")
        self.assertTrue(self.project.exists())

    def test_missing_replaced_or_linked_files_are_never_adopted(self):
        self.doc.rename(self.base / "previous")
        (self.project / ".env").touch()
        for kind in ("missing", "replacement", "symlink"):
            with self.subTest(kind=kind):
                if kind == "replacement":
                    self.doc.write_text("different file")
                elif kind == "symlink":
                    self.doc.unlink()
                    self.doc.symlink_to(self.keep)
                result = self.call("preview", plan=self.plan)
                blocked = {c["id"] for c in result["changes"] if c["blocked"]}
                self.assertEqual(blocked, {self.doc.name, self.project.name})
                self.assertNotIn("Errno", str(result["changes"]))
                if "recheckToken" in result:
                    self.assertFalse(self.recheck(result)["ok"])
                self.assertEqual(self.call("state")["plan"], self.plan)

    def test_refresh_rechecks_destinations(self):
        self.doc.write_text("changed")
        first = self.call("preview", plan=self.plan)
        (self.archive / "资料").mkdir()
        result = self.recheck(first)
        self.assertFalse(result["ok"])
        self.assertTrue(any(c["blocked"] for c in result["changes"]))
        self.assertEqual(self.call("state")["plan"], self.plan)

    def test_recheck_is_bound_to_one_plan_session_and_time_window(self):
        self.doc.write_text("changed")
        first = self.call("preview", plan=self.plan)
        with self.assertRaises(ValueError):
            self.call("recheck", plan=self.plan, recheckToken="wrong")
        self.assertTrue(self.recheck(first)["expired"])
        first = self.call("preview", plan=self.plan)
        with self.assertRaises(ValueError):
            self.call(
                "recheck", plan=self.plan[:-1], recheckToken=first["recheckToken"]
            )
        first = self.call("preview", plan=self.plan)
        self.session = server.Session(self.report, actions)
        self.assertTrue(self.recheck(first)["expired"])
        with patch.object(server, "TICKET_TTL", -1):
            first = self.call("preview", plan=self.plan)
        self.assertTrue(self.recheck(first)["expired"])
        self.assertEqual(self.call("state")["plan"], self.plan)

    @unittest.skipUnless(
        sys.platform == "darwin" or sys.platform.startswith("linux"), "atomic move"
    )
    def test_completed_move_cannot_be_replayed_after_restart(self):
        self.plan.pop(1)  # This test only executes a move within the temporary tree.
        self.call("state", plan=self.plan)
        stale = server.Session(self.report, actions)
        old_draft = (self.report / server.PLAN_FILE).read_bytes()
        self.doc.write_text("updated")
        preview = self.recheck(self.call("preview", plan=self.plan))
        outcome = self.execute(preview)
        self.assertTrue(outcome["ok"], outcome.get("errors"))
        target = self.archive / "资料" / self.doc.name
        self.assertEqual(target.read_text(), "updated")
        self.assertEqual(self.keep.read_text(), "keep")
        target.rename(self.doc)
        with self.assertRaises(ValueError):
            stale.handle("/api/state", {"plan": self.plan})
        # Simulate a previous release writing its stale selection after completion.
        (self.report / server.PLAN_FILE).write_bytes(old_draft)
        self.session = server.Session(self.report, actions)
        state = self.call("state")
        self.assertIn(self.doc.name, state["completed"])
        self.assertEqual(state["plan"], self.plan[1:])
        with self.assertRaises(ValueError):
            self.call("preview", plan=self.plan)
