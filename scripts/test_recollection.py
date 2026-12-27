"""Check card metadata against a synthetic inventory without querying Spotlight."""

import base64
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock

import file_inventory
import files
import review_report

PIXEL = {
    "label": "原稿",
    "src": "data:image/png;base64,"
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=",
}


class Recollection(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        root = self.base / "桌面"
        project = root / "预览"
        project.mkdir(parents=True)
        (project / "index.html").write_text("demo")
        (project / "README.md").write_text("intro")
        (root / "方案.pdf").write_text("demo")
        self.project = str(project)
        self.file = str(root / "方案.pdf")
        self.report = file_inventory.inspect([root])
        self.report["decisions"] = []
        self.report["projects"] = files.projects(self.report)
        self.report["items"] = files.top_items(self.report)

    def notes(self, fields):
        path = self.base / "notes.json"
        path.write_text(json.dumps({self.file: fields}), encoding="utf-8")
        return review_report.read_notes(path, self.report)

    def build(self, annotations=None, **opts):
        def history(paths, _docs):
            return {path: {"events": []} for path in paths}

        with mock.patch.object(review_report, "histories", history):
            data, private = review_report.make_data(
                self.report, annotations=annotations, archive=self.base, **opts
            )
        return {row["path"]: row for row in data["items"]}, private["items"]

    def test_notes_and_process_are_descriptive_only(self):
        fields = {
            "title": "方案预览",
            "why": "五页样稿",
            "advice": "核对印刷版",
            "group": "提案",
            "purpose": "给客户确认字号",
            "outcome": "第一轮排版 PDF",
            "basis": "提案记录",
        }
        _, before = self.build(self.notes(fields))
        rows, after = self.build(self.notes(dict(fields, process=True)))
        self.assertEqual(before, after)
        row = rows[self.file]
        for key, value in fields.items():
            self.assertEqual(row[key], value)
        self.assertIn("merge", row["tags"])
        self.assertIn("process", row["tags"])
        self.assertNotIn("ready", row["tags"])

    def test_previews_stay_in_main_cards_and_out_of_actions(self):
        _, before = self.build(self.notes({}))
        notes = self.notes({"previews": [PIXEL] * 3})
        rows, after = self.build(notes)
        self.assertEqual(rows[self.file]["previews"], [PIXEL] * 3)
        self.assertEqual(before, after)
        detail = str(Path(self.project) / "README.md")
        rows, _ = self.build({detail: {"previews": [PIXEL]}}, only_curated=True)
        self.assertNotIn("previews", rows[detail])

    def test_reject_external_or_invalid_previews(self):
        too_big = base64.b64encode(bytes(256 * 1024 + 1)).decode()
        for previews in (
            None,
            [PIXEL] * 4,
            [None],
            [dict(PIXEL, label=" ")],
            [dict(PIXEL, action="delete")],
            [dict(PIXEL, src="https://example.invalid/image.jpg")],
            [dict(PIXEL, src=self.file)],
            [dict(PIXEL, src="data:image/png;base64,!!!")],
            [dict(PIXEL, src=PIXEL["src"].replace("png", "jpeg"))],
            [dict(PIXEL, src=PIXEL["src"][:-4])],
            [dict(PIXEL, src="data:image/png;base64," + too_big)],
        ):
            fields = {"previews": previews}
            with self.assertRaises(ValueError):
                self.notes(fields)
            with self.assertRaises(ValueError):
                self.build({self.file: fields})

    def test_preview_budget_across_cards(self):
        fields = {"previews": [PIXEL]}
        notes = {self.file: fields, self.project: fields}
        path = self.base / "notes.json"
        size = len(base64.b64decode(PIXEL["src"].split(",")[1]))
        with mock.patch.object(review_report, "PREVIEW_BUDGET", size):
            self.notes(fields)
            path.write_text(json.dumps(notes), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "合计"):
                review_report.read_notes(path, self.report)
            with self.assertRaisesRegex(ValueError, "合计"):
                self.build(notes)

    def test_curated_annotation_keeps_lock_and_legacy_fields(self):
        entry = {
            "tags": ["main", "process"],
            "process": True,
            "lock": "核对依赖",
            "extra": ["交付说明"],
            "purpose": "演示网页",
        }
        rows, actions = self.build({self.project: entry}, only_curated=True)
        row = rows[self.project]
        self.assertEqual(row["tags"].count("process"), 1)
        self.assertEqual(row["purpose"], entry["purpose"])
        self.assertIn("补充说明", row["basis"])
        self.assertIn("index.html", row["outcome"])
        self.assertIn("README.md", row["outcome"])
        self.assertIn(row["lastFile"], row["outcome"])
        self.assertEqual(row["extra"], entry["extra"])
        self.assertEqual(actions[row["id"]]["locked"], entry["lock"])
        for path in (self.file, self.project + "/index.html"):
            self.assertNotIn("main", rows[path]["tags"])
            self.assertFalse(review_report.RECOLLECTION.intersection(rows[path]))

    def test_unknown_intent_and_ambiguous_reference(self):
        self.report["context"] = {
            "mentions": [
                {
                    "target": self.file,
                    "source": "笔记/会议.md",
                    "line": 9,
                    "kind": "ambiguous",
                }
            ]
        }
        rows, _ = self.build({self.file: {"process": False}})
        row = rows[self.file]
        self.assertNotIn("process", row["tags"])
        self.assertEqual(row["purpose"], "原始目的未记录")
        for clue in ("桌面", "方案.pdf", "PDF 文档", "会议.md", "第 9 行", "同名线索"):
            self.assertIn(clue, row["outcome"])
        self.assertIn("引用检查", row["basis"])
        self.assertEqual(rows[self.project]["purpose"], "原始目的未记录")

    def test_strict_types_and_no_privilege_fields(self):
        for fields in (
            {"process": "false"},
            {"process": 1},
            {"basis": {}},
            {"purpose": True},
            {"outcome": None},
        ):
            with self.subTest(fields=fields):
                with self.assertRaises(ValueError):
                    self.notes(fields)
                with self.assertRaises(ValueError):
                    self.build({self.file: fields})
        for key in ("ready", "state", "tags"):
            with self.assertRaises(ValueError):
                self.notes({key: "放弃"})
