"""Build a self-contained planning page and a separate local operation manifest."""

import base64
import collections
import gzip
import hashlib
import json
import os
import secrets
import shlex
import stat
import sys
from pathlib import Path

from file_inventory import absolute, meta_dir, protected, stamp
from file_inventory import key as path_key
from review_history import histories

HERE = Path(__file__).resolve().parent
DETAIL_ONLY = "这份明细只核过文件内容，需先核对所属项目与外部引用。"
RECOLLECTION = {"purpose", "outcome", "basis"}
NOTE_TEXT = {"title", "why", "advice", "subtitle", "group", "lock"} | RECOLLECTION
PREVIEW_LIMIT = 256 * 1024
PREVIEW_BUDGET = 12 * 1024**2
PREVIEW_TYPES = {
    "data:image/jpeg;base64": (b"\xff\xd8\xff", b"\xff\xda", b"\xff\xd9"),
    "data:image/png;base64": (
        b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR",
        b"IDAT",
        b"\0\0\0\0IEND\xaeB\x60\x82",
    ),
}


def encode(value):
    # JSON inside a script data block must never terminate the enclosing element.
    return (
        json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )


def digest(path):
    return hashlib.sha256(os.fsencode(path)).hexdigest()[:20]


def _preview_size(image):
    """Only accept embedded previews. Never open a path or fetch a URL."""
    if (
        not isinstance(image, dict)
        or set(image) != {"label", "src"}
        or not isinstance(image["label"], str)
        or not image["label"].strip()
        or not isinstance(image["src"], str)
    ):
        raise ValueError("每张预览只接受非空 label 文本和 src 图片数据")
    kind, _, payload = image["src"].partition(",")
    if kind not in PREVIEW_TYPES:
        raise ValueError("预览仅接受嵌入的 JPEG 或 PNG 图片")
    if len(payload) > 4 * ((PREVIEW_LIMIT + 2) // 3):
        raise ValueError("每张预览不得超过 256 KiB")
    try:
        raw = base64.b64decode(payload, validate=True)
    except ValueError as exc:
        raise ValueError("预览的 Base64 编码无效") from exc
    if len(raw) > PREVIEW_LIMIT:
        raise ValueError("每张预览不得超过 256 KiB")
    head, data_marker, tail = PREVIEW_TYPES[kind]
    if not raw.startswith(head) or data_marker not in raw or not raw.endswith(tail):
        raise ValueError("预览图片的文件签名与声明格式不符，或数据不完整")
    return len(raw)


def _check_description(fields, preview_bytes):
    for key in RECOLLECTION.intersection(fields):
        if not isinstance(fields[key], str):
            raise ValueError(f"{key} 应为文本")  # noqa: TRY004  JSON input validation for the CLI
    if "process" in fields and not isinstance(fields["process"], bool):
        raise ValueError("process 应为布尔值 true 或 false")
    previews = fields.get("previews", [])
    if not isinstance(previews, list) or len(previews) > 3:
        raise ValueError("previews 应为最多包含 3 张图片的数组")
    for image in previews:
        preview_bytes += _preview_size(image)
        if preview_bytes > PREVIEW_BUDGET:
            raise ValueError("报告中的预览图片合计不得超过 12 MiB")
    return preview_bytes


def read_notes(path, report):
    """Optional, local descriptions. No command, permission or decision fields."""
    with open(path, encoding="utf-8") as stream:
        raw = json.load(stream)
    if not isinstance(raw, dict):
        raise ValueError("说明文件应为路径到说明的 JSON 对象")  # noqa: TRY004  JSON input validation for the CLI
    known = set(report["files"]) | set(report["folders"]) | set(report["links"])
    notes = {}
    preview_bytes = 0
    for name, fields in raw.items():
        path = str(absolute(name))
        if path not in known or not isinstance(fields, dict):
            raise ValueError("说明路径不在扫描清单中或说明格式不正确")
        preview_bytes = _check_description(fields, preview_bytes)
        if any(
            k not in NOTE_TEXT or not isinstance(v, str)
            for k, v in fields.items()
            if k not in {"process", "previews"}
        ):
            raise ValueError(
                "说明仅接受 title、why、advice、subtitle、group、lock、purpose、"
                "outcome、basis 文本、process 布尔值和 previews 预览数组"
            )
        notes[path] = dict(
            fields, tags=["main"] + (["merge"] if fields.get("group") else [])
        )
    return notes


def _describe(row, note, report):
    """Explain observable clues without treating filenames as intent or activity."""
    path = row["path"]
    item = Path(path)
    purpose = note.get("purpose", "").strip()
    outcome = note.get("outcome", "").strip()
    basis = note.get("basis", "").strip()
    if note.get("previews"):
        row["previews"] = note["previews"]
    if note.get("process") and "process" not in row["tags"]:
        row["tags"].append("process")
    sources = ["补充说明"] if purpose or outcome else []
    if not outcome:
        parent = item.parent.name or str(item.parent)
        if path in report["links"]:
            outcome = f"「{parent}」中的快捷入口，指向 {report['links'][path]}。"
            sources.append("链接目标")
        elif path in report["folders"]:
            entries = [
                name
                for name in ("README.md", "SKILL.md", "index.html", "package.json")
                if str(item / name) in report["files"]
            ]
            clues = []
            if entries:
                clues.append("内有 " + "、".join(entries[:3]))
            if row.get("lastFile") and row["lastFile"] not in entries[:3]:
                clues.append("最近修改的文件是 " + row["lastFile"])
            if not clues:
                clues.append(f"位于「{parent}」")
                if "count" in row:
                    clues.append(f"已统计 {row['count']} 个文件")
            outcome = "，".join(clues) + "。"
            sources.append("目录清单")
        else:
            from review_charts import _TYPES

            ext = item.suffix.lower()
            category = next(
                (k for k, suffixes in _TYPES.items() if ext in suffixes), "文件"
            )
            outcome = f"「{parent}」中的{category}「{item.name}」。"
            sources.append("文件名与路径")
        if row.get("refs"):
            source, line, kind, _ = row["refs"][0]
            clue = "有相关路径" if kind in {"absolute", "relative"} else "有同名线索"
            outcome += f"《{Path(source).name}》第 {line} 行{clue}。"
            sources.append("引用检查")
    row.update(
        purpose=purpose or "原始目的未记录",
        outcome=outcome,
        basis=basis or " · ".join(sources),
    )


def make_data(r, *, annotations=None, only_curated=False, archive=None):
    from organize_actions import fingerprint
    from review_charts import charts

    annotations = annotations or {}
    archive = str(
        archive
        or (
            Path.home() / "Documents"
            if (Path.home() / "Documents").is_dir()
            else Path.home()
        )
    )
    rid = secrets.token_hex(12)
    private = {
        "reportId": rid,
        "items": {},
        "archive": archive,
        "trash": str(Path.home() / ".Trash"),
    }
    docs = r["files"]
    folders = r["folders"]
    links = r["links"]
    known = set(docs) | set(folders) | set(links) | set(r["hardlinks"])
    roots = set(r["roots"])
    vaults = {p for p, row in folders.items() if ".obsidian" in row["markers"]}
    incomplete = {
        str(ancestor)
        for p in [*r["skipped"], *r["errors"]]
        for ancestor in Path(p).parents
    }
    latest = collections.defaultdict(list)
    totals = collections.Counter()
    counts = collections.Counter()
    for path, data in docs.items():
        d = os.path.dirname(path)
        while d and d != os.path.dirname(d):
            if d not in folders:
                d = os.path.dirname(d)
                continue
            totals[d] += data["size"]
            counts[d] += 1
            if not data.get("metadata_only") and data.get("mtime"):
                branch = latest[d]
                if len(branch) < 4 or data["mtime"] > branch[-1][0]:
                    branch.append((data["mtime"], path))
                    branch.sort(reverse=True)
                    del branch[4:]
            d = os.path.dirname(d)
    for p in r["items"]:
        if p["path"] in folders:
            totals[p["path"]] = p["size"]
            counts[p["path"]] = p["count"]
    rows = {}

    def add(path, *tags, **values):
        if path not in known:
            return
        row = rows.setdefault(path, {"id": digest(path), "path": path, "tags": []})
        row["tags"] = list(dict.fromkeys(row["tags"] + list(tags)))
        row.update({k: v for k, v in values.items() if v is not None and v != ""})
        return row

    # Human annotations stay in the generated local report, never the skill package.
    preview_bytes = 0
    for p, a in annotations.items():
        preview_bytes = _check_description(a, preview_bytes)
        add(
            p,
            *a.get("tags", []),
            **{
                k: v
                for k, v in a.items()
                if k
                in {
                    "title",
                    "why",
                    "advice",
                    "lock",
                    "group",
                    "events",
                    "subtitle",
                    "priority",
                    "order",
                    "extra",
                    "type",
                    "folder",
                }
            },
        )
    if not only_curated:
        for item in r["items"]:
            p = item["path"]
            add(
                p,
                "main",
                *(["desktop"] if Path(p).parent.name in {"Desktop", "桌面"} else []),
                advice=item["advice"],
            )
        for row in r["projects"]:
            p = row["path"]
            add(
                p,
                "main",
                "project",
                *(["risk"] if row["priority"] == "P0" else []),
                why=row["evidence"],
                advice=row["question"],
                priority=row["priority"],
                extra=row["related"][:10],
            )
            for subpath, n in row["process_paths"].items():
                add(
                    subpath,
                    "main",
                    "process",
                    why="项目「" + Path(p).name + "」中的疑似过程产物。",
                    advice="先核对唯一源文件、重建方法和在用任务。",
                    size=n,
                )
        for k, v in links.items():
            add(
                k,
                "risk",
                "main",
                why="软链接指向 " + v,
                lock="快捷入口与文件本体分开管理。",
            )
        for k, v in r["hardlinks"].items():
            add(
                k,
                "risk",
                why="与另一个名称共享同一数据。",
                extra=[v],
                lock="不能按单份副本计算回收空间。",
            )
        for p, v in docs.items():
            if not v["metadata_only"] and v["size"] >= 100 * 1024**2:
                add(p, "main", "large")
        for a in r["archives"]:
            if a["matches"]:
                add(
                    a["path"],
                    "main",
                    "check",
                    why=f"压缩包已对上 {len(a['matches'])} / {a['entries']} 个内容项。",
                    advice="确认已展开文件可用及是否需要保留原包。"
                    if a["complete"]
                    else "仅部分匹配，保留原包。",
                    extra=[m["path"] for m in a["matches"][:8]],
                )
        # Suggest collecting related editions into a single folder. Do not flatten.
        import re

        families = collections.defaultdict(list)
        for p in list(rows):
            if p in docs:
                k = re.sub(
                    r"(?i)(?:[ _.-]+(?:v?\d+|final|copy|副本)|[（(][^()（）]{1,14}[）)])+$",
                    "",
                    Path(p).stem,
                ).strip()
                if len(k) >= 3:
                    families[k].append(p)
        for family, paths in families.items():
            if len(paths) > 1 and len({os.path.basename(p) for p in paths}) > 1:
                for p in paths:
                    add(p, "merge", group=family)
    for p, a in annotations.items():
        if p in rows:
            for k in ("title", "why", "subtitle", "advice", "group", "lock"):
                if a.get(k):
                    rows[p][k] = a[k]
    for d in r["decisions"]:
        state = d["state"]
        row = add(
            d["path"], "main", "ready" if state == "放弃" else "project", state=state
        )
        if row:
            row.setdefault("advice", d["advice"])
            if state in ("继续", "暂停", "完结", "待定"):
                row.setdefault("why", "此前标记为「" + state + "」。")
    ctx = r.get("context", {})
    for group in ctx.get("similar", []):
        for p in group["paths"]:
            add(
                p,
                "main",
                "risk",
                "notes",
                why="去掉采集说明后的长正文相同，原始文件不同。",
                advice="合并阅读入口，保留来源、日期和引用。",
                extra=[k for k in group["paths"] if k != p],
                lock="知识库原稿需先核对引用和来源。",
            )
    for hit in ctx.get("mentions", []):
        p = hit["target"]
        row = add(p, "main")
        if row:
            row.setdefault("refs", []).append(
                [hit["source"], hit["line"], hit["kind"], hit.get("scope", "")]
            )
            if hit.get("scope") != "internal" and "ready" not in row["tags"]:
                add(p, "risk")
    for source, target in links.items():
        parent = os.path.dirname(source)
        actual = os.path.normpath(os.path.join(parent, target))
        if actual in rows:
            add(actual, "risk", lock="有软链接指向这里，先处理入口。")
            rows[actual].setdefault("extra", []).append(source)
    groups = []
    for x in r["duplicates"]:
        index = len(groups)
        groups.append([x["sha256"], [digest(p) for p in x["paths"]]])
        for p in x["paths"]:
            row = add(p, "copies", dup=index)
            if (
                row
                and "main" not in row["tags"]
                and not only_curated
                and os.path.dirname(p) in roots
            ):
                add(p, "main", "check")
    reviewed = {
        p
        for p, u in rows.items()
        if "main" in u["tags"]
        and p in folders
        and not u.get("lock")
        and (p not in roots or "ready" in u["tags"])
    }
    hints = {}
    for path, row in rows.items():
        info = docs.get(path, folders.get(path, {}))
        isdir = path in folders
        n = totals.get(path, 0) if isdir else info.get("size", 0)
        if path in r["hardlinks"]:
            n = docs[r["hardlinks"][path]]["size"]
        row.setdefault("size", n)
        if isdir:
            row["count"] = counts[path]
        row.setdefault("type", "dir" if isdir else "file")
        if isdir and row.get("size") and not row["count"] and info.get("metadata_only"):
            row.pop("count")
        lock = row.get("lock", "")
        if path in links or path in r["hardlinks"] or info.get("nlink", 1) > 1:
            lock = "链接或共享文件，保留入口并核对依赖。"
        elif info.get("metadata_only"):
            lock = "系统、软件包或依赖目录只统计占用。"
        elif path in incomplete:
            lock = lock or "这个目录里有主动排除或读取失败的路径，不能整组处理。"
        elif path in r["errors"] or (
            path in roots and isdir and row.get("state") != "放弃"
        ):
            lock = lock or "扫描根目录或未完整检查的路径，先保留。"
        elif any(path == v or path.startswith(v + os.sep) for v in vaults):
            lock = lock or "知识库管理的原件、媒体或索引，请在库内核对引用。"
        elif (
            only_curated
            and "main" not in row["tags"]
            and not any(str(a) in reviewed for a in Path(path).parents)
        ):
            lock = lock or DETAIL_ONLY
        elif any(
            a in (".git", "node_modules", ".venv", "__pycache__")
            for a in Path(path).parts
        ):
            lock = "版本历史或依赖，先核对重建条件。"
        if (
            not lock
            and isdir
            and (
                ".git" in info.get("markers", [])
                or ".obsidian" in info.get("markers", [])
            )
        ):
            lock = "先核对 Git 的未提交改动、暂存和独立分支。"
        fp, facts = "", {}
        if not lock:
            try:
                if info.get("stamp") and tuple(info["stamp"]) != stamp(os.lstat(path)):
                    raise ValueError("文件在扫描后发生变化")
                fp = fingerprint(path, facts=facts)
            except (ValueError, OSError, RuntimeError):
                lock = "目录含受保护对象、链接，或文件状态已发生变化。请先复查。"
        if lock:
            if "main" in row["tags"] and "risk" not in row["tags"]:
                row["tags"].append("risk")
            row["lock"] = lock
        private["items"][row["id"]] = {
            "path": path,
            "stamp": fp,
            "locked": lock,
            "size": row["size"],
            **({"facts": facts} if fp else {}),
        }
    # Spend the bounded Spotlight budget on user-facing decisions first.
    history = histories(list(rows), docs)
    for path, row in rows.items():
        h = history[path]
        row.update({k: h.get(k) for k in ("created", "modified", "lastUsed")})
        note = h.get("usageNote", "")
        row["hint"] = hints.setdefault(note, len(hints))
        if len(row["tags"]) > 1 or "copies" not in row["tags"]:
            row["events"] = row.get("events", []) + h["events"]
            for when, child in latest.get(path, [])[1:]:
                row["events"].append(
                    {
                        "time": when,
                        "source": "文件系统 · 子文件修改",
                        "text": "修改记录 · " + os.path.relpath(child, path),
                    }
                )
            if path in folders and latest.get(path):
                row["lastFile"] = os.path.relpath(latest[path][0][1], path)
            if not row.get("why") and "dup" not in row:
                if path in folders:
                    row["why"] = f"文件夹内有 {counts[path]} 个已统计文件。" + (
                        "最近修改的子文件为 " + row["lastFile"]
                        if row.get("lastFile")
                        else "具体用途待确认。"
                    )
                else:
                    row["why"] = (
                        "位于「"
                        + Path(path).parent.name
                        + "」的"
                        + (Path(path).suffix[1:].upper() or "本地")
                        + " 文件。用途需结合来源核对。"
                    )
        if "main" in row["tags"]:
            _describe(row, annotations.get(path, {}), r)
    notices = []
    if r["errors"]:
        notices.append(f"有 {len(r['errors'])} 个路径未完整读取。")
    if ctx.get("mentions_truncated"):
        notices.append("部分提及超过上限，需缩小范围复查。")
    if not ctx:
        notices.append("此次未读正文检查引用。移动前需核实依赖。")
    data = {
        "reportId": rid,
        "archive": archive,
        "started": r["started"],
        "roots": r["roots"],
        "scanned": len(docs),
        "charts": charts(r, list(rows.values())),
        "skipped": len(r["skipped"]),
        "notices": notices,
        "groups": groups,
        "hints": list(hints),
        "items": list(rows.values()),
    }
    enable_manual(data)
    return data, private


def enable_manual(data):
    """Offer a separate decision on personal projects. Never change bulk locks."""
    eligible = {}
    home = Path.home()
    for row in data["items"]:
        tags = row.get("tags", ())
        if not (
            row.get("type") == "dir"
            and row.get("lock")
            and ("project" in tags or row.get("state") == "放弃")
            and "main" in tags
        ):
            continue
        path = Path(row["path"])
        if home not in path.parents or ".." in path.parts:
            continue
        relative = path.relative_to(home)
        if (
            (
                len(relative.parts) == 1
                and path_key(path.name)
                in {
                    "desktop",
                    "downloads",
                    "documents",
                    "pictures",
                    "movies",
                    "music",
                    "project",
                    "projects",
                    "public",
                }
            )
            or any(protected(Path(p)) or meta_dir(Path(p)) for p in relative.parts)
            or any(path_key(a) == path_key(path) for a in HERE.parents)
            or "vault" in tags
        ):
            continue
        row["manualCleanup"] = True
        advice = row.get("lock", "")
        if "不能整组" in advice or "分开清理" in advice or "未完整检查" in advice:
            advice = "整组清理会带走所有子目录和本地改动。请在预览中核对最新范围。"
        row.setdefault("manualNote", advice)
        eligible[row["id"]] = row
    return eligible


def add_trash_parts(data, manifest, project, parts, note, *, links=None):
    """Opt in reviewed children of a protected project, never arbitrary client paths.

    Only the report author can register an immediate child. Existing risk locks
    survive. Duplicate-only rows may travel with their exact reviewed container.
    """
    from organize_actions import inspect_part

    root = Path(project)
    owner = digest(root)
    items = manifest["items"]
    rows = {x["id"]: x for x in data["items"]}
    parent = rows.get(owner, {})
    if (
        data["reportId"] != manifest["reportId"]
        or parent.get("path") != str(root)
        or "project" not in parent.get("tags", [])
        or not parent.get("lock")
        or not items[owner].get("locked")
        or items[owner]["path"] != str(root)
        or not parts
        or not note
        or parent.get("trashParts")
        or set(links or {}) - set(parts)
    ):
        raise ValueError("请先核对受保护项目、可选子目录和保留范围")
    additions = []
    for name, label in parts.items():
        if not name or name.startswith(".") or Path(name).name != name or not label:
            raise ValueError("只接受项目内明确复核的直属子目录")
        path = root / name
        code = digest(path)
        if code in items or code in rows:
            raise ValueError(f"目录已有独立的体检记录，请使用原记录 {name}")
        allowed = sorted(set((links or {}).get(name, ())))
        fingerprint, facts = inspect_part(path, allowed)
        files = [row for row in facts.values() if stat.S_ISREG(row[6])]
        size = sum(row[2] for row in files)
        covered = []
        for child_id, entry in items.items():
            if not entry["path"].startswith(str(path) + "/") or not entry.get("locked"):
                continue
            old = rows[child_id]
            if (
                entry["locked"] != DETAIL_ONLY
                or old.get("lock") != DETAIL_ONLY
                or "main" in old["tags"]
                or old.get("refs")
                or old.get("state")
                or old["path"] != entry["path"]
            ):
                raise ValueError(f"内部有受保护资料，请单独核对 {entry['path']}")
            covered.append(child_id)
        lock = "仅可从所属项目的「分开清理」中移到废纸篓。"
        row = {
            "id": code,
            "path": str(path),
            "type": "dir",
            "tags": ["part"],
            "size": size,
            "count": len(files),
            "title": label,
            "lock": lock,
            "trashParent": owner,
            "linkCount": len(allowed),
            "modified": facts[""][3] / 1e9,
        }
        private = {
            "path": str(path),
            "locked": lock,
            "stamp": fingerprint,
            "facts": facts,
            "size": size,
            "trashParent": owner,
            "trashLinks": allowed,
        }
        additions.append((row, private, covered))
    ids = [row["id"] for row, _, _ in additions]
    parent.update(trashParts=ids, trashNote=note)
    enable_manual(data)
    items[owner]["trashParts"] = ids
    for row, private, covered in additions:
        data["items"].append(row)
        items[row["id"]] = private
        for child_id in covered:
            items[child_id]["reviewedIn"] = row["id"]


def page_payload(data):
    """Keep small reports inspectable and compress large offline inventories."""
    raw = encode(data)
    if len(raw) < 1024 * 1024:
        return raw
    blob = gzip.compress(raw.encode("utf-8"), compresslevel=6, mtime=0)
    return encode({"gzip": base64.b64encode(blob).decode("ascii")})


def read_payload(html):
    """Extract a trusted report's JSON for a design-only update, without running JS."""
    marker = '<script id="payload" type="application/json">'
    _, sep, tail = html.partition(marker)
    raw, end, _ = tail.partition("</script>")
    if not sep or not end:
        raise ValueError("缺少体检报告清单")
    data = json.loads(raw)
    if "gzip" in data:
        data = json.loads(
            gzip.decompress(base64.b64decode(data["gzip"], validate=True))
        )
    return data


def render(data):
    ui = HERE / "review_ui"
    text = (ui / "index.html").read_text(encoding="utf-8")
    css = "\n".join(
        (ui / name).read_text(encoding="utf-8")
        for name in ("vendor/font.css", "theme.css", "dashboard.css")
    )
    js = (
        (ui / "app.js")
        .read_text(encoding="utf-8")
        .replace("/*DASHBOARD*/", (ui / "dashboard.js").read_text(encoding="utf-8"))
    )
    library = (ui / "vendor/gsap.min.js").read_text(encoding="utf-8")
    license_text = (ui / "vendor/OFL.txt").read_text(encoding="utf-8")
    return (
        text.replace("/*THEME*/", "/*" + license_text + "*/\n" + css)
        .replace("/*GSAP*/", library)
        .replace("/*CLIENT*/", js)
        .replace("<!--DATA-->", page_payload(data))
    )


def save(out, data, manifest, filename="report.html", runner=None):
    out = Path(out)
    runner = Path(runner or HERE / "review_server.py").resolve()
    html = render(data).encode("utf-8")
    manifest["htmlSha256"] = hashlib.sha256(html).hexdigest()
    launcher = (
        """#!/bin/bash
set -e
cd "$(dirname "$0")"
"""
        + shlex.quote(sys.executable)
        + " -B "
        + shlex.quote(str(runner))
        + ' "$PWD" --html '
        + shlex.quote(filename)
        + "\n"
    )
    targets = [
        (filename, html, 0o600),
        (".review.json", encode(manifest).encode(), 0o600),
        ("启动整理.command", launcher.encode(), 0o700),
    ]
    if any(os.path.lexists(out / name) for name, _, _ in targets):
        raise FileExistsError("报告或启动文件已存在，请另选新目录")
    for name, content, mode in targets:
        with os.fdopen(
            os.open(out / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode), "wb"
        ) as fh:
            fh.write(content)
