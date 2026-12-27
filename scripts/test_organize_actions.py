"""Synthetic files only. Never interact with a real Trash or user folder."""

import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

if __package__:
    from . import organize_actions as ops
else:
    import organize_actions as ops


@unittest.skipUnless(
    ops.sys.platform == "darwin" or ops.sys.platform.startswith("linux"),
    "native exclusive rename",
)
class Actions(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(
            dir="/private/tmp" if ops.sys.platform == "darwin" else "/tmp"
        )
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.src = self.base / "source"
        self.archive = self.base / "archive"
        self.trash = self.base / ".Trash"
        for p in (self.src, self.archive, self.trash):
            p.mkdir()
        self.items = {}

    def add(self, name, path=None, content="样例"):
        path = self.src / (path or name)
        path.parent.mkdir(parents=True, exist_ok=True)
        if content is None:
            path.mkdir()
        else:
            path.write_text(content)
        self.record(name, path)
        return path

    def record(self, name, path):
        self.items[name] = {
            "path": str(path),
            "stamp": ops.fingerprint(path),
            "locked": "",
            "size": path.stat().st_size,
        }

    @staticmethod
    def plan(*rows):
        return [
            {"id": r[0], "action": r[1], "folder": r[2] if len(r) > 2 else ""}
            for r in rows
        ]

    def preview(self, plan):
        return ops.prepare(self.items, plan, self.archive, self.trash)

    def apply(self, plan, delete=False):
        return ops.execute(
            self.items, plan, self.archive, self.trash, confirm_delete=delete
        )

    def test_preview_is_read_only_and_stable(self):
        path = self.add("a", "a.md")
        self.add("b")
        plan = self.plan(("a", "move", "交付材料"), ("b", "keep"))
        result = self.preview(plan)
        self.assertTrue(result["ok"], result["errors"])
        self.assertEqual(result, json.loads(json.dumps(result)))
        self.assertEqual(result, self.preview(plan))
        self.assertEqual([x["id"] for x in result["operations"]], ["a"])
        self.assertEqual(
            result["operations"][0]["destination"],
            str(self.archive / "交付材料" / "a.md"),
        )
        self.assertTrue(path.is_file())
        self.assertEqual(list(self.archive.iterdir()), [])
        self.assertEqual(list(self.trash.iterdir()), [])

    def test_move_merge_and_trash_preserve_subtrees(self):
        keep = self.add("keep")
        word = self.add("draft", "文档稿.md")
        file = self.add("file", "素材.jpg")
        folder = self.add("project", content=None)
        self.add("nested", "project/data/read.txt")
        (folder / ".DS_Store").write_bytes(b"")
        self.record("project", folder)
        old = self.add("trash", "旧版.txt")
        plan = self.plan(
            ("keep", "keep"),
            ("draft", "move", "文稿"),
            ("file", "merge", "素材合并"),
            ("project", "merge", "素材合并"),
            ("trash", "trash"),
        )
        preview = self.preview(plan)
        result = self.apply(plan)
        self.assertTrue(result["ok"], result["errors"])
        self.assertEqual(result, preview)
        self.assertEqual(keep.read_text(), "样例")
        for src, dest in [
            (word, self.archive / "文稿"),
            (file, self.archive / "素材合并"),
            (old, self.trash),
        ]:
            self.assertFalse(src.exists())
            self.assertEqual((dest / src.name).read_text(), "样例")
        self.assertFalse(folder.exists())
        self.assertEqual(
            (self.archive / "素材合并/project/data/read.txt").read_text(), "样例"
        )
        self.assertFalse(self.apply(plan)["ok"])

    def test_delete_requires_true_before_any_action(self):
        project = self.add("project", content=None)
        file = self.add("doc", "project/part/data.md")
        (project / "part/empty").mkdir()
        self.record("project", project)
        old = self.add("old")
        separate = self.add("separate")
        plan = self.plan(
            ("project", "delete"), ("separate", "delete"), ("old", "trash")
        )
        for invalid in (False, None, 1, "true"):
            self.assertFalse(self.apply(plan, invalid)["ok"])
            self.assertTrue(old.is_file() and file.is_file() and separate.is_file())
        result = self.apply(plan, True)
        self.assertTrue(result["ok"], result["errors"])
        self.assertEqual(
            [row["id"] for row in result["operations"]], ["old", "project", "separate"]
        )
        self.assertEqual(list(self.src.iterdir()), [])
        self.assertTrue((self.trash / "old").is_file())

    def test_nested_changes_reject_batch_even_if_parent_mtime_unchanged(self):
        old = self.add("old")
        folder = self.add("project", content=None)
        part = self.add("part", "project/sub/part.txt")
        self.record("project", folder)
        when = part.stat().st_mtime_ns
        part.write_text("另稿")
        os.utime(part, ns=(when, when))
        self.assertNotEqual(self.items["project"]["stamp"], ops.fingerprint(folder))
        plan = self.plan(("old", "trash"), ("project", "delete"))
        self.assertFalse(self.apply(plan, True)["ok"])
        self.assertTrue(old.exists() and part.exists())
        self.record("project", folder)
        (folder / "sub/new.txt").write_text("new")
        self.assertFalse(self.apply(plan, True)["ok"])

    def test_fingerprint_ignores_atime_and_does_not_open_regular_files(self):
        path = self.add("a")
        original_open = os.open

        def directories_only(*args, **kw):
            self.assertTrue(args[1] & os.O_DIRECTORY)
            return original_open(*args, **kw)

        with (
            patch.object(ops.os, "open", side_effect=directories_only) as proxy,
            patch.object(ops.os, "supports_dir_fd", {proxy}),
        ):
            self.assertEqual(ops.fingerprint(path), self.items["a"]["stamp"])
        path.read_bytes()
        self.assertEqual(ops.fingerprint(path), self.items["a"]["stamp"])

    def test_ignore_client_paths_and_refuse_malformed_or_locked(self):
        path = self.add("a")
        other = self.add("b")
        for plan in [
            None,
            {},
            ["bad"],
            [{}],
            [{"id": [], "action": "keep"}],
            self.plan(("a", ["delete"])),
            self.plan(("bad", "move", "test")),
            self.plan(("a", "unknown")),
            self.plan(("a", "delete"), ("a", "keep")),
        ]:
            self.assertFalse(self.apply(plan, True)["ok"])
        self.items["b"]["locked"] = "保护项"
        self.assertFalse(self.apply(self.plan(("b", "delete")), True)["ok"])
        plan = self.plan(("a", "trash"))
        plan[0].update(source=str(other), destination=str(other), path=str(other))
        self.assertTrue(self.apply(plan)["ok"])
        self.assertFalse(path.exists())
        self.assertTrue(other.exists())
        self.assertTrue((self.trash / "a").is_file())

    def test_reject_overlap_or_locked_descendant(self):
        folder = self.add("folder", content=None)
        child = self.add("child", "folder/a.md")
        self.record("folder", folder)
        for pa, ch in (("trash", "keep"), ("keep", "delete"), ("delete", "delete")):
            self.assertFalse(
                self.apply(self.plan(("folder", pa), ("child", ch)), True)["ok"]
            )
        self.items["child"]["locked"] = "独有文件"
        self.assertFalse(self.apply(self.plan(("folder", "trash")))["ok"])
        self.assertTrue(child.is_file())

    def test_symlinks_shared_files_protected_and_non_regular_rejected(self):
        folder = self.add("folder", content=None)
        other = self.add("other")
        link = folder / "link"
        link.symlink_to(other)
        for obj in (folder, link):
            with self.assertRaises(ValueError):
                ops.fingerprint(obj)
        link.unlink()
        os.link(other, link)
        with self.assertRaises(ValueError):
            ops.fingerprint(folder)
        link.unlink()
        os.mkfifo(link)
        with self.assertRaises(ValueError):
            ops.fingerprint(folder)
        link.unlink()
        (folder / ".env").touch()
        with self.assertRaises(ValueError):
            ops.fingerprint(folder)
        self.assertTrue(other.is_file())

    def test_reject_symlink_ancestors_and_destination(self):
        a = self.add("a")
        original = self.base / "tree"
        self.src.rename(original)
        self.src.symlink_to(original, target_is_directory=True)
        self.assertFalse(self.apply(self.plan(("a", "delete")), True)["ok"])
        self.src.unlink()
        original.rename(self.src)
        self.archive.rmdir()
        self.archive.symlink_to(self.trash, target_is_directory=True)
        self.assertFalse(self.apply(self.plan(("a", "move", "test")))["ok"])
        self.assertTrue(a.exists())

    def test_reject_folder_conflicts_and_path_traversal(self):
        one = self.add("a", "test/A.md")
        two = self.add("b", "more/a.md")
        for name in (
            "",
            ".",
            "..",
            "a/b",
            "a\\b",
            "/abs",
            "a:",
            "\n",
            " bad",
            "bad ",
            ".env",
            "test.app",
            "a\0b",
            "a" * 256,
        ):
            self.assertFalse(
                self.apply(self.plan(("a", "move", name)))["ok"], repr(name)
            )
        self.assertFalse(self.preview(self.plan(("a", "merge", "test")))["ok"])
        self.assertFalse(
            self.preview(self.plan(("a", "merge", "test"), ("b", "merge", "test")))[
                "ok"
            ]
        )
        self.assertFalse(
            self.preview(self.plan(("a", "move", "组"), ("b", "move", "组")))["ok"]
        )
        self.assertFalse(self.preview(self.plan(("a", "trash"), ("b", "trash")))["ok"])
        existing = self.archive / "test"
        existing.mkdir()
        self.assertFalse(self.apply(self.plan(("a", "move", "test")))["ok"])
        (self.trash / "A.md").write_text("previous")
        self.assertFalse(self.apply(self.plan(("a", "trash")))["ok"])
        self.assertTrue(one.exists() and two.exists())
        self.assertEqual((self.trash / "A.md").read_text(), "previous")

    def test_native_trash_never_needs_read_access_or_falls_back_to_delete(self):
        path = self.add("sample")
        plan = self.plan(("sample", "trash"))
        with (
            patch.object(ops.native_trash, "supported", return_value=True),
            patch.object(
                ops,
                "_target",
                side_effect=PermissionError(1, "Operation not permitted", ".Trash"),
            ),
            patch.object(
                ops.native_trash, "move", side_effect=ValueError("系统未确认")
            ) as move,
            patch.object(ops, "_delete") as delete,
        ):
            preview = self.preview(plan)
            self.assertTrue(preview["ok"])
            self.assertTrue(preview["operations"][0]["nativeTrash"])
            move.assert_not_called()
            result = self.apply(plan)
            self.assertFalse(result["ok"])
            self.assertEqual(result["operations"], [])
            move.assert_called_once()
            delete.assert_not_called()
            self.assertTrue(path.exists())

    def test_unavailable_trash_does_not_break_other_actions(self):
        a = self.add("a")
        self.trash.rmdir()
        self.assertFalse(self.apply(self.plan(("a", "trash")))["ok"])
        self.assertTrue(self.apply(self.plan(("a", "move", "box")))["ok"])
        self.assertFalse(a.exists())
        self.archive = None
        b = self.add("b")
        self.assertTrue(self.apply(self.plan(("b", "delete")), True)["ok"])
        self.assertFalse(b.exists())

    def test_atomic_move_cannot_replace_destination_created_after_preview(self):
        a = self.add("a")
        rename = ops._rename

        def collide(*args):
            (self.trash / "a").write_text("winner")
            rename(*args)

        with patch.object(ops, "_rename", side_effect=collide):
            result = self.apply(self.plan(("a", "trash")))
        self.assertFalse(result["ok"])
        self.assertEqual(result["operations"], [])
        self.assertTrue(a.is_file())
        self.assertEqual((self.trash / "a").read_text(), "winner")

    def test_partial_result_and_recheck(self):
        self.add("a")
        b = self.add("b")
        move = ops._move

        def change(*args):
            move(*args)
            b.write_text("new")

        with patch.object(ops, "_move", side_effect=change):
            result = self.apply(self.plan(("a", "trash"), ("b", "delete")), True)
        self.assertFalse(result["ok"])
        self.assertEqual([x["id"] for x in result["operations"]], ["a"])
        self.assertEqual(b.read_text(), "new")

    def test_purge_rejects_late_addition_and_restores_remaining_tree(self):
        path = self.add("project", content=None)
        self.add("doc", "project/file")
        self.record("project", path)
        purge = ops._purge

        def change(fd, name, tree, root=False):
            child = os.open(name, ops._DIR_FLAGS, dir_fd=fd)
            try:
                os.close(os.open("new", os.O_CREAT | os.O_WRONLY, dir_fd=child))
            finally:
                os.close(child)
            purge(fd, name, tree, root=root)

        with patch.object(ops, "_purge", side_effect=change):
            result = self.apply(self.plan(("project", "delete")), True)
        self.assertFalse(result["ok"])
        self.assertEqual(result["operations"], [])
        self.assertTrue((path / "file").is_file() and (path / "new").is_file())
        self.assertEqual(list(self.src.iterdir()), [path])

    def test_preflight_rejects_cross_device_and_insufficient_permissions(self):
        item = self.add("entry")
        with self.assertRaises(ValueError):
            ops._target(self.archive, "move", "newdir", -1)
        with self.assertRaises(ValueError):
            ops._check_entry(item, item.lstat(), -1)
        deny = PermissionError("read only")
        with patch.object(ops, "_writable", side_effect=deny):
            result = self.apply(self.plan(("entry", "delete")), True)
            self.assertFalse(result["ok"])
            self.assertIn("read only", result["errors"][0])
        self.assertTrue(item.is_file())

    def test_destination_cannot_be_inside_source(self):
        folder = self.add("source", content=None)
        self.archive = folder
        self.assertFalse(self.apply(self.plan(("source", "move", "target")))["ok"])
        self.assertTrue(folder.exists())

    def test_bytecode_can_travel_with_a_project_but_is_still_checked(self):
        project = self.add("project", content=None)
        cache = project / "code" / "__pycache__"
        cache.mkdir(parents=True)
        compiled = cache / "build.cpython-312.pyc"
        compiled.write_bytes(b"test")
        self.record("project", project)
        self.assertTrue(self.preview(self.plan(("project", "delete")))["ok"])
        with self.assertRaises(ValueError):
            ops.fingerprint(cache)
        compiled.write_bytes(b"changed")
        self.assertFalse(self.apply(self.plan(("project", "delete")), True)["ok"])
        (cache / ".env").touch()
        with self.assertRaises(ValueError):
            ops.fingerprint(project)
        (cache / ".env").unlink()
        self.record("project", project)
        self.assertTrue(self.apply(self.plan(("project", "delete")), True)["ok"])
        self.assertFalse(project.exists())
