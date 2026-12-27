"""Only synthetic in-memory snapshots. No access to real report files."""

import stat
import unittest

if __package__:
    from .review_changes import blocked_reason, describe
else:
    from review_changes import blocked_reason, describe

_NS = 1_700_000_000_123_456_789


def file(size=7, *, ino=2, mtime=_NS, ctime=_NS, perm=0o600, dev=1):
    return [dev, ino, size, mtime, ctime, 1, stat.S_IFREG | perm]


def folder():
    return [1, 5, 96, _NS, _NS, 2, stat.S_IFDIR | 0o700]


class Changes(unittest.TestCase):
    def test_same_tree_independent_of_order(self):
        a = {"": folder(), "a": file()}
        b = {"a": tuple(file()), "": folder()}
        self.assertEqual(describe(a, b), [])
        self.assertEqual(blocked_reason(a, b), "")

    def test_sizes_times_and_permissions(self):
        a = {"": file(1024)}
        b = {"": file(2**20, mtime=_NS + 1, ctime=_NS + 2, perm=0o644)}
        lines = describe(a, b)
        self.assertIn("大小 1 KiB → 1 MiB", lines)
        self.assertIn("同组用户权限 无 → 读，其他人权限 无 → 读", lines)
        self.assertIn(".123456789 →", lines[1])
        self.assertIn(".12345679", lines[1])
        self.assertIn(".123456791", lines[3])
        self.assertEqual(blocked_reason(a, b), "")
        lines = describe({"": file(2**20)}, {"": file(2**20 + 1)})
        self.assertEqual(lines, ["大小 1,048,576 字节 → 1,048,577 字节"])

    def test_nested_changes_with_unchanged_parent(self):
        a = {"": folder(), "子": folder(), "子/旧": file(), "子/稿": file()}
        b = {"": folder(), "子": folder(), "子/新": file(), "子/稿": file(50)}
        lines = describe(a, b)
        self.assertIn("新增 1 项，原位置找不到 1 项，另有 1 项属性变化", lines[0])
        self.assertIn("新增文件「子/新」", lines)
        self.assertIn("原位置找不到文件「子/旧」", lines)
        self.assertIn("「子/稿」大小 7 字节 → 50 字节", lines)
        self.assertEqual(blocked_reason(a, b), "")

    def test_many_changes_complete_and_deterministic(self):
        before = {"": folder()}
        after = {"": folder(), **{f"{i:02}": file() for i in reversed(range(43))}}
        lines = describe(before, after)
        self.assertEqual(len(lines), 44)
        self.assertIn("新增 43 项", lines[0])
        self.assertIn("「00」", lines[1])
        self.assertIn("「42」", lines[-1])

    def test_block_root_replacement_but_not_new_mount_identifier(self):
        a = {"": file()}
        b = {"": file(ino=6)}
        self.assertTrue(blocked_reason(a, b))
        self.assertIn("替换", describe(a, b)[0])
        self.assertTrue(blocked_reason(a, {"": folder()}))
        b = {"": file(ino=6, dev=2)}
        self.assertEqual(blocked_reason(a, b), "")
        self.assertIn("磁盘编号", describe(a, b)[0])

    def test_legacy_folder_totals_exclude_directory_entries(self):
        after = {"": folder(), "子": folder(), "子/稿": file(), "a": file(3)}
        old = {"size": 9, "count": 1, "type": "dir", "modified": None}
        lines = describe(None, after, old)
        self.assertIn("文件数 1 → 2", lines)
        self.assertIn("大小 9 字节 → 10 字节", lines)
        self.assertIn("无法确认内容", lines[-1])
        self.assertEqual(blocked_reason(None, after, old), "")
        self.assertTrue(blocked_reason(None, {"": file()}, old))

    def test_legacy_ambiguous_change_does_not_invent_details(self):
        old = {"size": 7, "modified": 1_700_000_000.1234567, "type": "file"}
        lines = describe(None, {"": file()}, old)
        self.assertIn("无法定位", lines[0])
        self.assertIn("大小、修改时间与旧报告一致", lines[0])
        self.assertIn("无法确认内容", lines[-1])
        self.assertIn("修改时间", describe(None, {"": file(mtime=0)}, old)[0])
        self.assertIn("无法定位", describe(None, {"": file()})[0])


if __name__ == "__main__":
    unittest.main()
