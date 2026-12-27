"""Use macOS Trash without opening ~/.Trash or choosing a destination name."""

import os
import stat
import subprocess
import sys
from pathlib import Path

if __package__:
    from .file_inventory import stamp
else:
    from file_inventory import stamp

_TOOL = "/usr/bin/trash"


def supported(directory: Path) -> bool:
    """Never send a custom trash directory (including a test fixture) to macOS."""
    return (
        sys.platform == "darwin"
        and Path(directory) == Path.home() / ".Trash"
        and os.path.isfile(_TOOL)
        and os.access(_TOOL, os.X_OK)
    )


def _check_parent(fd, source):
    # The native tool takes an absolute path, whereas the caller inspected a
    # pinned directory. Recheck their identity on both sides of the hand-off.
    parent = source.parent.lstat()
    if not stat.S_ISDIR(parent.st_mode) or not os.path.samestat(parent, os.fstat(fd)):
        raise ValueError(f"上级目录已变化，请重新核验 {source}")


def move(parent_fd: int, source: Path, expected: tuple) -> None:
    """Move one rechecked item. macOS handles Trash collisions and restoration."""
    if source.anchor != "/" or ".." in source.parts or not source.name:
        raise ValueError("移到废纸篓需要已核对的本机绝对路径。")
    try:
        _check_parent(parent_fd, source)
        current = os.stat(source.name, dir_fd=parent_fd, follow_symlinks=False)
    except OSError as exc:
        raise ValueError(f"无法核对原位置，请检查路径和权限 {source}") from exc
    if stamp(current) != expected or not (
        stat.S_ISDIR(current.st_mode)
        or (stat.S_ISREG(current.st_mode) and current.st_nlink == 1)
    ):
        raise ValueError(f"原件或链接状态已变化，请重新核验 {source}")
    try:
        result = subprocess.run(
            [_TOOL, "-s", str(source)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=30,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise ValueError(
            f"系统响应超时，请先在访达核对原位置和废纸篓 {source}"
        ) from exc
    except OSError as exc:
        raise ValueError(f"无法启动系统废纸篓工具，请在访达中处理 {source}") from exc
    if result.returncode:
        raise ValueError(f"系统未确认移到废纸篓，请在访达检查原件和权限 {source}")
    try:
        _check_parent(parent_fd, source)
        try:
            os.stat(source.name, dir_fd=parent_fd, follow_symlinks=False)
        except FileNotFoundError:
            return
    except OSError as exc:
        raise ValueError(f"移动后无法核对原位置，请先在访达检查 {source}") from exc
    raise ValueError(f"原位置仍有同名项目，请核对原件和废纸篓 {source}")
