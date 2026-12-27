#!/usr/bin/env python3
"""Inspect selected files and folders. Never modify the input or execute projects."""

import argparse
import csv
import json
from datetime import datetime
import os
import sys
from pathlib import Path

sys.dont_write_bytecode = True
from file_inventory import absolute, inspect, key, safe_parents
from project_review import projects

STATUS = {
    "继续": "保留工作树与当前入口",
    "暂停": "保留源文件、配置和恢复步骤，评估可重建产物",
    "完结": "保留交付件、源文件和必要证据，确认是否还需编辑",
    "放弃": "仅列为清理候选，核对独有成果、引用和备份",
    "待定": "先解释用途，给出预览或主入口，未确认前保留",
}


def human(n):
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if n < 1024 or unit == "TiB":
            return f"{n:.2f} {unit}" if unit != "B" else f"{n} B"
        n /= 1024


def includes(base, path):
    return path == base or path.startswith(base + os.sep)


def decisions(report, states):
    rows = []
    for name, state in states:
        p = str(absolute(name))
        if state not in STATUS:
            raise ValueError("去留请选择 " + "、".join(STATUS))
        meta = report["files"].get(p, report["folders"].get(p))
        if meta is None or meta["metadata_only"]:
            raise ValueError("状态路径须在扫描范围内，且为可审查的原件 " + p)
        if any(includes(x["path"], p) or includes(p, x["path"]) for x in rows):
            raise ValueError("去留路径不能重复或父子重叠，请拆成独立范围")
        keys = [k for k in report["files"] if includes(p, k)]
        shared = sum(report["files"][k]["nlink"] > 1 for k in keys)
        unresolved = sum(
            includes(p, k)
            for item in ("skipped", "errors", "links", "hardlinks")
            for k in report[item]
        )
        rows.append(
            {
                "path": p,
                "state": state,
                "advice": STATUS[state],
                "size": sum(report["files"][k]["size"] for k in keys),
                "shared_files": shared,
                "review_entries": unresolved,
            }
        )
    return rows


def top_items(report):
    """Summarise direct children once, ignoring redundant nested roots."""
    roots = []
    for path in report["roots"]:
        if not any(includes(root, path) for root in roots):
            roots.append(path)
    selected = set(roots)
    items = {}
    for section in ("folders", "files"):
        for path, data in report[section].items():
            if os.path.dirname(path) not in selected and not (
                path in selected and section == "files"
            ):
                continue
            if os.path.basename(path).startswith("."):
                continue
            items[path] = {
                "path": path,
                "type": section,
                "size": 0,
                "count": 0,
                "shared": 0,
                "metadata_only": data["metadata_only"],
            }
    for path, data in report["files"].items():
        parent = path
        while parent and parent not in items:
            parent, tail = os.path.split(parent)
            if not tail:
                break
        if parent in items:
            item = items[parent]
            item["count"] += 1
            item["size"] += data["size"]
            item["shared"] += int(data["nlink"] > 1)
    known = {x["path"] for x in report["projects"]}
    for path, item in items.items():
        suffix = Path(path).suffix.lower()
        if item["metadata_only"] or item["shared"]:
            advice = "含受保护对象或共享数据，先核对来源与用途"
        elif path in known:
            advice = "按项目判断去留，保留工程依赖和可编辑源文件"
        elif item["type"] == "folders":
            advice = "按用途整组核对，先找入口和引用"
        elif suffix in {".epub", ".pdf", ".docx", ".md", ".txt"}:
            advice = "按主题归档，核对版本、来源及隐私"
        elif suffix in {
            ".png",
            ".jpg",
            ".jpeg",
            ".mov",
            ".mp4",
            ".wav",
            ".m4a",
            ".webp",
        }:
            advice = "按项目或拍摄批次归档。确认原片和成品的关系"
        elif suffix in {".exe", ".dmg", ".pkg", ".msi", ".zip", ".apk"}:
            advice = "核对展开件、安装状态与离线重装需要"
        else:
            advice = "待归类，先保留原位置"
        item["advice"] = advice
    return sorted(items.values(), key=lambda x: -x["size"])


