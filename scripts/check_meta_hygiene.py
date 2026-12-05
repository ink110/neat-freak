#!/usr/bin/env python3
"""检查 / 整理专题根目录与过程产物。

规则（ink）：
- 非内容文件统一放 `_meta/`：progress、reports、scripts、项目约定、manifest；
- `00-收集/` 只放编号文章，不放 `_ai-report` / `_dedup`；
- 过程产物（`_distill-plan.json` / `_distill-results.json` / `*.tmp` / `*.log` / `*.bak`）
  在结果确认后自动清理；
- 已完成的 `_meta/progress.md` 归档到 `_meta/archive/`。

用法：
  python3 check_meta_hygiene.py [--vault <库根>] [--json]
  python3 check_meta_hygiene.py --organize --clean --archive-completed
退出码：0 通过；1 还有待处理项。
"""
import argparse
import json
import os
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

SKIP_DIRS = {'.obsidian', '.git', '05_skills', 'node_modules', 'eagle-cache', '04-eagle-cache'}
ROOT_STRAY = {'progress.md', 'CLAUDE.md', 'scripts', 'manifest.json'}
PROCESS_NAMES = {'_distill-plan.json', '_distill-results.json'}
PROCESS_EXTS = {'.tmp', '.log', '.bak'}
REPORT_NAMES = {'_ai-report.md', '_dedup.md'}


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


def scan(vault):
    stray, process, completed = [], [], []
    topics = vault / '02-topics'
    for topic in sorted(topics.iterdir()) if topics.is_dir() else []:
        if not topic.is_dir():
            continue
        for name in ROOT_STRAY:
            p = topic / name
            if p.exists():
                stray.append(str(p.relative_to(vault)))
        for name in REPORT_NAMES:
            p = topic / '00-收集' / name
            if p.exists():
                stray.append(str(p.relative_to(vault)))
        for dirpath, dirnames, files in os.walk(topic):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
            for f in files:
                p = Path(dirpath) / f
                if f in PROCESS_NAMES or p.suffix.lower() in PROCESS_EXTS:
                    process.append(str(p.relative_to(vault)))
        progress = topic / '_meta' / 'progress.md'
        if progress.exists():
            text = progress.read_text(encoding='utf-8', errors='ignore')
            if '[x]' in text.lower() and '[ ]' not in text:
                completed.append(str(progress.relative_to(vault)))
    return stray, process, completed


def organize(vault):
    moved = []
    topics = vault / '02-topics'
    for topic in sorted(topics.iterdir()) if topics.is_dir() else []:
        if not topic.is_dir():
            continue
        meta = topic / '_meta'
        # 根目录 progress
        progress = topic / 'progress.md'
        if progress.exists():
            text = progress.read_text(encoding='utf-8', errors='ignore')
            done = '[x]' in text.lower() and '[ ]' not in text
            if done:
                date = datetime.fromtimestamp(progress.stat().st_mtime).strftime('%Y-%m-%d')
                dst = meta / 'archive' / f'progress-{date}.md'
            else:
                dst = meta / 'progress.md'
            dst.parent.mkdir(parents=True, exist_ok=True)
            if not dst.exists():
                shutil.move(str(progress), str(dst))
                moved.append((str(progress.relative_to(vault)), str(dst.relative_to(vault))))
        # 根目录 CLAUDE.md
        claude = topic / 'CLAUDE.md'
        if claude.exists():
            dst = meta / '项目约定.md'
            if not dst.exists():
                meta.mkdir(parents=True, exist_ok=True)
                shutil.move(str(claude), str(dst))
                moved.append((str(claude.relative_to(vault)), str(dst.relative_to(vault))))
        # 根目录 scripts
        scripts = topic / 'scripts'
        if scripts.is_dir():
            dst = meta / 'scripts'
            if not dst.exists():
                meta.mkdir(parents=True, exist_ok=True)
                shutil.move(str(scripts), str(dst))
                moved.append((str(scripts.relative_to(vault)), str(dst.relative_to(vault))))
        # 根目录 manifest.json
        manifest = topic / 'manifest.json'
        if manifest.exists():
            dst = meta / 'manifest.json'
            if not dst.exists():
                meta.mkdir(parents=True, exist_ok=True)
                shutil.move(str(manifest), str(dst))
                moved.append((str(manifest.relative_to(vault)), str(dst.relative_to(vault))))
        # 00-收集 报告
        reports = meta / 'reports'
        for name in REPORT_NAMES:
            src = topic / '00-收集' / name
            if src.exists():
                reports.mkdir(parents=True, exist_ok=True)
                dst = reports / name
                if not dst.exists():
                    shutil.move(str(src), str(dst))
                    moved.append((str(src.relative_to(vault)), str(dst.relative_to(vault))))
        # 索引链接
        idx = topic / 'index.md'
        if idx.exists():
            text = idx.read_text(encoding='utf-8', errors='ignore')
            orig = text
            text = re.sub(r'\[\[_ai-report(?:\|[^\]]+)?\]\]',
                          '[[_meta/reports/_ai-report|_ai-report]]', text)
            text = re.sub(r'\[\[_dedup(?:\|[^\]]+)?\]\]',
                          '[[_meta/reports/_dedup|_dedup]]', text)
            if text != orig:
                idx.write_text(text, encoding='utf-8')
    return moved


