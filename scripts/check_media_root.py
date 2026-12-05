#!/usr/bin/env python3
"""检查 Obsidian 素材是否统一在库根 eagle-cache。

规则（ink）：
- 所有图片 / GIF / 音频 / 视频必须在 <vault>/eagle-cache/；
- topics/、notes/ 下不得出现 assets/、attachments/、局部 eagle-cache/；
- 笔记里的媒体链接统一 ![[eagle-cache/...]]。

用法：
  python3 check_media_root.py [--vault <库根>] [--json]
退出码：0 通过；1 有问题。
"""
import argparse
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path

MEDIA_EXTS = {'.jpg', '.jpeg', '.png', '.gif', '.webp', '.svg', '.mp4', '.mov', '.m4v',
              '.mp3', '.m4a', '.wav', '.aac', '.pdf', '.other'}
MEDIA_RE = re.compile(r'\.(jpg|jpeg|png|gif|webp|svg|mp4|mov|m4v|mp3|m4a|wav|aac|pdf|other)$', re.I)
SKIP_DIRS = {'.obsidian', '.git', '05_skills', 'node_modules'}


def resolve_vault(arg):
    if arg:
        vault = Path(arg).expanduser().resolve()
        return vault, vault / '04-eagle-cache'
    cfg_path = Path(os.environ.get('TOME_CONFIG', '~/.config/tome/config.json')).expanduser()
    try:
        cfg = json.loads(cfg_path.read_text(encoding='utf-8'))
    except Exception:
        cfg = {}
    media = cfg.get('media') or {}
    local = media.get('local_root')
    if local:
        eagle = Path(local).expanduser().resolve()
        vault = eagle.parent if eagle.name in ('eagle-cache', '04-eagle-cache') else eagle
        return vault, eagle
    vault_raw = (cfg.get('obsidian') or {}).get('vault')
    if vault_raw:
        vault = Path(vault_raw).expanduser().resolve()
        return vault, vault / '04-eagle-cache'
    raise SystemExit('找不到 vault：请用 --vault 指定，或在 ~/.config/tome/config.json 配置 obsidian.vault')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--vault')
    ap.add_argument('--json', action='store_true')
    args = ap.parse_args()

    vault, eagle = resolve_vault(args.vault)
    if not vault.is_dir():
        raise SystemExit(f'vault 不存在：{vault}')

    outside = []
    local_dirs = []
    old_links = []
    broken = []
    counts = Counter()

    for dirpath, dirnames, files in os.walk(vault):
        p = Path(dirpath)
        if p.resolve() == eagle:
            dirnames[:] = []
            continue
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        if p.name in ('assets', 'attachments', 'eagle-cache', '04-eagle-cache') and p.name != eagle.name:
            local_dirs.append(str(p.relative_to(vault)))
        for f in files:
            fp = p / f
            if fp.suffix.lower() in MEDIA_EXTS:
                outside.append(str(fp.relative_to(vault)))

    for dirpath, dirnames, files in os.walk(vault):
        p = Path(dirpath)
        if p.resolve() == eagle:
            dirnames[:] = []
            continue
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for f in files:
            if not f.endswith('.md'):
                continue
            note = p / f
            text = note.read_text(encoding='utf-8', errors='ignore')
            for m in re.finditer(r'!?\[\[([^\]]+)\]\]', text):
                link = m.group(1).split('|')[0].strip()
                if not MEDIA_RE.search(link):
                    continue
                if link.startswith(('assets/', 'attachments/')):
                    old_links.append((str(note.relative_to(vault)), link))
                candidates = [p / link, vault / link, eagle / Path(link).name]
                if not any(c.exists() for c in candidates):
                    broken.append((str(note.relative_to(vault)), link))

    for sub in ('articles', 'videos', 'lectures'):
        d = eagle / sub
        if d.is_dir():
            counts[sub] = sum(len(fs) for _, _, fs in os.walk(d))
    counts['flat'] = len([f for f in eagle.iterdir() if f.is_file()]) if eagle.is_dir() else 0

    issues = bool(outside or local_dirs or old_links or broken)
    report = {
        'vault': str(vault),
        'eagle_cache': str(eagle),
        'passed': not issues,
        'media_outside_eagle_cache': len(outside),
        'local_media_dirs': local_dirs,
        'old_prefix_links': len(old_links),
        'broken_media_links': len(broken),
        'counts': dict(counts),
        'examples': {
            'outside': outside[:10],
            'old_links': old_links[:10],
            'broken': broken[:10],
        },
    }
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
    else:
        print(f'vault: {vault}')
        print(f'eagle-cache: {eagle}')
        print(f'media outside eagle-cache: {len(outside)}')
        print(f'local media dirs: {len(local_dirs)}')
        print(f'old assets/attachments links: {len(old_links)}')
        print(f'broken media links: {len(broken)}')
        print('eagle-cache counts: ' + ', '.join(f'{k}={v}' for k, v in counts.items()))
        for label, items in (('OUTSIDE', outside[:10]), ('LOCAL_DIR', local_dirs[:10]),
                             ('OLD_LINK', old_links[:10]), ('BROKEN', broken[:10])):
            for item in items:
                print(f'  {label}: {item}')
        print('PASS' if not issues else 'FAIL — 先报告清单，迁移前备份，不要自动删除')
    sys.exit(0 if not issues else 1)


if __name__ == '__main__':
    main()