def analyze(args):
    mapped = {str(absolute(k)): absolute(v) for k, v in args.zip_dir}
    report = inspect(
        args.paths,
        args.exclude,
        archives=args.archives or bool(mapped),
        zip_dirs=mapped,
    )
    for k, v in mapped.items():
        if (
            k not in {x["path"] for x in report["archives"]}
            or str(v) not in report["folders"]
            or report["folders"][str(v)]["metadata_only"]
        ):
            raise ValueError("ZIP 和对应的展开目录都须是范围内可检查的对象")
    report["decisions"] = decisions(report, args.status)
    report["projects"] = projects(report)
    report["items"] = top_items(report)
    targets = list(
        dict.fromkeys(
            [str(absolute(k)) for k in args.check_ref]
            + [x["path"] for x in report["decisions"]]
        )
    )
    for t in targets:
        info = report["files"].get(t, report["folders"].get(t))
        if info is None or info["metadata_only"]:
            raise ValueError("引用目标须在已扫描的可检查路径内 " + t)
    report["targets"] = targets
    if targets or args.compare_notes:
        from file_context import scan_context

        report["context"] = scan_context(
            report["files"], targets, near=args.compare_notes
        )
    hits = report.get("context", {}).get("mentions", [])
    blocked = {
        hit["target"]
        for hit in hits
        if hit.get("scope") != "internal" or hit["kind"] == "absolute"
    }
    for row in report["projects"]:
        decision = next(
            (d for d in report["decisions"] if includes(d["path"], row["path"])), None
        )
        if decision:
            row["state"] = decision["state"]
            row["question"] = ""
            if decision["state"] == "放弃":
                row["priority"] = min("P1", row["priority"])
            if decision["path"] in blocked:
                row["priority"] = "P0"
    report["projects"].sort(key=lambda x: (x["priority"], -x["size"], x["path"]))
    return report


