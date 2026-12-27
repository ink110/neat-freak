"""Explain two already validated local snapshots without reading paths or contents.

Each snapshot maps relative names ('' for the selection) to the six integers
from file_inventory.stamp followed by st_mode. Legacy reports have no tree.
"""

import stat
from datetime import datetime

_SECOND = 1_000_000_000
_KIND = {"dir": "文件夹", "file": "文件"}


def _kind(row):
    return "文件夹" if stat.S_ISDIR(row[6]) else "文件"


def _size(n):
    for power, unit in ((40, "TiB"), (30, "GiB"), (20, "MiB"), (10, "KiB")):
        if n >= 1 << power:
            return f"{n / (1 << power):.2f}".rstrip("0").rstrip(".") + " " + unit
    return f"{n} 字节"


def _sizes(label, old, new):
    a, b = _size(old), _size(new)
    if a == b:
        a, b = f"{old:,} 字节", f"{new:,} 字节"
    return f"{label} {a} → {b}"


def _time(ns, precise):
    seconds, fraction = divmod(ns, _SECOND)
    try:
        result = datetime.fromtimestamp(seconds).strftime("%Y-%m-%d %H:%M:%S")
    except (OSError, ValueError, OverflowError):
        return f"{ns} 纳秒"
    if precise and fraction:
        result += f".{fraction:09d}".rstrip("0")
    return result


def _times(label, old, new):
    precise = old // _SECOND == new // _SECOND
    a, b = _time(old, precise), _time(new, precise)
    if a[:11] == b[:11] and a[10:11] == " ":
        b = b[11:]
    return f"{label} {a} → {b}"


def _permissions(old, new):
    def readable(bits):
        label = "进入" if stat.S_ISDIR(new) else "执行"
        return (
            "、".join(
                name for bit, name in ((4, "读"), (2, "写"), (1, label)) if bits & bit
            )
            or "无"
        )

    changes = []
    for shift, group in ((6, "所有者"), (3, "同组用户"), (0, "其他人")):
        a, b = (old >> shift) & 7, (new >> shift) & 7
        if a != b:
            changes.append(f"{group}权限 {readable(a)} → {readable(b)}")
    if (old ^ new) & 0o7000:
        changes.append(f"特殊权限 {stat.S_IMODE(old):04o} → {stat.S_IMODE(new):04o}")
    return "，".join(changes)


def _attributes(old, new):
    lines = []
    if _kind(old) != _kind(new):
        return [f"类型 {_kind(old)} → {_kind(new)}"]
    if old[2] != new[2]:
        label = "目录记录大小" if stat.S_ISDIR(old[6]) else "大小"
        lines.append(_sizes(label, old[2], new[2]))
    if old[3] != new[3]:
        lines.append(_times("修改时间", old[3], new[3]))
    if old[0] != new[0]:
        lines.append(f"磁盘编号 {old[0]} → {new[0]}，无法据此确认是否为同一原件")
    elif old[1] != new[1]:
        lines.append(f"{_kind(old)}编号 {old[1]} → {new[1]}，同名原件可能已被替换")
    if old[6] != new[6]:
        lines.append(_permissions(old[6], new[6]))
    if old[5] != new[5]:
        lines.append(f"链接数 {old[5]} → {new[5]}")
    if old[4] != new[4] and (old[4], new[4]) != (old[3], new[3]):
        lines.append(_times("属性记录时间", old[4], new[4]))
    return lines


def blocked_reason(before, after, legacy=None):
    """Never transfer an old decision to a known different root object."""
    current = after[""]
    previous = _kind(before[""]) if before else _KIND.get((legacy or {}).get("type"))
    if previous and previous != _kind(current):
        return "原位置的类型已改变。请撤回这项，单独体检当前原件。"
    if before:
        old = before[""]
        if old[0] == current[0] and old[1] != current[1]:
            return "原位置可能已换成另一份资料。请撤回这项，单独体检当前原件。"
    return ""


def _legacy(old, after):
    current = after[""]
    kind = _KIND.get(old.get("type"))
    lines = []
    if kind and kind != _kind(current):
        lines.append(f"类型 {kind} → {_kind(current)}")
    else:
        size = current[2]
        if stat.S_ISDIR(current[6]):
            files = [row[2] for row in after.values() if stat.S_ISREG(row[6])]
            size = sum(files)
            if old.get("count") is not None and old["count"] != len(files):
                lines.append(f"文件数 {old['count']} → {len(files)}")
        if old.get("size") is not None and old["size"] != size:
            lines.append(_sizes("大小", old["size"], size))
        # Legacy timestamps were stored as floating-point seconds.
        modified = old.get("modified")
        sec, ns = divmod(current[3], _SECOND)
        if modified is not None and modified != sec + ns / _SECOND:
            lines.append(_times("修改时间", round(modified * _SECOND), current[3]))
    if not lines:
        checked = [
            label
            for key, label in (
                ("size", "大小"),
                ("modified", "修改时间"),
                ("count", "文件数"),
            )
            if old.get(key) is not None and (key != "count" or stat.S_ISDIR(current[6]))
        ]
        same = "、".join(checked) + "与旧报告一致，但" if checked else ""
        lines.append(f"{same}校验记录不一致，无法定位具体变化。")
    missing = "完整属性和子项明细" if stat.S_ISDIR(current[6]) else "完整属性"
    lines.append(f"旧报告未保存{missing}，无法确认内容是否变化。")
    return lines


def describe(before, after, legacy=None):
    """Return evidence for one selection. Long child lists fold in the UI."""
    if not before:
        return _legacy(legacy or {}, after)
    lines = _attributes(before[""], after[""])
    added = after.keys() - before.keys()
    removed = before.keys() - after.keys()
    changed = [
        name
        for name in before.keys() & after.keys()
        if name and tuple(before[name]) != tuple(after[name])
    ]
    total = len(added) + len(removed) + len(changed)
    if not total:
        return lines
    lines = [line for line in lines if not line.startswith(("目录记录大小", "链接数"))]
    lines.insert(
        0,
        f"文件夹内新增 {len(added)} 项，原位置找不到 {len(removed)} 项，"
        f"另有 {len(changed)} 项属性变化。",
    )
    # Surface changes to actual files before routine parent directory updates.
    changed.sort(key=lambda name: (stat.S_ISDIR(after[name][6]), name))
    names = sorted(added) + changed + sorted(removed)
    for name in names:
        if name in added:
            lines.append(f"新增{_kind(after[name])}「{name}」")
        elif name in removed:
            lines.append(f"原位置找不到{_kind(before[name])}「{name}」")
        else:
            detail = "，".join(_attributes(before[name], after[name]))
            lines.append(f"「{name}」{detail}")
    return lines
