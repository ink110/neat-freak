"""Explicit project cleanup, confined to a temporary home and a fake bin."""

import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import organize_actions as actions
import review_report as report
import review_server as bridge


def choice(path, action="trash"):
    return {"id": report.digest(path), "action": action, "folder": ""}


class ManualCleanup(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(
            dir="/private/tmp" if sys.platform == "darwin" else "/tmp"
        )
        self.addCleanup(temp.cleanup)
        base = Path(temp.name).resolve()
        home = patch.object(Path, "home", return_value=base)
        home.start()
        self.addCleanup(home.stop)
        self.project = base / "project" / "portfolio"
        self.a = self.project / "alpha"
        self.b = self.project / "beta"
        self.git = self.project / "independent" / ".git"
        self.out = base / "report"
        self.bin = base / "fake-bin"  # Deliberately different from ~/.Trash.
        for path in (
            self.a,
            self.b,
            self.git,
            self.project / ".venv",
            self.bin,
            self.out,
        ):
            path.mkdir(parents=True)
        self.external = base / "outside.txt"
        self.external.write_text("not part of the project")
        (self.a / "link").symlink_to(self.external)
        (self.b / "draft").write_text("draft")
        (self.git / "HEAD").write_text("sample")
        data = {"items": [], "charts": {}, "reportId": "sample"}
        manifest = {
            "items": {},
            "archive": str(base),
            "trash": str(self.bin),
            "reportId": data["reportId"],
        }
        for path, lock, tags in (
            (self.project, "含独立仓库", ["main", "project"]),
            (self.external, "", ["main"]),
        ):
            code = report.digest(path)
            data["items"].append(
                {
                    "path": str(path),
                    "lock": lock,
                    "id": code,
                    "tags": tags,
                    "type": "dir" if path.is_dir() else "file",
                }
            )
            manifest["items"][code] = {
                "path": str(path),
                "locked": lock,
                "stamp": "" if lock else actions.fingerprint(path),
            }
        report.add_trash_parts(
            data,
            manifest,
            self.project,
            {"alpha": "A", "beta": "B"},
            "保留其他项目",
            links={"alpha": ["link"]},
        )
        report.enable_manual(data)
        self.assertTrue(data["items"][0]["manualCleanup"])
        report.save(self.out, data, manifest)
        self.session = bridge.Session(self.out, actions)
        self.session.save_plan([choice(self.external, "delete")])
        self.draft = self.session.plan_path.read_bytes()

    def preview(self, plan):
        return self.session.handle(
            "/api/cleanup", {"id": report.digest(self.project), "plan": plan}
        )

    def execute(self, plan, preview, word):
        return self.session.handle(
            "/api/execute",
            {"plan": plan, "ticket": preview["ticket"], "confirmation": word},
        )

    def rejected(self, function, *args):
        try:
            result = function(*args)
        except ValueError:
            return
        self.assertFalse(result["ok"])
        self.assertFalse(result.get("operations"))

    def check_saved(self, *done):
        self.assertEqual(self.external.read_text(), "not part of the project")
        self.assertEqual(self.session.plan_path.read_bytes(), self.draft)
        expected = {report.digest(p) for p in done}
        reopened = bridge.Session(self.out, actions)
        self.assertEqual(reopened.completed, expected)
        offline = report.read_payload(reopened.page.decode())
        self.assertEqual(set(offline["completed"]), expected)

    def test_whole_project_trash_is_explicit_and_isolated(self):
        plan = [choice(self.project)]
        self.rejected(self.session.preview, plan)
        preview = self.preview(plan)
        self.assertTrue(preview["manual"])
        self.assertEqual(preview["requiredConfirmation"], "移到废纸篓")
        self.assertTrue(self.git.is_dir())
        outcome = self.execute(plan, preview, "移到废纸篓")
        self.assertTrue(outcome["ok"], outcome["errors"])
        self.assertFalse(self.project.exists())
        moved = self.bin / self.project.name
        self.assertTrue((moved / ".venv").is_dir())
        self.assertTrue((moved / "independent/.git/HEAD").is_file())
        self.assertTrue((moved / "alpha/link").is_symlink())
        self.check_saved(self.project, self.a, self.b)

    def test_permanent_needs_exact_name_and_never_follows_link(self):
        plan = [choice(self.project, "delete")]
        preview = self.preview(plan)
        self.assertEqual(preview["requiredConfirmation"], "永久删除 portfolio")
        self.rejected(self.execute, plan, preview, "永久删除")
        self.assertTrue(self.git.is_dir())
        result = self.execute(plan, self.preview(plan), "永久删除 portfolio")
        self.assertTrue(result["ok"], result["errors"])
        self.assertFalse(self.project.exists())
        self.assertEqual(list(self.bin.iterdir()), [])
        self.check_saved(self.project, self.a, self.b)

    def test_selected_parts_leave_sibling_repository_untouched(self):
        plan = [choice(p, "delete") for p in (self.a, self.b)]
        preview = self.preview(plan)
        self.assertEqual(preview["requiredConfirmation"], "永久删除 2 项")
        outcome = self.execute(plan, preview, "永久删除 2 项")
        self.assertTrue(outcome["ok"], outcome["errors"])
        self.assertFalse(self.a.exists())
        self.assertFalse(self.b.exists())
        self.assertTrue(self.git.is_dir())
        self.check_saved(self.a, self.b)

    def test_revalidate_before_execution(self):
        plan = [choice(self.project)]
        preview = self.preview(plan)
        (self.git / "new").write_text("changed after preview")
        self.rejected(self.execute, plan, preview, "移到废纸篓")
        self.assertTrue((self.git / "new").is_file())
        self.assertEqual(self.session.plan_path.read_bytes(), self.draft)

    def test_confirmation_cannot_switch_scope_or_override_a_new_keep(self):
        part = [choice(self.a)]
        whole = [choice(self.project)]
        preview = self.preview(part)
        self.rejected(self.execute, whole, preview, "移到废纸篓")
        preview = self.preview(whole)
        self.session.save_plan([choice(self.b, "keep")])
        self.rejected(self.execute, whole, preview, "移到废纸篓")
        self.assertTrue(self.git.is_dir())
        self.assertTrue(self.a.is_dir())
        self.assertEqual(list(self.bin.iterdir()), [])

    def test_recheck_new_symlink_does_not_expand_scope(self):
        plan = [choice(self.project)]
        preview = self.preview(plan)
        (self.project / "alias").symlink_to(self.external)
        self.rejected(self.execute, plan, preview, "移到废纸篓")
        new = self.preview(plan)
        self.assertIn("2 个软链接", " ".join(new["summary"]))
        self.assertNotEqual(preview["ticket"], new["ticket"])
        self.assertTrue(self.a.is_dir())
        self.assertEqual(self.external.read_text(), "not part of the project")
        self.assertEqual(list(self.bin.iterdir()), [])

    def test_no_unregistered_paths_or_overlapping_choices(self):
        self.session.save_plan([])
        for plan in (
            [choice(self.external)],
            [choice(self.a), choice(self.external)],
            [choice(self.project), choice(self.b)],
            [choice(self.a, "delete"), choice(self.b)],
            [choice(self.a, "move")],
        ):
            with self.subTest(plan=plan):
                self.rejected(self.preview, plan)
        self.session.save_plan([choice(self.a, "keep")])
        self.rejected(self.preview, [choice(self.project)])
        self.assertTrue(self.git.is_dir())
