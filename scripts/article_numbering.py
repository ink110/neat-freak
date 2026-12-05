#!/usr/bin/env python3
"""按添加顺序给 topics/*/00-收集 的文章补序号。

- 已有编号、且未编号文章都排在后面的专题：只给未编号文章追加下一个号；
- 其他情况：按添加顺序整体重排 001..N；
- 默认 dry-run；--apply 才会改名并更新 wikilink。
"""
import argparse, json, os, re, shutil, tarfile, time
from pathlib import Path
from datetime import datetime

NUM_RE = re.compile(r'^(\d{2,4})[-：:]\s*')
EMBED_RE = re.compile(r'(?<!\d)(\d{2,4})[：:]')
INDEX_LINK_RE = re.compile(r'\[\[([^\]|#\\]+)')
SKIP_DIRS = {'.obsidian', '.git', '05_skills', 'node_modules', 'eagle-cache', '04-eagle-cache'}


def collect_order(files, index_links):
    pos = {}
    for i, name in enumerate(index_links):
        pos.setdefault(name, i)
    def key(f):
        if f.stem in pos:
            return (0, pos[f.stem], f.name)
        st = f.stat()
        birth = getattr(st, 'st_birthtime', st.st_ctime)
        return (1, birth, f.name)
    return sorted(files, key=key)


def unique_name(collect, proposed, old):
    if proposed == old.name:
        return proposed
    if not (collect / proposed).exists():
        return proposed
    stem, ext = os.path.splitext(proposed)
    n = 2
    while (collect / f'{stem}-{n}{ext}').exists():
        n += 1
    return f'{stem}-{n}{ext}'


def plan_topic(topic):
    collect = topic / '00-收集'
    if not collect.is_dir():
        return None
    files = [f for f in collect.glob('*.md') if not f.name.startswith('_')]
    if not files:
        return None
    idx = topic / 'index.md'
    index_text = idx.read_text(encoding='utf-8') if idx.exists() else ''
    index_links = INDEX_LINK_RE.findall(index_text)
    ordered = collect_order(files, index_links)
    numbered = [f for f in ordered if NUM_RE.match(f.name)]
    unnumbered = [f for f in ordered if not NUM_RE.match(f.name)]
    if not unnumbered:
        return None

    mapping = {}
    mode = 'append'
    width = 3

    # 标题里已经有 001： / 马云013： 这类序号：只加一个同号前缀，按嵌入序号排序
    if not numbered:
        embed_hits = [(f, EMBED_RE.search(f.name)) for f in files]
        if all(m for _, m in embed_hits):
            width = max(3, max(len(m.group(1)) for _, m in embed_hits))
            for f, m in sorted(embed_hits, key=lambda x: (int(x[1].group(1)), x[0].name)):
                num = int(m.group(1))
                rest = f.name[:m.start()] + '：' + f.name[m.end():]
                proposed = unique_name(collect, f'{num:0{width}d}-{rest}', f)
                mapping[f.stem] = Path(proposed).stem
            return {'topic': topic.name, 'count': len(files), 'numbered': 0,
                    'unnumbered': len(unnumbered), 'mode': 'prefix-embedded',
                    'width': width, 'mapping': mapping}

    if numbered:
        width = len(NUM_RE.match(numbered[0].name).group(1))
        nums = [int(NUM_RE.match(f.name).group(1)) for f in numbered]
        max_num = max(nums)
        last_num_pos = max(ordered.index(f) for f in numbered)
        first_un_pos = min(ordered.index(f) for f in unnumbered)
        if first_un_pos < last_num_pos:
            mode = 'renumber-all'
        else:
            n = max_num + 1
            for f in unnumbered:
                pref = f'{n:0{width}d}'
                proposed = unique_name(collect, f'{pref}-{f.name}', f)
                mapping[f.stem] = Path(proposed).stem
                n += 1
    else:
        mode = 'renumber-all'

    if mode == 'renumber-all':
        width = max(3, len(str(len(ordered))))
        n = 1
        for f in ordered:
            rest = NUM_RE.sub('', f.name)
            pref = f'{n:0{width}d}'
            proposed = unique_name(collect, f'{pref}-{rest}', f)
            mapping[f.stem] = Path(proposed).stem
            n += 1
    return {'topic': topic.name, 'count': len(files), 'numbered': len(numbered),
            'unnumbered': len(unnumbered), 'mode': mode, 'width': width,
            'mapping': mapping}


