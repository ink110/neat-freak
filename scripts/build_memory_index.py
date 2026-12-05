#!/usr/bin/env python3
"""生成 03-memory/00-索引.md：按作用分组 + 按时间排序。只读记忆，只写索引。

用法：
  python3 build_memory_index.py --vault "<库根>"
  python3 build_memory_index.py --vault "<库根>" --write
"""
import argparse
import json
import os
import re
import sys
from pathlib import Path

TYPE_ORDER = [
    ("user", "用户画像"),
    ("feedback", "工作偏好"),
    ("project", "项目记忆"),
    ("reference", "工具参考"),
]
LABEL = dict(TYPE_ORDER)
SKIP = {"MEMORY.md", "00-索引.md"}


def default_vault():
    cfg = Path.home() / ".config" / "tome" / "config.json"
    try:
        data = json.loads(cfg.read_text(encoding="utf-8"))
        v = (data.get("obsidian") or {}).get("vault")
        if v:
            return Path(v).expanduser()
    except Exception:
        pass
    env = os.environ.get("INK_VAULT")
    if env:
        return Path(env).expanduser()
    raise SystemExit("找不到库根：用 --vault 指定，或配置 ~/.config/tome/config.json 的 obsidian.vault")


def parse(p):
    t = p.read_text(encoding="utf-8", errors="ignore")
    m = re.match(r"^---\n(.*?)\n---\n", t, re.S)
    fm = m.group(1) if m else ""
    body = t[m.end():] if m else t

    def g(k, default=""):
        mm = re.search(rf"^{k}:\s*(.+)$", fm, re.M)
        return mm.group(1).strip() if mm else default

    hm = re.search(r"^# (.+)$", body, re.M)
    return {
        "stem": p.stem,
        "name": g("name", p.stem),
        "description": g("description")
        or "（暂无描述）",
        "type": g("type", "project"),
        "created": g("created", "—"),
        "updated": g("updated", "—"),
        "status": g("status", "active"),
        "title": (hm.group(1).strip() if hm else g("name", p.stem)),
    }


def cell(s):
    return (s or "").replace("|", "｜").replace("\n", " ").strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--vault", default=None)
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args()

    vault = Path(args.vault).expanduser().resolve() if args.vault else default_vault().resolve()
    d = vault / "03-memory"
    if not d.is_dir():
        raise SystemExit(f"找不到 03-memory：{d}")

    items = [parse(p) for p in sorted(d.glob("*.md")) if p.name not in SKIP]
    by_type = {k: [x for x in items if x["type"] == k] for k, _ in TYPE_ORDER}
    other = [x for x in items if x["type"] not in LABEL]

    lines = [
        "# 记忆索引（人工复查）",
        "",
        "> 由 `build_memory_index.py` 生成，不要手改。修改记忆 frontmatter 后重跑。",
        "> 每月复查一次：看「按时间」里超过 90 天未更新的记忆，确认是否还成立。",
        "> 创建 = 可考的最早日期；无法确定的迁移条目用入库日 2026-11-22。",
        "",
        "## 按作用",
        "",
    ]
    for key, label in TYPE_ORDER:
        arr = sorted(by_type[key], key=lambda x: (x["updated"], x["title"]), reverse=True)
        if not arr:
            continue
        lines += [f"### {label}（{len(arr)}）", "",
                  "| 记忆 | 一句话 | 创建 | 更新 | 状态 |",
                  "| --- | --- | --- | --- | --- |"]
        for x in arr:
            lines.append(f"| [[{x['stem']}]] | {cell(x['description'])} | {cell(x['created'])} | {cell(x['updated'])} | {cell(x['status'])} |")
        lines.append("")
    if other:
        lines += [f"### 其他（{len(other)}）", "",
                  "| 记忆 | 一句话 | 创建 | 更新 | 状态 |",
                  "| --- | --- | --- | --- | --- |"]
        for x in other:
            lines.append(f"| [[{x['stem']}]] | {cell(x['description'])} | {cell(x['created'])} | {cell(x['updated'])} | {cell(x['status'])} |")
        lines.append("")

    lines += ["## 按时间", "",
              "| 创建 | 更新 | 记忆 | 作用 | 一句话 |",
              "| --- | --- | --- | --- | --- |"]
    for x in sorted(items, key=lambda x: (x["updated"], x["created"], x["title"]), reverse=True):
        lines.append(f"| {cell(x['created'])} | {cell(x['updated'])} | [[{x['stem']}]] | {LABEL.get(x['type'], x['type'])} | {cell(x['description'])} |")
    lines += [
        "",
        "## 复查提示",
        "",
        "- 超过 90 天没更新：确认是否还成立；还成立就只把 `updated` 改到今天。",
        "- 两条记忆说同一件事：合并成一条，删掉重复。",
        "- 已失效：把 frontmatter 的 `status` 改成 `archived`，不要直接删。",
        "",
    ]
    text = "\n".join(lines)
    out = d / "00-索引.md"
    if args.write:
        out.write_text(text, encoding="utf-8")
        print(f"写出 {out}（{len(items)} 条）")
    else:
        print(text)


if __name__ == "__main__":
    main()
