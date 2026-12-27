"""Synthetic, offline tests. All input files live in a disposable directory."""

import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import quote

if __package__:
    from . import file_context as context
else:
    import file_context as context


@unittest.skipUnless(
    os.name == "posix" and hasattr(os, "O_NOFOLLOW"), "POSIX file descriptors"
)
class ContextTests(unittest.TestCase):
    def setUp(self):
        # macOS redirects /var and /tmp. Resolve only the fixture root.
        tmp = tempfile.TemporaryDirectory(dir=Path(tempfile.gettempdir()).resolve())
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.files = {}

    def add(self, name, text=""):
        p = self.base / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(text if isinstance(text, bytes) else text.encode())
        self.files[str(p)] = self.row(p)
        return str(p)

    @staticmethod
    def row(p):
        s = p.stat()
        return {
            "size": s.st_size,
            "mtime": s.st_mtime,
            "metadata_only": False,
            "nlink": s.st_nlink,
            "stamp": context.stamp(s),
        }

    def test_absolute_url_name_and_dir(self):
        target = self.add("课程 甲/步骤 三.pdf")
        folder = str(Path(target).parent)
        source = self.add(
            "入口.html",
            "private example\n"
            + '<a href="file://'
            + quote(target)
            + '#p3">click</a>\n'
            + "请看 [[步骤 三.pdf|打开]] 和 步骤 三.pdf",
        )
        result = context.scan_context(self.files, [folder, target])
        hits = [
            (h["target"], h["source"], h["line"], h["kind"]) for h in result["mentions"]
        ]
        self.assertCountEqual(
            hits,
            [
                (folder, source, 2, "absolute"),
                (target, source, 2, "absolute"),
                (target, source, 3, "filename"),
            ],
        )
        self.assertNotIn("private example", json.dumps(result))
        self.assertEqual((result["scanned"], result["skipped"]), (1, 1))

    def test_manuscript_shortened_path_is_only_a_hint(self):
        target = self.add("footage/raw video.mp4")
        self.add(
            "article.md",
            "来源 "
            + chr(96)
            + "素材/raw video.mp4"
            + chr(96)
            + "\nhttps://site.invalid/raw%20video.mp4",
        )
        hits = context.scan_context(self.files, [target])["mentions"]
        self.assertEqual([(h["line"], h["kind"]) for h in hits], [(1, "filename")])

    def test_same_name_ambiguity_and_boundaries(self):
        left = self.add("one/shared.png")
        right = self.add("two/shared.png")
        generic = self.add("two/index.md")
        self.add(
            "readme.md",
            "other-shared.png shared.png.bak index.md\n"
            + "[[shared.png]]\n"
            + left
            + "\n"
            + generic,
        )
        result = context.scan_context(self.files, [left, right, generic])
        hits = [(h["target"], h["line"], h["kind"]) for h in result["mentions"]]
        self.assertCountEqual(
            hits,
            [
                (left, 2, "ambiguous"),
                (right, 2, "ambiguous"),
                (left, 3, "absolute"),
                (generic, 4, "absolute"),
            ],
        )
        one = context.scan_context(self.files, [left])
        self.assertEqual(one["mentions"][0]["kind"], "ambiguous")

    def test_external_relative_paths_to_listed_directory_members(self):
        logo = self.add("桌面/旧设计项目/标志.ai")
        folder = str(Path(logo).parent)
        source = self.add(
            "资料/文章/使用说明.md",
            "[设计稿](../../桌面/旧设计项目/标志.ai#版本)\n"
            "![[../../桌面/旧设计项目/标志.ai|原稿]]\n"
            "../../桌面/旧设计项目/标志.ai\n"
            "[目录](../../桌面/旧设计项目/)\n"
            "[原稿](" + logo + ")",
        )
        result = context.scan_context(self.files, [folder])
        for hit in result["mentions"]:
            self.assertEqual(hit["target_type"], "directory")
            self.assertEqual(hit["scope"], "external")
            self.assertEqual(hit["source"], source)
            self.assertEqual(hit["target"], folder)
        self.assertEqual(
            [(h["line"], h["kind"], h["member"]) for h in result["mentions"]],
            [
                (1, "relative", logo),
                (2, "relative", logo),
                (3, "relative", logo),
                (4, "relative", folder),
                (5, "absolute", logo),
            ],
        )

    def test_nested_targets_internal_and_sibling_folder(self):
        logo = self.add("design/assets/图 标(1).ai")
        folder = str(self.base / "design")
        assets = str(self.base / "design/assets")
        outside = self.add(
            "design-old/example.html",
            '<img src="../design/assets/' + quote("图 标(1).ai") + '?size=2">',
        )
        inside = self.add("design/readme.md", "![logo](<assets/图 标(1).ai>)")
        result = context.scan_context(self.files, [folder, assets, logo])
        self.assertCountEqual(
            [
                (h["source"], h["target"], h.get("scope"), h["kind"])
                for h in result["mentions"]
            ],
            [
                (outside, folder, "external", "relative"),
                (outside, assets, "external", "relative"),
                (inside, folder, "internal", "relative"),
                (inside, assets, "external", "relative"),
                (outside, logo, None, "relative"),
                (inside, logo, None, "relative"),
            ],
        )

    def test_no_directory_match_on_unknown_protected_or_remote_paths(self):
        self.add("target/photo.png")
        other = self.add("target/other.png")
        self.files[other]["metadata_only"] = True
        self.add("target/.secrets/note.md")
        self.add("elsewhere/photo.png")
        folder = str(self.base / "target")
        self.add(
            "source.md",
            "see photo.png\n"
            "[a](elsewhere/photo.png) [b](target/missing.png)\n"
            "[c](target/.secrets/note.md) [d](target/other.png)\n"
            "https://example.org/target/photo.png\n"
            "[e](//host/target/photo.png) [f](file://host/target/photo.png)\n"
            + folder
            + "/not-in-inventory.png",
        )
        result = context.scan_context(self.files, [folder])
        self.assertEqual(result["mentions"], [])

    def test_internal_references_do_not_crowd_out_inbound_links(self):
        page = self.add("project/page.md")
        folder = str(self.base / "project")
        self.add(
            "project/source.md", "[[page]]\n[[page.md]]\n[local](page.md)\n" + page
        )
        external = self.add("z.canvas", '{"file":"project/page.md"}')
        with patch.object(context, "MAX_INTERNAL", 1):
            result = context.scan_context(self.files, [folder])
        self.assertTrue(result["mentions_truncated"])
        self.assertTrue(result["internal_truncated"])
        self.assertEqual(
            [(h["scope"], h["kind"]) for h in result["mentions"]],
            [
                ("internal", "relative"),
                ("internal", "absolute"),
                ("external", "relative"),
            ],
        )
        self.assertEqual(result["mentions"][-1]["source"], external)

    def test_per_file_path_limit_and_non_ascii_filenames(self):
        graphic = self.add("project/图(1).ai")
        target = str(self.base / "project")
        self.add("a.md", '[1](project/图(1).ai "预览")\n[2](project/图(1).ai)')
        self.add("b.txt", "project%2F图%281%29.ai")
        self.add("project/index.html", '<img src="图(1).ai">')
        with patch.object(context, "MAX_PATHS_PER_FILE", 1):
            result = context.scan_context(self.files, [target])
        self.assertTrue(result["paths_truncated"])
        self.assertTrue(result["mentions_truncated"])
        self.assertEqual([h["member"] for h in result["mentions"]], [graphic] * 3)
        self.assertEqual([h["line"] for h in result["mentions"]], [1, 1, 1])

    def test_only_listed_files_no_link_traversal(self):
        self.add("not listed.md", "piece.jpg")
        target = self.add("piece.jpg", "a")
        source = self.add("in scope.md", "safe\n[other](not%20listed.md)")
        with patch.object(context, "_read", wraps=context._read) as read:
            result = context.scan_context({source: self.files[source]}, [target])
        self.assertEqual(result["mentions"], [])
        self.assertEqual(read.call_count, 1)
        self.assertEqual(read.call_args.args[0], Path(source))

    def test_sensitive_metadata_and_hardlinks(self):
        for path in (
            "密码表.md",
            "keys/secret.txt",
            "03-memory/a.md",
            "AI会话记录/a.md",
            ".hidden/a.md",
            "node_modules/a.md",
            "sessions/notes.md",
            "links.md",
        ):
            self.add(path, "piece.jpg")
        os.link(self.base / "links.md", self.base / "alias")
        note = self.add("meta.md", "piece.jpg")
        self.files[note]["metadata_only"] = True
        with patch.object(context, "_read", wraps=context._read) as read:
            result = context.scan_context(self.files, [str(self.base / "piece.jpg")])
        self.assertEqual(result["scanned"], 0)
        self.assertEqual(result["skip_reasons"]["protected"], 8)
        self.assertEqual(read.call_count, 1)  # Only the stale single-link record.
        self.assertEqual(result["mentions"], [])

    def test_linked_parent_replacement_and_modified_sources(self):
        target = str(self.base / "piece.jpg")
        old = self.add("child/note.md", "piece.jpg")
        (self.base / "child").rename(self.base / "moved")
        (self.base / "child").symlink_to(self.base / "moved", target_is_directory=True)
        link = self.base / "alias.md"
        link.symlink_to(self.base / "moved/note.md")
        self.files[str(link)] = self.files[old]
        changed = Path(self.add("changed.md", "piece.jpg"))
        changed.write_text("piece.jpg now changed")
        replaced = Path(self.add("replaced.md", "piece.jpg"))
        initial = replaced.stat()
        replaced.rename(self.base / "original")
        replaced.write_text("piece.jpg")
        os.utime(replaced, ns=(initial.st_atime_ns, initial.st_mtime_ns))
        result = context.scan_context(self.files, [target])
        self.assertEqual(result["mentions"], [])
        self.assertEqual(result["skip_reasons"], {"changed_or_unavailable": 4})

    def test_markdown_acquisition_header_only_variants(self):
        text = "保留链接和内容中的数字 17 以及反例。\n" * 25 + "![[原图.png]]"
        a = self.add(
            "a.md",
            "---\ntitle: 首发\n---\n> 原文：[网页](https://example.org)\n"
            + text
            + "\n[Eagle](eagle://item/abcd)\n",
        )
        b = self.add(
            "b.markdown",
            "---\ntitle: 转载\n---\n> 专辑：[选读](https://example.org)\n"
            + text
            + "\n[Eagle](eagle://item/1234)\n",
        )
        self.add("c.md", Path(a).read_bytes())
        self.add("d.md", text.replace("17", "18"))
        self.add("e.md", text.replace("原图", "替换图"))
        self.add("f.md", "---\ntitle: 没有结束符\n" + text)
        self.add("short.md", "---\ntitle: 短\n---\n示例")
        self.add("short2.md", "示例")
        self.add("other.txt", text)
        self.assertEqual(context.scan_context(self.files, [])["similar"], [])
        result = context.scan_context(self.files, [], near=True)
        self.assertEqual(
            result["similar"],
            [
                {"paths": [a, b], "kind": "same_body", "review_only": True},
            ],
        )
        self.assertNotIn("保留链接", json.dumps(result, ensure_ascii=False))

    def test_raw_duplicates_and_binary_are_not_similar(self):
        self.add("left.md", "同" * 500)
        self.add("right.md", "同" * 500)
        self.add("broken.md", b"\xff\xfe")
        self.add("binary.md", b"hidden\x00data")
        result = context.scan_context(self.files, [], near=True)
        self.assertEqual(result["similar"], [])
        self.assertEqual(result["skip_reasons"], {"not_utf8_text": 2})

    def test_changed_during_read_suppresses_output(self):
        note = Path(self.add("note.md", "a.png"))
        fdopen = os.fdopen

        def replacement(fd, *args, **kwargs):
            stream = fdopen(fd, *args, **kwargs)
            read = stream.read

            def mutate(size):
                data = read(size)
                note.write_text("changed")
                return data

            stream.read = mutate
            return stream

        with patch.object(os, "fdopen", replacement):
            result = context.scan_context(self.files, [str(self.base / "a.png")])
        self.assertEqual(result["mentions"], [])
        self.assertEqual(result["skip_reasons"], {"changed_or_unavailable": 1})

    def test_minimal_inventory_unsupported_and_unlisted_paths(self):
        note = self.add("note.md", "a.png")
        self.files[note].pop("stamp")
        self.files["relative.md"] = self.files[note]
        self.files[str(self.base) + "/../outside.md"] = self.files[note]
        targets = [str(self.base / "a.png"), "relative.md"]
        result = context.scan_context(self.files, targets)
        self.assertEqual(result["ignored_targets"], 1)
        self.assertEqual((result["scanned"], result["skipped"]), (1, 2))
        self.assertEqual(len(result["mentions"]), 1)
        with patch.object(os, "supports_dir_fd", set()):
            result = context.scan_context(self.files, targets)
        self.assertEqual(result["skip_reasons"]["unsupported_platform"], 1)
        self.assertEqual(result["mentions"], [])

    def test_report_and_read_limits(self):
        self.add("1.md", "a.png\na.png\na.png")
        self.add("2.md", "a.png")
        with patch.object(context, "MAX_MENTIONS", 2):
            result = context.scan_context(self.files, [str(self.base / "a.png")])
        self.assertEqual(len(result["mentions"]), 2)
        self.assertTrue(result["mentions_truncated"])
        self.assertEqual(result["skip_reasons"], {"mentions_limit": 1})
        with patch.object(context, "MAX_TOTAL", 18):
            result = context.scan_context(self.files, [str(self.base / "a.png")])
        self.assertEqual(result["skip_reasons"], {"size_or_budget": 1})


if __name__ == "__main__":
    unittest.main()
