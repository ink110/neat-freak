"""Chart totals and grouping rules must use only the already scanned inventory."""

import unittest

if __package__:
    from .review_charts import charts
else:
    from review_charts import charts


def row(path, *tags, **kv):
    return {"id": path, "path": path, "tags": ["main", *tags], **kv}


def inventory(files, folders=(), roots=("/Desktop",)):
    return {
        "roots": roots,
        "files": {p: {"size": n} for p, n in files.items()},
        "folders": {p: {} for p in [*roots, *folders]},
        "links": {},
        "hardlinks": {},
    }


class ChartTests(unittest.TestCase):
    def test_choices_never_include_broad_partial_parents(self):
        p = "/Desktop/event"
        f = {p + "/a.mp4": 500, p + "/b.mp4": 200, p + "/notes.md": 1}
        rows = [
            row(p, type="dir"),
            row(p + "/a.mp4", "ready", group="原片"),
            row(p + "/b.mp4", "ready", group="原片"),
        ]
        r = inventory(f, [p])
        r["hardlinks"]["/Desktop/shared.mp4"] = p + "/a.mp4"
        c = charts(r, rows)
        self.assertEqual(c["total"], 701)
        self.assertEqual(c["desktop"]["count"], 2)
        self.assertEqual(c["desktop"]["ids"], [p])
        self.assertEqual(
            c["space"][0],
            {
                "label": "原片",
                "bytes": 700,
                "files": 2,
                "ids": [p + "/a.mp4", p + "/b.mp4"],
            },
        )
        self.assertEqual(c["space"][1]["ids"], [])
        self.assertEqual(c["space"][1]["bytes"], 1)

    def test_whole_ready_project_preserves_original_choice(self):
        parent = "/Desktop/project"
        video = parent + "/film.mov"
        c = charts(
            inventory({video: 300, parent + "/a": 1}, [parent]),
            [row(parent, "ready", type="dir"), row(video, "large")],
        )
        self.assertEqual(c["space"][0]["ids"], [parent])
        self.assertEqual(c["space"][0]["bytes"], 301)

    def test_five_largest_and_other_reconcile_even_with_missing_rows(self):
        files = {"/Desktop/f" + str(n): n for n in range(15)}
        c = charts(inventory(files), [row(p) for p in list(files)[:-1]])
        s = c["space"]
        self.assertEqual([x["bytes"] for x in s[:5]], [13, 12, 11, 10, 9])
        self.assertTrue(s[-1]["other"])
        self.assertEqual(len(s), 6)
        self.assertEqual(sum(x["files"] for x in s), len(files))
        self.assertEqual(sum(x["bytes"] for x in s), sum(files.values()))
        ids = [i for x in s for i in x["ids"]]
        self.assertEqual(len(ids), len(set(ids)))

    def test_desktop_excludes_hidden_nested_and_protected_actions(self):
        files = {
            "/Desktop/" + n: 4
            for n in [
                "a.md",
                "b.md",
                "c.md",
                "d.md",
                ".hidden",
                "sub/e.md",
                "f.md",
                "g.md",
                "h.md",
                "i.md",
            ]
        }
        files["/other/else.md"] = 4
        r = inventory(files, ["/Desktop/sub"], roots=("/Desktop", "/other"))
        r["links"]["/Desktop/alias"] = "/other"
        rows = [
            row("/Desktop/a.md"),
            row("/Desktop/b.md"),
            row("/Desktop/c.md", "ready"),
            row("/Desktop/d.md", lock="保护"),
            row("/Desktop/f.md", "check"),
            row("/Desktop/g.md", refs=[["in.md"]]),
            row("/Desktop/h.md", "risk"),
            row("/Desktop/i.md", state="暂停"),
        ]
        d = charts(r, rows)["desktop"]
        self.assertEqual(d["label"], "桌面")
        self.assertEqual(d["count"], 10)
        self.assertEqual(d["ids"], [x["id"] for x in rows])
        self.assertEqual(
            d["groups"],
            [{"label": "指南与笔记", "ids": ["/Desktop/a.md", "/Desktop/b.md"]}],
        )

    def test_project_semantics_before_types(self):
        files = {
            "/Desktop/" + n: 3
            for n in [
                "ABC2024-01.epub",
                "ABC2024-02.epub",
                "普通.epub",
                "读物.epub",
                "灯具设计-申请.pdf",
                "灯具设计-图标.png",
                "图1.png",
                "图2.png",
            ]
        }
        dirs = ["/Desktop/ABC2024-课件", "/Desktop/ABC分享", "/Desktop/ABC2023-课件"]
        rows = [
            row(p, group="ABC 2024 · 书籍" if "ABC" in p else "") for p in files
        ] + [row(p, type="dir") for p in dirs]
        groups = charts(inventory(files, dirs), rows)["desktop"]["groups"]
        self.assertEqual([len(g["ids"]) for g in groups], [4, 2, 2, 2])
        self.assertIn("/Desktop/ABC分享", groups[0]["ids"])
        self.assertNotIn("/Desktop/ABC2023-课件", groups[0]["ids"])
        self.assertTrue(any(g["label"] == "灯具设计 · 相关资料" for g in groups))
        ids = [i for x in groups for i in x["ids"]]
        self.assertEqual(len(ids), len(set(ids)))

    def test_group_ignores_folder_with_protected_child(self):
        a, b = "/Desktop/A", "/Desktop/B"
        c = b + "/retain.md"
        groups = charts(
            inventory({c: 10}, [a, b]),
            [row(a, group="配套"), row(b, group="配套"), row(c, lock="保留")],
        )["desktop"]["groups"]
        self.assertFalse(groups)

    def test_other_folder_and_empty_scan(self):
        root = "/archive"
        files = {root + "/a.pdf": 4, root + "/b.pdf": 6}
        c = charts(inventory(files, roots=(root,)), [row(p) for p in files])
        self.assertEqual(c["desktop"]["label"], "archive")
        self.assertEqual(len(c["desktop"]["groups"]), 1)
        c = charts(inventory({}), [])
        self.assertEqual(c["space"], [])
        self.assertEqual(c["desktop"]["count"], 0)
