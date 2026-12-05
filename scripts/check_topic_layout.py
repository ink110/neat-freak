#!/usr/bin/env python3
"""检查专题笔记是否统一在 topics/<专题>/00-收集。

规则（ink）：视频、图文、文章等所有爬取内容都放 `00-收集`；
不要再出现 `30-视频` / `30-图文` 这类按媒体拆分的笔记目录（媒体文件另放 eagle-cache）。

用法：
  python3 check_topic_layout.py [--vault <库根>] [--json]
退出码：0 通过；1 有按媒体拆分的专题目录。
"""
import argparse
import json
import os
import sys
from pathlib import Path

SKIP_DIRS = {'.obsidian', '.git', '05_skills', 'node_modules', 'eagle-cache', '04-eagle-cache'}
MEDIA_NOTE_DIRS = {'30-视频', '30-图文', '30-音频'}


def default_vault():
    cfg_path = Path(os.environ.get('TOME_CONFIG', '~/.config/tome/config.json')).expanduser()
    try:
        cfg = json.loads(cfg_path.read_text(encoding='utf-8'))
    except Exception:
        cfg = {}
    vault = (cfg.get('obsidian') or {}).get('vault')
    if vault:
        return Path(vault).expanduser().resolve()
    local = ((cfg.get('media') or {}).get('local_root'))
    if local:
        p = Path(local).expanduser().resolve()
        return p.parent if p.name in ('eagle-cache', '04-eagle-cache') else p
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--vault')
    ap.add_argument('--json', action='store_true')
    args = ap.parse_args()
    vault = Path(args.vault).expanduser().resolve() if args.vault else default_vault()
    if not vault or not vault.is_dir():
        raise SystemExit('找不到 vault：请用 --vault 指定，或配置 obsidian.vault')

    topics = vault / '02-topics'
    issues = []
    for topic in sorted(topics.iterdir()) if topics.is_dir() else []:
        if not topic.is_dir():
            continue
        for name in MEDIA_NOTE_DIRS:
            d = topic / name
            if d.exists():
                md = [str(p.relative_to(vault)) for p in d.rglob('*.md')]
                issues.append({'topic': topic.name, 'dir': str(d.relative_to(vault)),
                               'markdown_count': len(md), 'examples': md[:5]})

    report = {'vault': str(vault), 'passed': not issues, 'issues': issues}
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
    else:
        print(f'vault: {vault}')
        print(f'media-specific note dirs: {len(issues)}')
        for item in issues:
            print(f"  {item['dir']} ({item['markdown_count']} md)")
            for ex in item['examples']:
                print('    ', ex)
        print('PASS' if not issues else 'FAIL — 视频/图文/文章笔记统一放 00-收集')
    sys.exit(0 if not issues else 1)


if __name__ == '__main__':
    main()