def update_links(vault, mapping):
    changed = 0
    notes_changed = 0
    for dirpath, dirnames, files in os.walk(vault):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for f in files:
            if not f.endswith('.md'):
                continue
            p = Path(dirpath) / f
            text = p.read_text(encoding='utf-8', errors='ignore')
            orig = text
            for old, new in mapping.items():
                for suffix in (']]', '\\|', '|', '#'):
                    needle = f'[[{old}{suffix}'
                    if needle in text:
                        changed += text.count(needle)
                        text = text.replace(needle, f'[[{new}{suffix}')
                for needle, repl in ((f']({old}.md)', f']({new}.md)'), (f']({old})', f']({new})')):
                    if needle in text:
                        changed += text.count(needle)
                        text = text.replace(needle, repl)
            if text != orig:
                p.write_text(text, encoding='utf-8')
                notes_changed += 1
                changed += sum(1 for old in mapping if f'[[{old}' in orig)
    return changed, notes_changed


def default_vault() -> str:
    cfg = Path.home() / '.config' / 'tome' / 'config.json'
    try:
        data = json.loads(cfg.read_text(encoding='utf-8'))
        v = (data.get('obsidian') or {}).get('vault')
        if v:
            return str(Path(v).expanduser())
    except Exception:
        pass
    return os.environ.get('INK_VAULT', '')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--vault', default=None)
    ap.add_argument('--apply', action='store_true')
    ap.add_argument('--json', action='store_true')
    args = ap.parse_args()
    vault_arg = args.vault or default_vault()
    if not vault_arg:
        raise SystemExit('找不到库根：用 --vault 指定，或配置 ~/.config/tome/config.json 的 obsidian.vault')
    vault = Path(vault_arg).expanduser().resolve()
    plans = []
    for topic in sorted((vault / '02-topics').iterdir()):
        if topic.is_dir():
            p = plan_topic(topic)
            if p:
                plans.append(p)

    total = sum(len(p['mapping']) for p in plans)
    print(f'vault: {vault}')
    for p in plans:
        sample = list(p['mapping'].items())
        print(f"\n{p['topic']}: {p['count']} articles, numbered={p['numbered']}, "
              f"unnumbered={p['unnumbered']}, mode={p['mode']}, renames={len(p['mapping'])}")
        for old, new in sample[:3]:
            print(f'  {old[:60]} -> {new[:60]}')
        if len(sample) > 3:
            print(f'  ... ({len(sample)-3} more)')
    print(f'\ntotal renames: {total}')

    if args.json:
        print(json.dumps([{'topic': p['topic'], 'count': p['count'], 'mode': p['mode'],
                           'renames': len(p['mapping']), 'mapping': p['mapping']} for p in plans],
                         ensure_ascii=False, indent=1))
    if not args.apply:
        print('\nDRY-RUN（加 --apply 才会执行）')
        raise SystemExit(1 if total else 0)

    stamp = time.strftime('%Y%m%d-%H%M%S')
    backup = Path.home() / '.local' / 'state' / 'tome' / 'backups' / f'article-numbering-{stamp}'
    backup.mkdir(parents=True, exist_ok=True)
    md_tar = backup / 'notes-before.tar.gz'
    with tarfile.open(md_tar, 'w:gz') as tar:
        for dirpath, dirnames, files in os.walk(vault):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
            for f in files:
                if f.endswith('.md'):
                    p = Path(dirpath) / f
                    tar.add(p, arcname=os.path.relpath(p, vault))
    all_map = {}
    for p in plans:
        all_map.update(p['mapping'])
    (backup / 'rename-map.json').write_text(json.dumps(all_map, ensure_ascii=False, indent=1), encoding='utf-8')

    for p in plans:
        collect = vault / '02-topics' / p['topic'] / '00-收集'
        for old, new in p['mapping'].items():
            src = collect / f'{old}.md'
            dst = collect / f'{new}.md'
            if src.exists() and not dst.exists():
                src.rename(dst)
    changed, notes_changed = update_links(vault, all_map)
    print(f'\nbackup: {backup}')
    print(f'renamed: {total}; link mentions touched: {changed}; notes changed: {notes_changed}')


if __name__ == '__main__':
    main()
