"""Read-only filesystem and Spotlight evidence for explicitly listed paths.

Times are Unix seconds. Spotlight's last-use date is optional and never
replaced by atime, ctime, an inventory time, or a descendant's timestamp.
"""

import math
import os
import stat
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

if __package__:
    from .file_inventory import absolute, protected, safe_parents, stamp
else:
    from file_inventory import absolute, protected, safe_parents, stamp


_BATCH = 96
_BUDGET = 12.0
_UNAVAILABLE = "Spotlight 没有返回使用记录，无法判断上次使用时间。"
_LIMIT = "本次元数据查询超时，最后使用时间未知。"
_NOTE = "取自 Spotlight。记录可能来自系统或应用，无法确认使用者和具体操作。"


def _number(value):
    if (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
    ):
        return value
    return None


def _parse_date(raw):
    try:
        return datetime.strptime(
            raw.decode("ascii"), "%Y-%m-%d %H:%M:%S %z"
        ).timestamp()
    except (ValueError, OverflowError, OSError):
        return None


def _query(batch, deadline, depth=0):
    """Never associate a partial mdls reply with the wrong set of paths."""
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        return [(None, _LIMIT)] * len(batch)
    try:
        run = subprocess.run(
            [
                "/usr/bin/mdls",
                "-raw",
                "-nullMarker",
                "-",
                "-name",
                "kMDItemLastUsedDate",
                *batch,
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            check=False,
            timeout=min(2.0, remaining),
        )
    except subprocess.TimeoutExpired:
        return [(None, _LIMIT)] * len(batch)
    except OSError:
        return [(None, _UNAVAILABLE)] * len(batch)
    values = run.stdout.split(b"\x00")
    if run.returncode or len(values) != len(batch):
        # A disappearing file can abort mdls. Bound retries for missing indexes.
        if len(batch) > 1 and depth < 3:
            mid = len(batch) // 2
            return _query(batch[:mid], deadline, depth + 1) + _query(
                batch[mid:], deadline, depth + 1
            )
        return [(None, _UNAVAILABLE)] * len(batch)
    dates = [_parse_date(value) if value != b"-" else None for value in values]
    return [(t, _NOTE if t is not None else _UNAVAILABLE) for t in dates]


def _recent(folders, files):
    """Most recently modified visible descendant, in O(files * path depth)."""
    latest = {}
    if not folders:
        return latest
    for path, entry in files.items():
        when = _number(entry.get("mtime"))
        if when is None or entry.get("metadata_only") or not os.path.isabs(path):
            continue
        path = os.fspath(path)
        name = os.path.basename(path)
        if name.startswith(".") or protected(Path(name)):
            continue
        child = path
        while True:
            parent = os.path.dirname(child)
            if not parent or parent == child:
                break
            if parent in folders:
                if parent not in latest or latest[parent][0] < when:
                    latest[parent] = (when, path)
            if os.path.basename(parent).startswith("."):
                break
            child = parent
    return latest


def _event(row, when, text, source):
    if when is not None:
        row["events"].append({"time": when, "text": text, "source": source})


def histories(paths, files=None):
    """Return creation, modification, optional usage and dated evidence per path.

    'files' can be the inventory's 'files' mapping. It supplies metadata, never
    new paths to inspect. Directories are not enumerated by this function.
    """
    files = files or {}
    result = {}
    pending = {}
    folders = set()
    for name in paths:
        path = os.path.abspath(os.path.expanduser(os.fspath(name)))
        if path in result:
            continue
        row = result[path] = dict(
            created=None,
            modified=None,
            lastUsed=None,
            events=[],
            usageNote="无法读取文件元数据，使用时间未知。",
        )
        try:
            p = absolute(path)
            if protected(p) or not safe_parents(p):
                row["usageNote"] = "受保护路径或链接，未查询使用记录。"
                continue
            s = p.lstat()
        except (OSError, ValueError):
            continue
        entry = files.get(path, {})
        if entry.get("stamp") and tuple(entry["stamp"]) != stamp(s):
            row["usageNote"] = "文件自扫描后有变化，请重新体检。"
            continue
        directory = stat.S_ISDIR(s.st_mode)
        link = stat.S_ISLNK(s.st_mode)
        if not (directory or link or stat.S_ISREG(s.st_mode)):
            row["usageNote"] = "特殊文件，未查询使用记录。"
            continue
        created = row["created"] = _number(getattr(s, "st_birthtime", None))
        changed = row["modified"] = _number(s.st_mtime)
        obj = "目录" if directory else "链接" if link else "文件"
        _event(row, created, f"{obj}创建时间记录", "文件系统 · 创建")
        change = "目录项最后变动" if directory else f"{obj}最后修改"
        if changed is not None and created is not None and changed < created:
            change += "（早于本地创建记录，可能沿用了原时间）"
        _event(row, changed, change, "文件系统 · 修改")
        if directory:
            folders.add(path)
        if link or entry.get("metadata_only") or getattr(s, "st_flags", 0) & 0x40000000:
            row["usageNote"] = "链接、受保护项或云端占位文件，未查询使用记录。"
        elif sys.platform == "darwin":
            pending[path] = (str(p), stamp(s))
        else:
            row["usageNote"] = "当前系统不提供 macOS Spotlight 使用记录。"

    for folder, (when, child) in _recent(folders, files).items():
        relative = os.path.relpath(child, folder)
        _event(
            result[folder],
            when,
            f"已查子文件中最近修改的是「{relative}」",
            "扫描清单 · 修改",
        )

    names = list(pending)
    deadline = time.monotonic() + _BUDGET
    for i in range(0, len(names), _BATCH):
        batch = names[i : i + _BATCH]
        values = _query([pending[name][0] for name in batch], deadline)
        for path, (when, note) in zip(batch, values):
            row = result[path]
            if when is not None:
                canonical, before = pending[path]
                try:
                    if stamp(os.lstat(canonical)) != before:
                        raise OSError("changed")
                except OSError:
                    when, note = None, "查询中对象发生变化，未采用使用记录。"
            if when is not None and row["created"] is not None:
                if int(when) == int(row["created"]):
                    note = "Spotlight 使用记录与创建时间在同一秒，不能证明曾打开过。"
                elif when < row["created"]:
                    note = (
                        "Spotlight 使用记录早于本地创建时间，可能保留了原文件的记录。"
                    )
            row.update(lastUsed=when, usageNote=note)
            _event(row, when, "系统记录了最后一次使用", "Spotlight · 最后使用")
    for row in result.values():
        row["events"].sort(key=lambda e: e["time"], reverse=True)
    return result
