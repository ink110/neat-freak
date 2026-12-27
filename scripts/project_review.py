"""Turn an inventory into review questions. No filesystem, Git or clock access."""

from collections import Counter, defaultdict
from itertools import combinations
from os.path import basename, dirname, isabs, join, normpath, splitext
import unicodedata


_EDIT = {
    ".psd",
    ".ai",
    ".sketch",
    ".indd",
    ".xd",
    ".afdesign",
    ".afphoto",
    ".motion",
    ".aep",
    ".prproj",
    ".blend",
    ".drp",
    ".fcpxml",
    ".fig",
    ".godot",
}
_MEDIA = {".mp4", ".mov", ".webm", ".mkv", ".mp3", ".m4a", ".wav", ".aiff", ".flac"}
_WEB = {".html", ".htm"}
_CODE = {".js", ".mjs", ".py", ".ts", ".swift", ".sh", ".jsx", ".tsx", ".css"}
_PACK = {".zip", ".epub", ".dmg", ".apk", ".hap"}
_WORK = {
    "node_modules",
    ".venv",
    "venv",
    ".next",
    "__pycache__",
    ".cache",
    ".build",
    ".gradle",
    ".npm-cache",
    "qa",
    "proofs",
    "preview",
    "previews",
    "tmp",
    "build",
    "草稿",
    "预览",
    "中间产物",
    "过程稿",
    "过程文件",
    "draft",
    "drafts",
    "renders",
    "审片",
}
_BINS = {
    "",
    "desktop",
    "downloads",
    "documents",
    "projects",
    "project",
    "桌面",
    "文稿",
    "下载",
    "项目",
    "tmp",
    "temp",
}
_OUTPUT = {"out", "dist", "public", "deliver", "delivery", "outputs", "导出", "成品"}
_EMBEDDED = {"examples", "fixtures", "samples", "tests", "vendor"} | _OUTPUT | _WORK
_ARTIFACT = _PACK | _WEB | _MEDIA | _EDIT
_FINAL = ("成片", "成品", "终稿", "定稿", "final", "master", "render", "export")


def _key(s):
    return unicodedata.normalize("NFC", s).casefold()


def _owner(path, candidates):
    """Lexical containment only. Never follow links or resolve paths on disk."""
    while path:
        if path in candidates:
            return path
        parent = dirname(path)
        if parent == path:
            break
        path = parent


def _candidates(report):
    roots = set(report["roots"])
    features = defaultdict(Counter)
    standalone = {}
    for path, file in report["files"].items():
        if file["metadata_only"] or not file["size"]:
            continue
        name, folder = basename(path).casefold(), dirname(path)
        ext = splitext(name)[1]
        if ext in _EDIT | _WEB and (
            path in roots
            or (folder in roots and _key(basename(folder)) in {"desktop", "桌面"})
        ):
            standalone[path] = [ext]
        if ext in _EDIT:
            features[folder]["edit"] += 1
        if ext in _WEB:
            features[folder]["html"] += 1
        if ext in _MEDIA:
            features[folder]["media"] += 1
            if any(cue in name for cue in _FINAL):
                features[folder]["export"] += 1
        if ext in _CODE:
            features[folder]["code"] += 1
        if ext in _PACK:
            features[folder]["pack"] += 1
        if ext in (".srt", ".vtt", ".ass") or name.startswith(("文稿", "脚本", "分镜")):
            features[folder]["script"] += 1

    # A generated site may have an index.html in every topic. Fold nested pages,
    # skills and build modules into their parent, but keep separate Git checkouts.
    selected = {}
    vaults = set()
    folders = report["folders"]
    for path in sorted(folders, key=lambda p: (p.count("/"), p)):
        info = folders[path]
        if info["metadata_only"]:
            continue
        markers = list(info["markers"])
        if ".obsidian" in markers:
            vaults.add(path)
            continue
        git = ".git" in markers
        name = _key(basename(path))
        if name in _BINS and not (
            set(markers) - {"CLAUDE.md", "AGENTS.md", "index.html"}
        ):
            continue
        f = features.get(path, Counter())
        packaged = f["pack"] and f["code"] >= 2
        if not git and path not in roots:
            if name in _EMBEDDED or _owner(path, vaults):
                continue
            parent = _owner(path, selected)
            if parent and (
                not packaged
                or _EMBEDDED.intersection(path[len(parent) :].casefold().split("/"))
            ):
                continue
        if f["edit"]:
            markers.append("可编辑工程")
        if f["media"] >= 2 and (f["script"] or f["export"]):
            markers.append("音视频制作")
        if f["html"] and (f["html"] >= 2 or f["code"]):
            markers.append("网页试作")
        if packaged:
            markers.append("脚本与交付包")
        if markers:
            selected[path] = sorted(set(markers))
    for path, markers in standalone.items():
        if not _owner(path, selected):
            selected[path] = markers
    return selected


