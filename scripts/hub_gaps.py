#!/usr/bin/env python3
"""列出 02-topics/<专题> 中枢页未登记的内容文件。只读。

中枢候选：index.md → 10-导读/导读.md → _meta/progress.md
内容来源：00-收集/、00-收集-外部/

用法：
  python3 hub_gaps.py --vault "<库根>"
  python3 hub_gaps.py --vault "<库根>" --json
"""
import argparse
import json
import os
import re
import sys
from pathlib import Path

HUB_CANDIDATES = ("index.md", os.path.join("10-导读", "导读.md"), os.path.join("_meta", "progress.md"))
WIKILINK = re.compile(r"!?\[\[([^\]]+)\]\]")
FENCE = re.compile(r"```.*?```", re.S)


def default_vault():
    cfg = Path.home() / ".config" / "tome" / "config.json"
    try:
        data = json.loads(cfg.read_text(encoding="utf-8"))
        vault = (data.get("obsidian") or {}).get("vault")
        if vault:
            return Path(vault).expanduser()
    except Exception:
        pass
    env = os.environ.get("INK_VAULT")
    if env:
        return Path(env).expanduser()
    raise SystemExit("找不到库根：用 --vault 指定，或配置 ~/.config/tome/config.json 的 obsidian.vault")


def link_target(raw):
    raw = raw.replace("\\|", "|")
    return raw.split("|")[0].split("#")[0].strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--vault", default=None)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    vault = Path(args.vault).expanduser().resolve() if args.vault else default_vault().resolve()
    topics_dir = vault / "02-topics"
    if not topics_dir.is_dir():
        raise SystemExit(f"找不到 02-topics：{topics_dir}")

    report = []
    for topic in sorted(p for p in topics_dir.iterdir() if p.is_dir()):
        hub = next((topic / c for c in HUB_CANDIDATES if (topic / c).exists()), None)
        if hub is None:
            continue
        text = FENCE.sub("", hub.read_text(encoding="utf-8", errors="ignore"))
        linked = {link_target(m.group(1)) for m in WIKILINK.finditer(text)}
        linked_bases = {os.path.basename(x) for x in linked}

        missing = []
        for sub in ("00-收集", "00-收集-外部"):
            d = topic / sub
            if not d.is_dir():
                continue
            for f in sorted(d.glob("*.md")):
                if f.name.startswith("_"):
                    continue
                stem = f.stem
                if stem not in linked and stem not in linked_bases:
                    missing.append({"dir": sub, "file": f.name, "stem": stem})
        if missing:
            report.append({
                "topic": topic.name,
                "hub": str(hub.relative_to(vault)),
                "missing": missing,
            })

    if args.json:
        print(json.dumps({"vault": str(vault), "topics": report}, ensure_ascii=False, indent=2))
        return

    print(f"vault: {vault}")
    if not report:
        print("PASS — 所有专题中枢都已登记 00-收集 / 00-收集-外部 的内容文件")
        return
    for t in report:
        print(f"\n## {t['topic']} — {t['hub']} 缺 {len(t['missing'])} 条")
        for m in t["missing"]:
            print(f"- {m['dir']}/{m['file']}  →  建议追加：- [[{m['stem']}]] — ")


if __name__ == "__main__":
    main()