def _rows(r):
    """The same rows feed terminal, HTML and CSV. Never infer which copy to discard."""
    for x in r["decisions"]:
        note = (
            x["advice"]
            + f"。需核对的跳过项或链接 {x['review_entries']}，多硬链接文件 {x['shared_files']}"
        )
        yield (
            "P1" if x["state"] == "放弃" else "记录",
            x["state"],
            x["path"],
            human(x["size"]),
            note,
        )
    for k, e in r["errors"].items():
        yield "P0", "检查不完整", k, "—", e
    c = r.get("context", {})
    if c.get("mentions_truncated"):
        yield "P0", "检查不完整", "引用数超过上限", "—", "缩小范围复查"
    for hit in c.get("mentions", []):
        scope = {"internal": "内部", "external": "外部"}.get(hit.get("scope"), "")
        yield (
            "P2" if scope == "内部" and hit["kind"] == "relative" else "P0",
            "提及待查",
            hit["target"],
            "—",
            f"{hit['source']} · 第 {hit['line']} 行 · {scope} {hit['kind']} "
            + hit.get("member", ""),
        )
    for k, v in r["links"].items():
        yield "P0", "软链接", k, "—", "移动前检查目标 " + v
    for k, v in r["hardlinks"].items():
        yield "保护", "硬链接", k, "—", "与此路径共享数据 " + v
    for item in r["items"]:
        state = next((s for s in r["decisions"] if item["path"] == s["path"]), None)
        yield (
            "清单",
            "入口",
            item["path"],
            human(item["size"]),
            state["advice"] if state else item["advice"],
        )
    for row in r["projects"]:
        prior = next(
            (s for s in r["decisions"] if includes(s["path"], row["path"])), None
        )
        follow = prior["advice"] if prior else row["question"]
        last = (
            datetime.fromtimestamp(row["last"]).date().isoformat()
            if row["last"] is not None
            else "未记录"
        )
        follow += " 最近文件 " + last + "。标记 " + "、".join(row["markers"]) + "。"

        yield (
            row["priority"],
            "项目",
            row["path"],
            human(row["size"]),
            row["evidence"]
            + " "
            + follow
            + (" 相关位置 " + " | ".join(row["related"][:2]) if row["related"] else ""),
        )
        for path, n in row["process_paths"].items():
            yield (
                "P2",
                "过程线索",
                path,
                human(n),
                "核对用途、唯一内容、在用任务和重建成本。已计入所属项目",
            )

    for a in r["archives"]:
        if a["matches"]:
            msg = f"{len(a['matches'])}/{a['entries']} 个内容项匹配。"
            msg += (
                "先确认分发、回滚及文件属性需求"
                if a["complete"]
                else "仅部分命中，保留原包"
            )
            yield (
                "P1" if a["complete"] else "保护",
                "ZIP 对照",
                a["path"],
                human(r["files"][a["path"]]["size"]),
                msg,
            )
    for x in c.get("similar", []):
        yield (
            "P2",
            "正文接近",
            x["paths"][0],
            "—",
            "核对来源与版本，保留不同观点。" + " | ".join(x["paths"][1:]),
        )
    for x in r["duplicates"]:
        note = (
            "含硬链接，保护共享入口。"
            if x["shared"]
            else "先选主入口，核对引用及交付用途。"
        )
        yield (
            "保护" if x["shared"] else "P2",
            "同内容",
            x["paths"][0],
            human(x["size"]),
            note + " | ".join(x["paths"][1:]),
        )
    for k, v in sorted(r["files"].items(), key=lambda pair: -pair[1]["size"]):
        if v["metadata_only"] or v["nlink"] > 1:
            continue
        if v["size"] >= 100 * 1024**2 or Path(k).suffix.lower() in {
            ".dmg",
            ".pkg",
            ".iso",
            ".apk",
            ".msi",
        }:
            yield (
                "P2",
                "大件或安装包",
                k,
                human(v["size"]),
                "核对离线重装、原始素材和归档需求，大小不代表闲置",
            )


def review_rows(r):
    return sorted(
        _rows(r),
        key=lambda row: {"P0": 0, "保护": 1, "P1": 2, "记录": 3, "P2": 4, "P3": 5}.get(
            row[0], 6
        ),
    )


def summary(r):
    c = r.get("context")
    notes = (
        f"文本已查 {c['scanned']} 份，跳过 {c['skipped']} 份。提及 {len(c['mentions'])} 处，正文候选 {len(c['similar'])} 组。"
        if c
        else "未进行正文与引用复查。"
    )
    if c and c.get("mentions_truncated"):
        notes += "提及结果已截断，请缩小范围复核。"
    if c and c.get("ignored_targets"):
        notes += "有受保护的目标未检查。"
    return (
        f"范围 {len(r['roots'])} 处，普通文件 {len(r['files'])} 件，逻辑量 {human(sum(x['size'] for x in r['files'].values()))}。"
        f"同内容 {len(r['duplicates'])} 组，项目线索 {len(r['projects'])} 项。"
        f"跳过 {len(r['skipped'])} 个入口，读取错误 {len(r['errors'])} 处。"
        + notes
        + "所有建议均未执行。父子范围、ZIP 与重复组可能重叠，大小不能相加或视为可释放空间。未检出引用仍需复查外部依赖。"
    )


def safe_cell(v):
    s = str(v)
    return (
        "'" + s
        if s.lstrip().startswith(("=", "+", "-", "@"))
        or s.startswith(("\t", "\n", "\r"))
        else s
    )


