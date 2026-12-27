"""Isolated file fixtures and a mocked macOS trash command."""

import os
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

if __package__:
    from . import native_trash as trash
else:
    import native_trash as trash


class NativeTrash(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.fd = os.open(self.base, os.O_RDONLY | os.O_DIRECTORY)
        self.addCleanup(os.close, self.fd)
        self.source = self.base / "-测试 空格 ' $x"
        self.source.write_bytes(b"sample")
        self.expected = trash.stamp(self.source.lstat())
        runner = patch.object(trash.subprocess, "run")
        self.run = runner.start()
        self.addCleanup(runner.stop)
        self.run.return_value.returncode = 0

    def test_only_system_trash_on_supported_mac(self):
        destination = self.base / ".Trash"
        with (
            patch.object(trash.sys, "platform", "darwin"),
            patch.object(Path, "home", return_value=self.base),
            patch.object(os.path, "isfile", return_value=True),
            patch.object(os, "access", return_value=True) as access,
        ):
            self.assertTrue(trash.supported(destination))
            self.assertFalse(trash.supported(self.base / "other" / ".Trash"))
            access.return_value = False
            self.assertFalse(trash.supported(destination))
            access.return_value = True
            trash.sys.platform = "linux"
            self.assertFalse(trash.supported(destination))

    def test_single_absolute_argument_and_success(self):
        def simulate(args, **options):
            self.assertEqual(args, ["/usr/bin/trash", "-s", str(self.source)])
            self.assertFalse(options.get("shell"))
            self.assertGreater(options["timeout"], 0)
            self.source.rename(self.base / "mock-result")
            return subprocess.CompletedProcess(args, 0)

        self.run.side_effect = simulate
        trash.move(self.fd, self.source, self.expected)
        self.run.assert_called_once()
        self.assertEqual((self.base / "mock-result").read_bytes(), b"sample")

    def test_stale_parent_source_and_link_never_submitted(self):
        self.source.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "原件"):
            trash.move(self.fd, self.source, self.expected)
        link = self.base / "alias"
        link.symlink_to(self.source)
        with self.assertRaisesRegex(ValueError, "链接"):
            trash.move(self.fd, link, trash.stamp(link.lstat()))
        other = self.base / "other"
        other.mkdir()
        with self.assertRaisesRegex(ValueError, "上级目录"):
            trash.move(self.fd, other / self.source.name, self.expected)
        self.run.assert_not_called()

    def test_command_errors_and_false_success_never_delete(self):
        for side_effect, code, error in (
            (None, 0, "仍有同名"),
            (None, 1, "权限"),
            (PermissionError(), 0, "启动"),
            (subprocess.TimeoutExpired("mock", 30), 0, "超时"),
        ):
            with self.subTest(error=error):
                self.run.reset_mock()
                self.run.side_effect = side_effect
                self.run.return_value.returncode = code
                with self.assertRaisesRegex(ValueError, error):
                    trash.move(self.fd, self.source, self.expected)
                self.run.assert_called_once()
                self.assertEqual(self.source.read_bytes(), b"sample")
