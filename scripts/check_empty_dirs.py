#!/usr/bin/env python3
"""检查 / 清理 Obsidian 库里的空目录。

空目录定义：除 .DS_Store / .gitkeep / .keep 外没有任何文件，也没有非空子目录。
用法：
  python3 check_empty_dirs.py [--vault <库根>] [--json] [--delete]
退出码：0 无空目录（或已清理）；1 发现空目录。
"""
import argparse
import json
import os
import sys
from pathlib import Path

SKIP_DIRS = {'.obsidian', '.git', '05_skills', 'node_modules', '04-eagle-cache'}
IGNORE_FILES = {'.DS_Store', '.gitkeep', '.keep'}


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


def find_empty(vault):
    empty = []
    for dirpath, dirnames, files in os.walk(vault, topdown=False):
        p = Path(dirpath)
        if p.resolve() == vault:
            continue
        if any(part in SKIP_DIRS for part in p.parts):
            continue
        real_files = [f for f in files if f not in IGNORE_FILES]
        real_dirs = [d for d in dirnames if (p / d).exists()]
        if not real_files and not real_dirs:
            empty.append(p)
    return empty


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--vault')
    ap.add_argument('--json', action='store_true')
    ap.add_argument('--delete', action='store_true')
    args = ap.parse_args()
    vault = Path(args.vault).expanduser().resolve() if args.vault else default_vault()
    if not vault or not vault.is_dir():
        raise SystemExit('找不到 vault：请用 --vault 指定，或配置 obsidian.vault')

    empty = find_empty(vault)
    report = {
        'vault': str(vault),
        'empty_dirs': [str(p.relative_to(vault)) for p in empty],
        'count': len(empty),
        'deleted': 0,
    }
    if args.delete:
        for p in empty:
            for junk in IGNORE_FILES:
                f = p / junk
                if f.exists():
                    f.unlink()
            try:
                p.rmdir()
                report['deleted'] += 1
            except OSError:
                pass
        empty = find_empty(vault)
        report['remaining'] = [str(p.relative_to(vault)) for p in empty]

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
    else:
        print(f'vault: {vault}')
        print(f'empty dirs: {report["count"]}')
        for p in report['empty_dirs']:
            print('  ', p)
        if args.delete:
            print(f'deleted: {report["deleted"]}, remaining: {len(report.get("remaining", []))}')
        print('PASS' if not empty else 'FAIL — 空目录需要清理（加 --delete）')
    sys.exit(0 if not empty else 1)


if __name__ == '__main__':
    main()
