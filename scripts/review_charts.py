"""Derive two independent charts from the saved inventory without rescanning."""

import os
import re
import unicodedata
from collections import defaultdict
from pathlib import Path


def _ancestors(path):
    while True:
        parent = os.path.dirname(path)
        if not parent or parent == path:
            break
        yield parent
        path = parent


def _space(files, rows, total):
    """Give each byte one owner. Never offer a partial folder as a whole action."""
    main = {p: x for p, x in rows.items() if "main" in x["tags"]}
    ready = {p for p, x in main.items() if "ready" in x["tags"]}
    focus = ready | {
        p
        for p in main
        if p in files and files[p]["size"] >= min(100 * 1024**2, max(1, total // 10))
    }
    split = {parent for p in focus for parent in _ancestors(p)}
    owners = {}
    for p, row in sorted(main.items(), key=lambda pair: len(pair[0])):
        if p in split and p not in ready:
            continue
        if not any(a in owners for a in _ancestors(p)):
            owners[p] = row

    parts = {}
    rest = {"label": "其他内容", "bytes": 0, "files": 0, "ids": [], "other": True}
    for p, row in list(owners.items()):
        group = row.get("group") if p in ready else None
        # Multiple explicitly abandoned recordings often have no editorial title.
        if p in ready and not group and Path(p).suffix.lower() in _VIDEO:
            group = Path(p).parent.name + " · 视频"
        key = ("group", os.path.dirname(p), group) if group else ("item", p)
        bucket = parts.setdefault(
            key,
            {
                "label": group or row.get("title") or os.path.basename(p),
                "bytes": 0,
                "files": 0,
                "ids": [],
            },
        )
        bucket["ids"].append(row["id"])
        owners[p] = bucket

    lookup = dict(owners)
    for path, meta in files.items():
        if path in lookup:
            target = lookup[path]
        else:
            parents = []
            target = rest
            for d in _ancestors(path):
                if d in lookup:
                    target = lookup[d]
                    break
                parents.append(d)
            for d in parents:
                lookup[d] = target
        target["files"] += 1
        target["bytes"] += meta["size"]

    order = sorted((x for x in parts.values() if x["bytes"]), key=lambda x: -x["bytes"])
    for x in order[5:]:
        rest["bytes"] += x["bytes"]
        rest["files"] += x["files"]
        rest["ids"].extend(x["ids"])
    for x in parts.values():
        if not x["bytes"]:
            rest["files"] += x["files"]
    return order[:5] + ([rest] if rest["files"] else [])


_VIDEO = {".mp4", ".mov", ".m4v", ".mkv", ".webm"}
_TYPES = {
    "电子书": {".epub", ".mobi", ".azw3"},
    "图片与截图": {".png", ".jpg", ".jpeg", ".avif", ".gif", ".heic", ".webp"},
    "指南与笔记": {".md", ".txt", ".markdown", ".rtf"},
    "PDF 文档": {".pdf"},
    "演示文稿": {".ppt", ".pptx", ".key"},
    "视频素材": _VIDEO,
    "录音与音频": {".mp3", ".m4a", ".wav", ".aac", ".flac"},
}


def _key(text):
    return unicodedata.normalize("NFC", text).casefold()


def _suggestions(candidates):
    """Prefer named projects and their companion material over file extensions."""
    named, rest = defaultdict(list), []
    for p, row in candidates.items():
        if row.get("group"):
            named[row["group"]].append(p)
        else:
            rest.append(p)
    # A named collection like 'ABC 2026 · 书籍' may have related folders
    # 'ABC2026-课件' and 'ABC分享'. Ambiguous prefixes never join automatically.
    series = defaultdict(list)
    for label in named:
        match = re.fullmatch(r"([A-Z]{3,})\s*(20\d{2})\s*·\s*.+", label)
        if match:
            series[match[1]].append((match[2], label))
    by_type = defaultdict(list)
    projects = defaultdict(list)
    additions = defaultdict(list)
    for p in rest:
        base = os.path.basename(p)
        prefix = re.match(r"([A-Z]{3,})(20\d{2})?(?![a-zA-Z0-9])", base)
        match = series.get(prefix[1], []) if prefix else []
        if len(match) == 1 and (not prefix[2] or prefix[2] == match[0][0]):
            _year, label = match[0]
            additions[label].append(p)
            continue
        if candidates[p].get("type") == "dir" or "project" in candidates[p]["tags"]:
            continue
        suffix = Path(p).suffix.lower()
        for label, ext in _TYPES.items():
            if suffix in ext:
                # Group mixed project documents before falling back to extension.
                stem = re.match(r"^([^_.:·/\\-]{3,36})[-_·]", base)
                if stem and not stem[1].isdigit():
                    projects[stem[1].strip()].append((label, p))
                else:
                    by_type[label].append(p)
                break
    for title, entries in projects.items():
        if len({kind for kind, _ in entries}) >= 2:
            by_type[title + " · 相关资料"].extend(p for _, p in entries)
        else:
            for kind, p in entries:
                by_type[kind].append(p)
    for label, paths in additions.items():
        title = label.split("·", 1)[0].strip() + " · 资料"
        by_type[title].extend(named.pop(label) + paths)
    for label, paths in named.items():
        by_type[label].extend(paths)
    groups = []
    for label, paths in by_type.items():
        if len(paths) >= 2 and len({_key(os.path.basename(p)) for p in paths}) == len(
            paths
        ):
            groups.append({"label": label, "ids": [candidates[p]["id"] for p in paths]})
    return sorted(groups, key=lambda g: -len(g["ids"]))


def _desktop(r, rows):
    roots = set(r["roots"])
    desktops = {p for p in roots if os.path.basename(p) in {"桌面", "Desktop"}}
    scope = desktops or {p for p in roots if not roots.intersection(_ancestors(p))}
    label = "桌面" if desktops else "所选位置"
    if not desktops and len(scope) == 1:
        root = next(iter(scope))
        if root in r["folders"]:
            label = os.path.basename(root) or label
    visible = {
        p
        for kind in ("files", "folders", "links", "hardlinks")
        for p in r.get(kind, {})
        if (os.path.dirname(p) in scope or (p in scope and kind != "folders"))
        and not os.path.basename(p).startswith(".")
    }
    blocked = set()
    for p, x in rows.items():
        if (
            x.get("lock")
            or x.get("state")
            or x.get("refs")
            or {"risk", "ready", "check", "process"}.intersection(x["tags"])
        ):
            blocked.add(p)
            blocked.update(_ancestors(p))
    eligible = {
        p: x
        for p, x in rows.items()
        if p in visible
        and p not in blocked
        and "main" in x["tags"]
        and p not in r.get("links", {})
        and p not in r.get("hardlinks", {})
    }
    return {
        "label": label,
        "count": len(visible),
        "ids": [x["id"] for p, x in rows.items() if p in visible],
        "groups": _suggestions(eligible),
    }


def charts(r, items):
    """The inventory already counts hard links only once in its files mapping."""
    files = r["files"]
    rows = {x["path"]: x for x in items}
    total = sum(f["size"] for f in files.values())
    return {
        "total": total,
        "space": _space(files, rows, total),
        "desktop": _desktop(r, rows),
    }
