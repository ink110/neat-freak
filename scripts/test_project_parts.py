"""Exercise recoverable, isolated subfolder cleanup inside a temporary sample."""

import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import organize_actions as actions
import review_report as report
import review_server as bridge


class ProjectParts(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(
            dir="/private/tmp" if sys.platform == "darwin" else "/tmp"
        )
        self.addCleanup(temp.cleanup)
        base = Path(temp.name).resolve()
        self.project = base / "project"
        self.part = self.project / "work"
        self.trash = base / ".Trash"
        self.out = base / "report"
        for folder in (
            self.part,
            self.project / "independent" / ".git",
            self.trash,
            self.out,
        ):
            folder.mkdir(parents=True)
        self.child = self.part / "file"
        self.child.write_text("draft")
        self.external = base / "external"
        self.external.write_text("must remain")
        (self.part / "link").symlink_to(self.external)
        self.manifest = {
            "items": {},
            "archive": str(base),
            "trash": str(self.trash),
            "reportId": "fixture",
        }
        self.data = {"items": [], "charts": {}, "reportId": "fixture"}
        for path, lock, tags in (
            (self.project, "protected", ["project", "main"]),
            (self.child, report.DETAIL_ONLY, ["copies"]),
            (self.external, "", ["main"]),
        ):
            code = report.digest(path)
            self.data["items"].append(
                {"path": str(path), "lock": lock, "id": code, "tags": tags}
            )
            self.manifest["items"][code] = {
                "path": str(path),
                "locked": lock,
                "stamp": "" if lock else actions.fingerprint(path),
            }
        self.selected = [
            {"id": report.digest(self.part), "action": "trash", "folder": ""}
        ]
        self.original = [
            {"id": report.digest(self.external), "action": "delete", "folder": ""}
        ]

    def register(self):
        report.add_trash_parts(
            self.data,
            self.manifest,
            self.project,
            {"work": "draft"},
            "keep other projects",
            links={"work": ["link"]},
        )
        report.save(self.out, self.data, self.manifest)
        session = bridge.Session(self.out, actions)
        session.save_plan(self.original)
        return session

    def test_only_reviewed_links_and_direct_child(self):
        for name in ("../work", "independent", "work"):
            with self.assertRaises(ValueError):
                report.add_trash_parts(
                    self.data, self.manifest, self.project, {name: "draft"}, "note"
                )
        self.data["items"][1]["lock"] = "protect"
        with self.assertRaises(ValueError):
            self.register()

    def test_never_mix_plans_or_allow_other_actions(self):
        s = self.register()
        for a in ("delete", "move", "merge"):
            with self.assertRaises(ValueError):
                s.preview([dict(self.selected[0], action=a)])
        with self.assertRaises(ValueError):
            s.preview(self.original + self.selected)
        with self.assertRaises(ValueError):
            s.handle("/api/state", {"plan": self.selected})
        for path in (self.project, self.child):
            self.assertFalse(
                s.preview([dict(self.selected[0], id=report.digest(path))])["ok"]
            )
            s.save_plan([dict(self.selected[0], id=report.digest(path), action="keep")])
            with self.assertRaises(ValueError):
                s.preview(self.selected)
            s.save_plan(self.original)
        self.assertTrue(self.external.is_file())
        self.assertTrue(self.part.is_dir())

    def test_reject_new_links_and_protected_contents(self):
        s = self.register()
        for name in (".git", ".env", "new-link"):
            path = self.part / name
            if name == "new-link":
                path.symlink_to(self.external)
            else:
                path.touch()
            result = s.preview(self.selected)
            self.assertFalse(result["ok"])
            self.assertTrue(result["changes"][0]["blocked"])
            path.unlink()
        self.assertTrue(self.external.exists())

    def test_only_rename_folder_and_preserve_unrelated_plan(self):
        s = self.register()
        draft = s.plan_path.read_bytes()
        first = s.preview(self.selected)
        self.assertEqual(first["requiredConfirmation"], "移到废纸篓")
        with self.assertRaises(ValueError):
            s.execute(
                {
                    "ticket": first["ticket"],
                    "confirmation": "确认整理",
                    "plan": self.selected,
                }
            )
        preview = s.preview(self.selected)
        self.assertEqual(len(preview["operations"]), 1)
        self.assertTrue(self.part.exists())
        result = s.execute(
            {
                "ticket": preview["ticket"],
                "confirmation": "移到废纸篓",
                "plan": self.selected,
            }
        )
        self.assertTrue(result["ok"], result["errors"])
        self.assertTrue((self.trash / "work/link").is_symlink())
        self.assertEqual(self.external.read_text(), "must remain")
        self.assertTrue((self.project / "independent/.git").is_dir())
        self.assertEqual(s.plan_path.read_bytes(), draft)
        self.assertEqual(s.load_plan(), self.original)
        reopen = bridge.Session(self.out, actions)
        self.assertEqual(
            reopen.completed, {report.digest(self.part), report.digest(self.child)}
        )
        self.assertEqual(reopen.load_plan(), self.original)
        self.assertNotIn(report.digest(self.project), reopen.completed)