def save_report(directory, r, *, notes=None):
    out = absolute(directory)
    if not safe_parents(out) or any(includes(key(t), key(out)) for t in r["roots"]):
        raise ValueError("请把报告保存在扫描范围外、无软链接且父目录已存在的新目录")
    out.mkdir(mode=0o700)
    with (out / "inventory.json").open("x", encoding="utf-8") as fp:
        json.dump(r, fp, ensure_ascii=False, indent=2)
    head = ["顺序", "类型", "位置（首项不代表主版本）", "对象大小", "证据与下一步"]
    with (out / "review.csv").open("x", encoding="utf-8-sig", newline="") as fp:
        writer = csv.writer(fp)
        writer.writerow(head)
        writer.writerows([safe_cell(x) for x in row] for row in review_rows(r))
    from review_report import make_data, save

    data, manifest = make_data(r, annotations=notes)
    save(out, data, manifest)


def preview(r):
    counts = {}
    for row in review_rows(r):
        counts[row[1]] = counts.get(row[1], 0) + 1
        if counts[row[1]] <= 12:
            yield row


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("paths", nargs="+", help="待检查的文件或目录，支持多个范围")
    p.add_argument(
        "--exclude", action="append", default=[], help="跳过指定路径及子树，可重复"
    )
    p.add_argument(
        "--archives", action="store_true", help="核对已展开的 ZIP 内容，不解包"
    )
    p.add_argument(
        "--zip-dir",
        action="append",
        nargs=2,
        default=[],
        metavar=("ZIP", "DIR"),
        help="指定范围内 ZIP 对应的展开根目录",
    )
    p.add_argument(
        "--status",
        action="append",
        nargs=2,
        default=[],
        metavar=("PATH", "STATE"),
        help="记录用户明确选择的继续、暂停、完结、放弃或待定，并检查文本提及",
    )
    p.add_argument(
        "--check-ref",
        action="append",
        default=[],
        help="在范围内查找对此文件或目录的文本提及，可重复",
    )
    p.add_argument(
        "--compare-notes", action="store_true", help="复核 Markdown 长正文相同的候选"
    )
    p.add_argument("--json", action="store_true", help="在标准输出打印完整 JSON")
    exports = p.add_mutually_exclusive_group()
    exports.add_argument(
        "--write-report", metavar="DIR", help="在范围外新建本地交互报告目录"
    )
    exports.add_argument(
        "--workbench",
        action="store_true",
        help="在文稿下的文件体检目录生成本次交互报告",
    )
    p.add_argument(
        "--notes", metavar="JSON", help="可选的本地用途说明和合并分组，仅用于生成报告"
    )
    args = p.parse_args(argv)
    try:
        report = analyze(args)
        if args.notes and not (args.workbench or args.write_report):
            p.error("--notes 须与 --workbench 或 --write-report 一起使用")
        notes = None
        if args.notes:
            from review_report import read_notes

            notes = read_notes(args.notes, report)
        if args.workbench:
            parent = absolute(Path.home() / "Documents" / "文件体检")
            if (
                not safe_parents(parent)
                or parent.is_symlink()
                or any(includes(key(t), key(parent)) for t in report["roots"])
            ):
                raise ValueError("请用 --write-report 指定一个扫描范围外的新目录")
            parent.mkdir(mode=0o700, exist_ok=True)
            args.write_report = parent / datetime.now().strftime("%Y-%m-%d_%H%M%S_%f")
        if args.write_report:
            save_report(args.write_report, report, notes=notes)
            if not args.json:
                print("交互报告", absolute(args.write_report) / "report.html")
                print("本机整理", absolute(args.write_report) / "启动整理.command")
        if args.json:
            print(json.dumps(report, ensure_ascii=False))
        else:
            print(summary(report))
            print("每类最多显示 12 条，完整结果使用 --json 或 --write-report。")
            for row in preview(report):
                print(" · ".join(row))
        return int(
            bool(
                report["errors"] or any(k in report["skipped"] for k in report["roots"])
            )
        )
    except (ValueError, OSError) as e:
        p.error(str(e))


if __name__ == "__main__":
    sys.exit(main())