def archive_completed(vault):
    moved = []
    topics = vault / '02-topics'
    for topic in sorted(topics.iterdir()) if topics.is_dir() else []:
        progress = topic / '_meta' / 'progress.md'
        if not progress.exists():
            continue
        text = progress.read_text(encoding='utf-8', errors='ignore')
        if '[x]' in text.lower() and '[ ]' not in text:
            date = datetime.fromtimestamp(progress.stat().st_mtime).strftime('%Y-%m-%d')
            dst = topic / '_meta' / 'archive' / f'progress-{date}.md'
            dst.parent.mkdir(parents=True, exist_ok=True)
            if not dst.exists():
                shutil.move(str(progress), str(dst))
                moved.append((str(progress.relative_to(vault)), str(dst.relative_to(vault))))
    return moved


def clean_process(vault, process):
    removed = []
    for rel in process:
        p = vault / rel
        if p.exists():
            p.unlink()
            removed.append(rel)
    return removed


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--vault')
    ap.add_argument('--json', action='store_true')
    ap.add_argument('--organize', action='store_true')
    ap.add_argument('--clean', action='store_true')
    ap.add_argument('--archive-completed', action='store_true')
    args = ap.parse_args()
    vault = Path(args.vault).expanduser().resolve() if args.vault else default_vault()
    if not vault or not vault.is_dir():
        raise SystemExit('找不到 vault：请用 --vault 指定，或配置 obsidian.vault')

    moved, archived, removed = [], [], []
    if args.organize:
        moved = organize(vault)
    if args.archive_completed:
        archived = archive_completed(vault)
    stray, process, completed = scan(vault)
    if args.clean:
        removed = clean_process(vault, process)
        stray, process, completed = scan(vault)

    report = {
        'vault': str(vault),
        'passed': not (stray or process or completed),
        'stray': stray,
        'process_artifacts': process,
        'completed_progress': completed,
        'organized': moved,
        'archived': archived,
        'removed': removed,
    }
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
    else:
        print(f'vault: {vault}')
        print(f'stray non-content: {len(stray)}')
        for x in stray:
            print('  STRAY', x)
        print(f'process artifacts: {len(process)}')
        for x in process:
            print('  PROCESS', x)
        print(f'completed progress: {len(completed)}')
        for x in completed:
            print('  COMPLETED', x)
        if moved:
            print('organized:')
            for a, b in moved:
                print(f'  {a} -> {b}')
        if archived:
            print('archived:', len(archived))
        if removed:
            print('removed:', len(removed))
        print('PASS' if not (stray or process or completed) else 'FAIL — 用 --organize --clean --archive-completed 处理')
    sys.exit(0 if not (stray or process or completed) else 1)


if __name__ == '__main__':
    main()