def projects(report):
    """Return ordered questions, not removal recommendations.

    Size counts each scanned file in its nearest project only. 'unmatched' counts
    nonempty comparable files with no verified copy outside that project in this
    inventory. It cannot establish that a file is globally unique or backed up.
    """
    candidates = _candidates(report)
    if not candidates:
        return []
    counts = defaultdict(Counter)
    work = defaultdict(Counter)
    names = defaultdict(list)
    last = {}
    for path in candidates:
        names[_key(basename(path))].append(path)
        parent = _owner(dirname(path), candidates)
        if parent and parent != path:
            counts[parent]["nested"] += 1

    owners = {}
    errors = report.get("errors", {})
    for path, file in report["files"].items():
        project = _owner(path, candidates)
        if not project:
            continue
        c = counts[project]
        c["size"] += file["size"]
        parts = path[len(project) :].casefold().split("/")
        ext = splitext(path)[1].casefold()
        if _WORK.intersection(parts[:-1]) or ext in {".tmp", ".log", ".pyc"}:
            c["work"] += file["size"]
            folder = next(
                (i for i, name in enumerate(parts[:-1]) if name in _WORK), None
            )
            bucket = (
                path
                if folder is None
                else project + "/".join(path[len(project) :].split("/")[: folder + 1])
            )
            work[project][bucket] += file["size"]
        if file["metadata_only"]:
            continue
        stamp = file.get("mtime")
        if stamp is not None:
            last[project] = max(stamp, last.get(project, stamp))
        if not file["size"] or path in errors:
            continue
        c["comparable"] += 1
        owners[path] = project
        if ext in _ARTIFACT:
            c["artifacts"] += 1
        if ext in _EDIT:
            c["editable"] += 1
        if ext in _MEDIA and any(cue in basename(path).casefold() for cue in _FINAL):
            c["export"] += 1
        if ext in _PACK:
            c["pack"] += 1
        if file.get("nlink", 1) > 1:
            c["hardlinks"] += 1

    # Count distinct shared hashes, not pairwise copies. Very widespread assets
    # are poor indicators of a family and must not cause quadratic expansion.
    overlap = Counter()
    for group in report.get("duplicates", []):
        members = Counter(owners.get(p) for p in group["paths"])
        if len(members) < 2:
            continue
        members.pop(None, None)
        for p, n in members.items():
            counts[p]["outside"] += n
        if len(members) <= 24:
            overlap.update(combinations(sorted(members), 2))

    peers = defaultdict(set)
    for (a, b), hashes in overlap.items():
        smaller = min(counts[a]["comparable"], counts[b]["comparable"])
        if hashes >= 2 and (hashes >= 8 or hashes * 4 >= smaller):
            peers[a].add(b)
            peers[b].add(a)

    for path, value in report.get("links", {}).items():
        target = _owner(normpath(join(dirname(path), value)), candidates)
        source = _owner(path, candidates)
        if target and source != target:
            counts[target]["incoming"] += 1
        if source and (source != target or isabs(value)):
            counts[source]["outgoing"] += 1
    for path in report.get("hardlinks", {}):
        owner = _owner(path, candidates)
        if owner:
            counts[owner]["hardlinks"] += 1
    for path in errors:
        owner = _owner(path, candidates)
        if owner:
            counts[owner]["errors"] += 1

    rows = []
    for path, markers in candidates.items():
        c = counts[path]
        same = set(names[_key(basename(path))]) - {path}
        related = sorted(same | peers[path])
        unmatched = c["comparable"] - c["outside"]
        evidence = []
        if c["incoming"]:
            evidence.append(f"有 {c['incoming']} 个外部软链接指向这里")
        if c["outgoing"]:
            evidence.append(f"含 {c['outgoing']} 个外部或绝对路径软链接")
        if c["hardlinks"]:
            evidence.append("涉及硬链接")
        if c["errors"]:
            evidence.append("部分路径检查失败")
        if same:
            evidence.append(f"另有 {len(same)} 个同名项目，版本待核")
        if peers[path]:
            best = max(overlap[tuple(sorted((path, peer)))] for peer in peers[path])
            evidence.append(f"与其他项目最多共享 {best} 种文件内容")
        if c["nested"]:
            evidence.append(f"另计 {c['nested']} 个子项目")
        if c["editable"]:
            evidence.append(f"可编辑工程 {c['editable']} 份")
        if c["export"]:
            evidence.append(f"疑似音视频成品 {c['export']} 份")
        if c["pack"]:
            evidence.append(f"打包文件 {c['pack']} 份")
        if c["artifacts"] and not (c["editable"] or c["export"] or c["pack"]):
            evidence.append(f"网页或音视频 {c['artifacts']} 份")
        if c["work"]:
            size = (
                f"{c['work'] / 1048576:.1f} MiB"
                if c["work"] >= 1048576
                else "不足 1 MiB"
            )
            evidence.append(f"疑似过程文件 {size}")
        if c["comparable"]:
            evidence.append(f"{unmatched} 份未见项目外同内容")
        else:
            evidence.append("缺少可比较文件，需核对目录用途")
        if ".git" in markers:
            evidence.append("Git 改动及暂存待核")

        if c["incoming"] or c["outgoing"] or c["hardlinks"] or c["errors"]:
            priority = "P0"
            question = "这个项目还在用吗？若要停用，哪些入口或依赖需要保留？"
        elif related:
            priority = "P1"
            question = (
                "这些同名目录是否属于同一项目？如是，哪个是主版本？"
                if same
                else "这些项目是否共用素材或属于不同版本？哪些还要继续？"
            )
        elif c["size"] >= 256 * 1048576 or c["nested"] or c["export"]:
            priority = "P1"
            question = "这个项目还要继续、暂停归档，还是已放弃？有哪些成果要留？"
        else:
            priority = "P2" if c["artifacts"] or c["work"] else "P3"
            question = "这个项目还要继续、暂停归档，还是已放弃？"
        rows.append(
            dict(
                path=path,
                size=c["size"],
                last=last.get(path),
                markers=markers,
                evidence="，".join(evidence),
                question=question,
                priority=priority,
                comparable=c["comparable"],
                unmatched=unmatched,
                related=related,
                process_bytes=c["work"],
                process_paths=dict(work[path].most_common()),
                artifacts=c["artifacts"],
                nested=c["nested"],
            )
        )
    return sorted(rows, key=lambda r: (r["priority"], -r["size"], r["path"]))
