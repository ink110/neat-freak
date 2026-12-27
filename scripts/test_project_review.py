"""Project inference regression cases, entirely in memory."""

import copy
import unittest
from unittest.mock import patch

if __package__:
    from .project_review import projects
else:
    from project_review import projects


def report(folders, files, roots=("/scan",), **kwargs):
    return dict(
        roots=list(roots),
        folders={p: dict(markers=m, metadata_only=False) for p, m in folders.items()},
        files={
            p: dict(size=size, mtime=12, metadata_only=False)
            for p, size in files.items()
        },
        **kwargs,
    )


def by_path(data):
    return {p["path"]: p for p in projects(data)}


class ProjectReviewTests(unittest.TestCase):
    def test_nested_markers_and_independent_checkouts(self):
        r = report(
            {
                "/scan/site": ["package.json"],
                "/scan/site/.git": [],
                "/scan/site/public": ["index.html"],
                "/scan/site/public/tags": ["index.html"],
                "/scan/site/sub": [".git"],
                "/scan/site/examples/demo": [],
            },
            {
                "/scan/site/.git/index": 65,
                "/scan/site/public/tags/index.html": 45,
                "/scan/site/sub/readme.md": 7,
                "/scan/site/examples/demo/run.py": 3,
                "/scan/site/examples/demo/test.py": 3,
                "/scan/site/examples/demo/demo.zip": 10,
            },
        )
        r["folders"]["/scan/site/.git"]["metadata_only"] = True
        r["files"]["/scan/site/.git/index"].update(metadata_only=True, mtime=99)
        rows = by_path(r)
        self.assertEqual(set(rows), {"/scan/site", "/scan/site/sub"})
        self.assertEqual(rows["/scan/site"]["size"], 126)
        self.assertEqual(rows["/scan/site"]["nested"], 1)
        self.assertEqual(rows["/scan/site"]["last"], 12)
        self.assertEqual(rows["/scan/site"]["comparable"], 4)
        self.assertEqual(sum(p["size"] for p in rows.values()), 133)

    def test_prototypes_without_git_or_manifest(self):
        r = report(
            {
                "/scan/video": [],
                "/scan/video/code": ["index.html"],
                "/scan/animation": [],
                "/scan/v1": ["index.html"],
                "/scan/conference": [],
            },
            {
                "/scan/video/final.mp4": 43,
                "/scan/video/voice.wav": 20,
                "/scan/video/code/index.html": 3,
                "/scan/video/qa/test.png": 17,
                "/scan/animation/a.MOTION": 9,
                "/scan/animation/b.motion": 10,
                "/scan/v1/index.html": 15,
                "/scan/conference/recording1.mp4": 200,
                "/scan/conference/recording2.mp4": 300,
            },
        )
        rows = by_path(r)
        self.assertEqual(set(rows), {"/scan/video", "/scan/animation", "/scan/v1"})
        self.assertIn("疑似音视频成品 1", rows["/scan/video"]["evidence"])
        self.assertEqual(rows["/scan/video"]["process_bytes"], 17)
        self.assertIn("可编辑工程 2", rows["/scan/animation"]["evidence"])
        self.assertEqual(rows["/scan/animation"]["priority"], "P2")

    def test_loose_single_file_and_no_vault_flood(self):
        r = report(
            {
                "/scan/Desktop": [],
                "/scan/vault": [".git", ".obsidian"],
                "/scan/vault/topic": ["index.html"],
            },
            {
                "/scan/Desktop/web.html": 88,
                "/scan/Desktop/receipt.pdf": 130,
                "/scan/vault/topic/index.html": 20,
                "/scan/file.motion": 12,
            },
            roots=("/scan/Desktop", "/scan/vault", "/scan/file.motion"),
        )
        self.assertEqual(
            set(by_path(r)), {"/scan/Desktop/web.html", "/scan/file.motion"}
        )

    def test_names_equal_does_not_mean_files_equal(self):
        r = report(
            {
                "/scan/a/Démo": [".git"],
                "/scan/b/de\u0301mo": [".git"],
            },
            {"/scan/a/Démo/x": 20, "/scan/b/de\u0301mo/x": 35},
        )
        a, b = projects(r)
        self.assertEqual(a["related"], [b["path"]])
        self.assertIn("同名", b["evidence"])
        self.assertNotIn("共享", b["evidence"])
        self.assertEqual(a["unmatched"], 1)
        self.assertEqual(b["priority"], "P1")

    def test_shared_content_distinct_from_internal_repetition(self):
        r = report(
            {
                "/scan/a": [".git"],
                "/scan/b": [".git"],
                "/scan/c": [".git"],
            },
            {
                "/scan/a/a": 8,
                "/scan/a/b": 4,
                "/scan/a/c": 6,
                "/scan/a/d": 6,
                "/scan/b/x": 8,
                "/scan/b/y": 4,
                "/scan/c/z": 8,
            },
            duplicates=[
                dict(paths=["/scan/a/a", "/scan/b/x", "/scan/c/z"]),
                dict(paths=["/scan/a/b", "/scan/b/y"]),
                dict(paths=["/scan/a/c", "/scan/a/d"]),
            ],
        )
        rows = by_path(r)
        self.assertEqual(rows["/scan/a"]["related"], ["/scan/b"])
        self.assertEqual(rows["/scan/c"]["related"], [])
        self.assertEqual(rows["/scan/a"]["unmatched"], 2)
        self.assertEqual(rows["/scan/b"]["unmatched"], 0)
        self.assertIn("共享 2", rows["/scan/b"]["evidence"])

    def test_links_are_evidence_not_extra_bytes(self):
        r = report(
            {
                "/scan/one": ["CLAUDE.md"],
                "/scan/two": [".git"],
                "/scan/three": [".git"],
            },
            {"/scan/one/CLAUDE.md": 4, "/scan/two/output": 9},
            links={
                "/scan/links/current": "../one",
                "/scan/two/internal": "output",
            },
            hardlinks={"/scan/three/alias": "/scan/two/output"},
        )
        r["files"]["/scan/two/output"]["nlink"] = 2
        rows = by_path(r)
        self.assertEqual(rows["/scan/one"]["priority"], "P0")
        self.assertIn("外部软链接", rows["/scan/one"]["evidence"])
        self.assertNotIn("软链接", rows["/scan/two"]["evidence"])
        self.assertEqual(rows["/scan/three"]["size"], 0)
        self.assertIn("硬链接", rows["/scan/three"]["evidence"])
        self.assertIsNone(rows["/scan/three"]["last"])

    def test_stable_questions_do_not_modify_input_or_check_outside_files(self):
        r = report(
            {
                "/scan/new": ["AGENTS.md"],
                "/scan/old": ["AGENTS.md"],
                "/scan/partial": [".git"],
            },
            {
                "/scan/new/test.txt": 4,
                "/scan/old/test.txt": 4,
                "/scan/partial/doc": 1,
            },
            errors={"/scan/partial/doc": "unreadable"},
        )
        r["files"]["/scan/old/test.txt"]["mtime"] = 0
        untouched = copy.deepcopy(r)
        with (
            patch("builtins.open", side_effect=AssertionError),
            patch("subprocess.run", side_effect=AssertionError),
        ):
            first, second, third = projects(r)
        self.assertEqual(first["priority"], "P0")
        self.assertEqual(first["comparable"], 0)
        self.assertEqual(second["priority"], third["priority"])
        self.assertEqual(second["question"], third["question"])
        self.assertTrue(
            all(p["question"].endswith("？") for p in (first, second, third))
        )
        self.assertEqual(untouched, r)


if __name__ == "__main__":
    unittest.main()
