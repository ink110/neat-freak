"""Exercise file review on synthetic inputs only."""

import csv
import io
import json
import os
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock
from zipfile import ZipFile

import file_inventory
import files


class FileReview(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.root = self.base / "资料"
        self.root.mkdir()
        self.output = self.base / "报告"

    def put(self, path, content="demo"):
        p = self.root / path
        p.parent.mkdir(exist_ok=True, parents=True)
        p.write_text(content, encoding="utf-8")
        return p

    def run_cli(self, *args):
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(io.StringIO()):
            code = files.main([str(a) for a in args] + ["--json"])
        return code, json.loads(out.getvalue())

    def test_content_and_scope(self):
        a = self.put("桌面/图.png", "123")
        b = self.put("项目/图.png", "124")
        c = self.put("项目/原图.jpg", "123")
        self.put("空文件", "")
        self.put("零字节", "")
        self.put("忽略/图.png", "123")
        self.put("node_modules/assets/img", "123")
        self.put(".env", "123")
        self.put(".ssh/id_rsa", "123")
        code, r = self.run_cli(
            self.root, a, b.parent, self.root / "忽略", "--exclude", self.root / "忽略"
        )
        self.assertEqual(code, 1)
        self.assertEqual(len(r["duplicates"]), 1)
        self.assertEqual(set(r["duplicates"][0]["paths"]), {str(a), str(c)})
        self.assertEqual(r["duplicates"][0]["extra_bytes"], 3)
        self.assertNotIn(str(self.root / ".env"), r["files"])
        self.assertNotIn(str(self.root / "忽略/图.png"), r["files"])
        self.assertTrue(
            r["files"][str(self.root / "node_modules/assets/img")]["metadata_only"]
        )
        self.assertEqual(sum(t["size"] for t in r["items"]), 12)

    def test_hardlinks_and_symlinks(self):
        a = self.put("原件")
        b = self.put("另一份")
        alias = self.root / "硬链接"
        os.link(a, alias)
        link = self.root / "入口"
        elsewhere = self.base / "outside"
        elsewhere.mkdir()
        (elsewhere / "file").write_text("demo")
        link.symlink_to(elsewhere, target_is_directory=True)
        (self.root / "loop").symlink_to(self.root, target_is_directory=True)
        r = file_inventory.inspect([self.root, link / "file"])
        self.assertEqual(len(r["files"]), 2)
        self.assertEqual(len(r["hardlinks"]), 1)
        self.assertEqual(len(r["links"]), 2)
        self.assertIn(str(link / "file"), r["skipped"])
        self.assertTrue(r["duplicates"][0]["shared"])
        self.assertEqual(r["duplicates"][0]["extra_bytes"], b.stat().st_size)

    def test_mutation_not_counted(self):
        a = self.put("A.txt")
        self.put("B.txt")
        original = file_inventory.digest

        def change(f):
            h = original(f)
            a.write_text("different")
            return h

        with mock.patch.object(file_inventory, "digest", side_effect=change):
            r = file_inventory.inspect([self.root])
        self.assertFalse(r["duplicates"])
        self.assertIn(str(a), r["errors"])

    def test_zip_explicit_match(self):
        a = self.put("draft/slides.md", "abcdef")
        z = self.root / "share.zip"
        with ZipFile(z, "w") as arc:
            arc.writestr("slides.md", a.read_bytes())
            arc.writestr("__MACOSX/._slides.md", b"pkg metadata")
        self.assertFalse(file_inventory.inspect([self.root])["archives"])
        self.assertFalse(
            file_inventory.inspect([self.root], archives=True)["archives"][0][
                "complete"
            ]
        )
        code, r = self.run_cli(self.root, "--zip-dir", z, a.parent)
        self.assertEqual(code, 0)
        self.assertTrue(r["archives"][0]["complete"])
        self.assertFalse((self.root / "slides.md").exists())

    def test_zip_not_complete(self):
        self.put("a", "111")
        self.put("pack/b", "222")
        z = self.root / "pack.zip"
        with ZipFile(z, "w") as arc:
            arc.writestr("a", b"111")
            arc.writestr("b", b"222")
            arc.writestr("../a", b"111")
        info = file_inventory.inspect([self.root], archives=True)["archives"][0]
        self.assertEqual(len(info["matches"]), 1)
        self.assertFalse(info["complete"])
        bad = self.put("corrupt.zip")
        self.assertIn(
            str(bad), file_inventory.inspect([self.root], archives=True)["errors"]
        )

    def test_file_decision_is_not_execution(self):
        p = self.put("project/out.mp4", "video")
        self.put("笔记.md", "来源 " + str(p) + "\n")
        self.put("project/README.md", "稿件")
        old = {k: k.read_bytes() for k in self.root.rglob("*") if k.is_file()}
        _, r = self.run_cli(
            self.root, "--status", p, "放弃", "--write-report", self.output
        )
        self.assertEqual(r["decisions"][0]["size"], 5)
        self.assertEqual(r["context"]["mentions"][0]["line"], 1)
        self.assertEqual(
            old, {k: k.read_bytes() for k in self.root.rglob("*") if k.is_file()}
        )
        self.assertEqual(json.loads((self.output / "inventory.json").read_text()), r)
        for args in [
            (self.root, "--write-report", self.output),
            (self.root, "--write-report", self.root / "报告"),
            (self.root, "--status", p, "放弃", "--status", p.parent, "继续"),
            (self.root, "--status", self.output, "放弃"),
            (p, "--status", p, "删除"),
            (self.root, "--check-ref", self.output),
            ("/",),
            (),
        ]:
            with self.subTest(args=args), self.assertRaises(SystemExit):
                self.run_cli(*args)
        self.assertFalse((self.root / "报告").exists())

    def test_safe_preview_and_output(self):
        a = self.put("<b>标签</b>.txt")
        self.put("=2+3")
        (self.root / "link").symlink_to("=2+3")
        self.run_cli(self.root, "--write-report", self.output)
        html = (self.output / "report.html").read_text()
        self.assertNotIn("<b>标签", html)
        self.assertIn(r"\u003cb\u003e", html)
        payload = json.loads(
            html.split('id="payload" type="application/json">')[1].split("</script>")[0]
        )
        self.assertTrue(any("<b>标签" in x["path"] for x in payload["items"]))
        self.assertTrue((self.output / "启动整理.command").is_file())
        with (self.output / "review.csv").open(encoding="utf-8-sig") as fp:
            rows = list(csv.reader(fp))
        self.assertTrue(any(str(a) in repr(row) for row in rows))
        self.assertEqual(files.safe_cell("=2+3"), "'=2+3")
        self.assertEqual(files.safe_cell(" +cmd"), "' +cmd")

    def test_missing_file_and_unreadable(self):
        code, r = self.run_cli(self.root / "缺失")
        self.assertEqual(code, 1)
        self.assertTrue(r["errors"])
        with mock.patch.object(
            file_inventory.os, "listdir", side_effect=PermissionError()
        ):
            r = file_inventory.inspect([self.root])
        self.assertIn(str(self.root), r["errors"])

    def test_designer_work_in_progress_and_answered_decision(self):
        design = self.put("旧项目/样稿.psd")
        self.put("旧项目/过程稿/草案.ai", "draft")
        self.put("旧项目/草稿/草案.sketch", "other")
        self.put("其他/资料.md", f"见 {design}")
        _, r = self.run_cli(self.root, "--status", design.parent, "放弃")
        pr = next(p for p in r["projects"] if p["path"] == str(design.parent))
        self.assertFalse(pr["question"])
        self.assertEqual(pr["priority"], "P0")
        self.assertEqual(pr["process_bytes"], 10)
        self.assertIn(str(design.parent / "过程稿"), pr["process_paths"])
        self.assertEqual(list(files.review_rows(r))[0][0], "P0")

    def test_exclusions_protect_parents_and_annotations_are_data(self):
        x = self.put("project/inside.md")
        excluded = self.put("project/private/data.txt")
        notes = self.base / "notes.json"
        notes.write_text(
            json.dumps({str(x): {"title": "</script><b>", "group": "test"}})
        )
        self.run_cli(
            self.root,
            "--exclude",
            excluded.parent,
            "--notes",
            notes,
            "--write-report",
            self.output,
        )
        manifest = json.loads((self.output / ".review.json").read_text())
        index = {v["path"]: v for v in manifest["items"].values()}
        self.assertTrue(index[str(x.parent)]["locked"])
        self.assertNotIn(str(excluded), index)
        self.assertNotIn("</script><b>", (self.output / "report.html").read_text())
        notes.write_text(json.dumps({str(x): {"action": "delete"}}))
        with self.assertRaises(SystemExit):
            self.run_cli(
                self.root, "--notes", notes, "--write-report", self.base / "new"
            )
