#!/usr/bin/env python3
"""Read-only audit for Markdown vaults and skill libraries.

Use --vault for link checks, --profile for a specific layout,
--rules for local conventions, or --only to inspect skills independently.
"""
from __future__ import annotations

import argparse
import json
import os
import posixpath
import unicodedata
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

sys.dont_write_bytecode = True
import skill_audit
from vault_rules import (LABELS, NODE_DIRS, NODE_FILES, PROFILES, detect_profile,
                         load_rules, local_target, markdown_links, mask_examples)


def default_vault() -> str:
    """未指定 --vault 时先读 Tome 配置，其次使用 INK_VAULT。"""
    cfg = Path.home() / ".config" / "tome" / "config.json"
    try:
        data = json.loads(cfg.read_text(encoding="utf-8"))
        vault = (data.get("obsidian") or {}).get("vault")
        if vault:
            return str(Path(vault).expanduser())
    except Exception:
        pass
    return os.environ.get("INK_VAULT", "")


def resolve_vault(arg: str | None) -> str:
    vault = arg or default_vault()
    if not vault:
        raise SystemExit("找不到库根：用 --vault 指定，或配置 ~/.config/tome/config.json 的 obsidian.vault")
    return vault

# Directories never scanned as content. eagle-cache is kept for media resolution.
COMMON_SKIP = {".obsidian", ".git", ".trash", ".venv", "__pycache__", "node_modules",
               ".dsh", ".agents", ".claude", ".codex", ".opencode", ".openclaw"}
SKIP_DIRS = COMMON_SKIP | {"06_projects", "05_skills"}
TOP_LEVEL_ALLOWED = {"01-notes", "02-topics", "03-memory", "04-eagle-cache", "05_skills", "06_projects", "07_meta"}

# Controlled tag vocabulary (schema §9). Extend via _meta/audit-vocab.txt if needed.
BASE_VOCAB = {
    "B站口播", "ASR转写", "clippings", "video", "人物画像", "对标账号", "语料",
    "外部", "画像", "调研", "对话实录", "对手视角", "失败记录", "心智模型",
    "创业者思维", "公众号",
}

# Known historical naming exceptions documented in _meta/复刻指南.md.
KNOWN_NAMING_EXCEPTIONS = ("突发！DeepSeek", "GitHub！")

# Hub file names, in priority order.
HUB_CANDIDATES = ("index.md", os.path.join("10-导读", "导读.md"),
                  os.path.join("_meta", "progress.md"), "progress.md")


def has_draft(files, stem):
    """三件套配对：优先同名；否则按集号配对。

    raw/meta 沿用「人物NNN：标题」的原始命名，蒸馏稿用「NNN-标题」编号命名，
    两者不共享 stem，不能只按同名判断缺稿。
    """
    if stem + ".md" in files:
        return True
    m = re.search(r"(\d{3})[：:]", stem)
    if not m:
        return False
    prefix = m.group(1) + "-"
    return any(f.startswith(prefix) and f.endswith(".md") for f in files)


MD_LINK_RE = re.compile(r"(?<!\\)!?\[\[([^\]]+)\]\]")
FM_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n", re.S)
GEN_START_RE = re.compile(r"<!--\s*([\w:-]+):[^>]*?:start\s*-->")
GEN_END_RE = re.compile(r"<!--\s*([\w:-]+):[^>]*?:end\s*-->")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

SEVERITY_ORDER = {"error": 0, "warning": 1, "info": 2}
SEVERITY_ICON = {"error": "🔴", "warning": "🟡", "info": "🔵"}


def link_target(raw: str) -> str:
    """Target of an Obsidian wikilink: drop alias and anchor.

    In Markdown tables the alias separator is escaped as ``\\|``; treat it
    the same as a plain ``|`` so table links resolve.
    """
    return raw.replace("\\|", "|").split("|")[0].split("#")[0].strip()


def strip_code(text: str) -> str:
    """Remove fenced code blocks and inline code so examples don't count as violations."""
    text = re.sub(r"```.*?```", "", text, flags=re.S)
    text = re.sub(r"`[^`\n]+`", "", text)
    return text


def read_text(path: str) -> str:
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def parse_frontmatter(text: str):
    """Return (raw_frontmatter, body, body_offset). Empty frontmatter -> ('', text, 0)."""
    m = FM_RE.match(text)
    if not m:
        return "", text, 0
    # group(1) ends without the newline before the closing ---; add it back so
    # block lists whose only item is the last line still parse.
    return m.group(1) + "\n", text[m.end():], m.end()


def fm_scalar(fm: str, key: str) -> str:
    # Use [ \t] rather than \s: \s can cross newlines and make an empty value
    # swallow the next YAML line (e.g. "published:" then "created: ...").
    m = re.search(rf"^[ \t]*{re.escape(key)}[ \t]*:[ \t]*(.+?)[ \t]*$", fm, re.M)
    if not m:
        return ""
    return m.group(1).strip().strip('"').strip("'")


def fm_list(fm: str, key: str):
    """Parse inline [a, b] or block list under key."""
    out = []
    inline = re.search(rf"^\s*{re.escape(key)}\s*:\s*\[(.*?)\]\s*$", fm, re.M)
    if inline:
        for x in inline.group(1).split(","):
            x = x.strip().strip('"').strip("'")
            if x:
                out.append(x)
        return out
    block = re.search(rf"^\s*{re.escape(key)}\s*:\s*\n((?:[ \t]*-[ \t]*.+\n)+)", fm, re.M)
    if block:
        for line in block.group(1).splitlines():
            x = line.strip()
            if x.startswith("-"):
                x = x[1:].strip().strip('"').strip("'")
                if x:
                    out.append(x)
    return out


def mtime(path: str) -> float:
    try:
        return os.path.getmtime(path)
    except OSError:
        return 0.0


class Audit:
    def __init__(self, vault: str, topic: str | None, since_days: int | None,
                 profile=None, rules=None):
        self.vault = os.path.abspath(vault)
        self.profile = profile or ("ink-legacy" if topic else "generic")
        self.detected = None
        self.rules = rules
        if rules is not None:
            self.profile = "custom"
        self.file_paths = set()
        self.dir_paths = set()
        self.topic_filter = topic
        self.since_days = since_days
        self.cutoff = datetime.now().timestamp() - since_days * 86400 if since_days else None
        self.findings = []
        self.files = []          # all files (for resolution)
        self.md_files = []       # all markdown files
        self.rel = lambda p: Path(os.path.relpath(p, self.vault)).as_posix()
        self.all_base = set()    # basenames + md stems
        self.topic_objs = []
        self.included_topics = None   # set by check_topics for --since scoping
        self.hub_broken_paths = set() # hubs already covered by HUB_LINK_BROKEN
        self.stats = Counter()

    # ---------- collection ----------
    def walk(self):
        skip = SKIP_DIRS if self.profile == "ink-legacy" else COMMON_SKIP

        def unreadable(error):
            self.add("UNREADABLE", "error", self.rel(error.filename), "无法读取目录", "检查访问权限")

        for root, dirs, files in os.walk(self.vault, onerror=unreadable):
            dirs[:] = sorted(d for d in dirs if d not in skip and not os.path.islink(os.path.join(root, d)))
            self.dir_paths.add(unicodedata.normalize("NFC", self.rel(root)))
            for name in sorted(files):
                path = os.path.join(root, name)
                if os.path.islink(path) or not os.path.isfile(path):
                    continue
                self.files.append(path)
                self.file_paths.add(unicodedata.normalize("NFC", self.rel(path)))
                base = unicodedata.normalize("NFC", name)
                self.all_base.add(base)
                if name.lower().endswith(".md"):
                    self.all_base.add(base[:-3])
                    self.md_files.append(path)
        self.stats["md"] = len(self.md_files)
        self.stats["files"] = len(self.files)

    def in_scope(self, path: str) -> bool:
        """Scope filter: --topic limits to one topic; --since limits to recently touched files."""
        if self.profile != "ink-legacy":
            return not self.cutoff or not path or mtime(os.path.join(self.vault, path)) >= self.cutoff
        if self.topic_filter:
            if path.startswith("02-topics/"):
                parts = path.split("/")
                return len(parts) > 1 and parts[1] == self.topic_filter
            # Single-topic mode: keep memory/meta rules, skip unrelated notes.
            return not path or path.startswith(("03-memory/", "07_meta/"))
        if self.cutoff:
            if not path or path.startswith(("03-memory/", "07_meta/")):
                return True
            if path.startswith("02-topics/") and self.included_topics is not None:
                parts = path.split("/")
                return len(parts) > 1 and parts[1] in self.included_topics
            ap = os.path.join(self.vault, path)
            if os.path.isdir(ap):
                ap = max((os.path.join(r, f) for r, ds, fs in os.walk(ap) for f in fs),
                         key=mtime, default=ap)
            return os.path.isfile(ap) and mtime(ap) >= self.cutoff
        return True

    def add(self, code, severity, path, detail, suggestion="", autofix=False, topic=None, known=False, line=None):
        if path and code not in ("REQUIRED_DIR_MISSING", "REQUIRED_FILE_MISSING", "UNREADABLE") and not self.in_scope(path):
            return
        self.findings.append({
            **({"line": line} if line is not None else {}),
            "code": code,
            "severity": severity,
            "path": path,
            "detail": detail,
            "suggestion": suggestion,
            "autofix": autofix,
            "topic": topic,
            "known": known,
        })

    def resolve(self, target: str, source: str, *, wiki=True) -> bool:
        t = local_target(link_target(target) if wiki else target)
        if not t:
            return True
        t = unicodedata.normalize("NFC", t.replace("\\", "/"))
        if wiki and "/" not in t and t in self.all_base:
            return True
        # A Markdown path is relative to the source, even when names repeat.
        bases = [posixpath.dirname(unicodedata.normalize("NFC", source))]
        if t.startswith("/"):
            bases = [""]
            t = t.lstrip("/")
        elif wiki:
            bases.append("")
        for base in bases:
            path = posixpath.normpath(posixpath.join(base, t))
            if path in self.file_paths or (not wiki and path in self.dir_paths):
                return True
            if wiki and path + ".md" in self.file_paths:
                return True
        return False

    def check_requirements(self):
        if self.profile == "ink-node":
            required = {"required_dirs": NODE_DIRS, "required_files": NODE_FILES}
            for path in sorted(self.dir_paths):
                if "/" not in path and not path.startswith(".") and path not in NODE_DIRS:
                    self.add("UNEXPECTED_TOP_LEVEL", "warning", path, "目录不在 Ink Node 的八个顶层目录内",
                             "核对本库 AGENTS.md，确认是否有意新增")
        elif self.profile == "custom":
            required = self.rules
        else:
            return
        for key, paths, code, noun in (
            ("required_dirs", self.dir_paths, "REQUIRED_DIR_MISSING", "目录"),
            ("required_files", self.file_paths, "REQUIRED_FILE_MISSING", "文件"),
        ):
            for path in required[key]:
                if unicodedata.normalize("NFC", path) not in paths:
                    self.add(code, "error", path, f"{LABELS[self.profile]}规则需要的{noun}缺失",
                             "检查路径和所选规则，确认是否应恢复")

    # ---------- checks ----------
    def check_top_level(self):
        if not os.path.isdir(self.vault):
            self.add("VAULT_MISSING", "error", "", f"库根不存在：{self.vault}", "检查路径或传 --vault")
            return
        for name in sorted(os.listdir(self.vault)):
            p = os.path.join(self.vault, name)
            if name.startswith("."):
                if name == ".DS_Store":
                    self.add("DS_STORE", "info", name, "macOS 垃圾文件", "可删除（无需确认，属系统文件）")
                continue
            if os.path.isdir(p) and name not in TOP_LEVEL_ALLOWED:
                self.add("UNEXPECTED_TOP_LEVEL", "warning", name, "顶层出现约定外目录", "按结构约定：顶层只允许 01-notes/02-topics/03-memory/07_meta 等；新需求优先做专题")
        for doc, sev in (("07_meta/结构约定.md", "error"), ("03-memory/MEMORY.md", "error")):
            if not os.path.exists(os.path.join(self.vault, doc)):
                self.add("RULE_DOC_MISSING", sev, doc, "核心规则/索引文件缺失", "恢复该文件；schema 先行")
        entry = os.path.join(self.vault, "CLAUDE.md")
        if not os.path.exists(entry):
            self.add("PROJECT_CLAUDE_MISSING", "error", "CLAUDE.md",
                     "库根项目入口缺失", "建库根 CLAUDE.md：项目规则 + @03-memory/MEMORY.md；否则库根启动不会加载项目规则")
        claude = os.path.join(self.vault, "07_meta", "CLAUDE.md")
        if os.path.islink(claude) and not os.path.exists(claude):
            self.add("CLAUDE_SYMLINK_BROKEN", "error", "07_meta/CLAUDE.md", "symlink 目标不存在",
                     "若确实要镜像全局规则，重建 symlink；否则改成短指针")

    def detect_type(self, tp: str):
        subs = set(os.listdir(tp))
        if "10-画像" in subs:
            return "portrait"
        if "10-导读" in subs:
            return "book"
        if "10-笔记" in subs:
            return "collection"
        if "00-收集" in subs and "index.md" in subs:
            # 纯收集专题：只有 index + 00-收集，10-笔记 / 20-输出 按需再建。
            return "collection"
        return "unknown"

    def collect_corpus(self, tp: str):
        for d in ("00-收集", "00-收集-外部"):
            p = os.path.join(tp, d)
            if os.path.isdir(p):
                yield d, p

    def check_topic(self, name: str):
        tp = os.path.join(self.vault, "02-topics", name)
        ttype = self.detect_type(tp)
        subs = set(os.listdir(tp))
        obj = {"name": name, "type": ttype, "hub": None, "hub_kind": None,
               "counts": {}, "coverage": {}, "corpus_style": None}
        if ttype == "unknown":
            self.add("TOPIC_TYPE_UNKNOWN", "warning", f"02-topics/{name}", "专题不符合 A/B/C 任一模板", "按结构约定选一种模板；不要混搭", topic=name)

        # hub
        hub = None
        for cand in HUB_CANDIDATES:
            p = os.path.join(tp, cand)
            if os.path.exists(p):
                hub = cand
                break
        if hub is None:
            self.add("TOPIC_NO_HUB", "error", f"02-topics/{name}", "没有 index.md / 10-导读/导读.md / _meta/progress.md", "建中枢页并登记现有内容", topic=name)
        else:
            obj["hub"] = hub
            if hub.endswith("progress.md") and "index.md" not in subs:
                self.add("TOPIC_NO_INDEX", "warning", f"02-topics/{name}/{hub}",
                         "只有 _meta/progress.md，没有 index.md 中枢页", "补 index.md；progress 只记录进度，不替代中枢", topic=name)
                obj["hub_kind"] = "progress"
            elif hub.endswith("导读.md"):
                obj["hub_kind"] = "book"
            else:
                obj["hub_kind"] = "index"

        # collect dirs: flat + naming + triplet
        content_names = set()
        for dname, cdir in self.collect_corpus(tp):
            files = [f for f in os.listdir(cdir) if os.path.isfile(os.path.join(cdir, f))]
            subdirs = [f for f in os.listdir(cdir) if os.path.isdir(os.path.join(cdir, f))]
            obj["counts"][dname] = len(files)
            for sd in subdirs:
                if sd in ("eagle-cache", "04-eagle-cache"):
                    # Eagle Integration 插件可能把预览缓存落在收集目录里；不是内容子目录。
                    self.add("COLLECT_NOT_FLAT", "info", f"02-topics/{name}/{dname}/{sd}",
                             f"{dname}/ 下有 Eagle 插件缓存目录", "确认插件 Folder mapping；副本不要手删", topic=name)
                elif not sd.startswith("_duplicates-"):
                    self.add("COLLECT_NOT_FLAT", "warning", f"02-topics/{name}/{dname}/{sd}",
                             f"{dname}/ 下出现子目录", f"{dname}/ 必须平铺；{dname}/ 只允许 _duplicates-YYYYMMDD/ 子目录", topic=name)
                else:
                    n = len(os.listdir(os.path.join(cdir, sd)))
                    newest = max((mtime(os.path.join(cdir, sd, x)) for x in os.listdir(os.path.join(cdir, sd))), default=0)
                    age = (datetime.now().timestamp() - newest) / 86400 if newest else 0
                    sev = "warning" if age > 30 else "info"
                    self.add("DUP_QUARANTINE", sev, f"02-topics/{name}/{dname}/{sd}",
                             f"去重隔离区 {n} 个文件，最近修改 {age:.0f} 天前",
                             "确认无用后再删（删除必须 ink 确认）；不要直接清空", topic=name)
            mds = [f for f in files if f.endswith(".md") and not f.startswith("_")]
            if dname == "00-收集":
                content_names = {f[:-3] for f in mds}
            obj["counts"][dname + "_md"] = len(mds)
            # triplet
            raws = [f for f in files if f.endswith("_raw.txt")]
            metas = [f for f in files if f.endswith("_meta.json")]
            for r in raws:
                stem = r[:-8]
                if not has_draft(files, stem):
                    self.add("TRIPLET_MISSING", "error", f"02-topics/{name}/{dname}/{r}",
                             "有 raw 但没有对应蒸馏稿 .md", "补蒸馏稿，或从原始素材重新生成", topic=name)
                if stem + "_meta.json" not in files:
                    self.add("TRIPLET_MISSING", "error", f"02-topics/{name}/{dname}/{r}",
                             "有 raw 但没有对应 _meta.json", "补元数据（只增不改）", topic=name)
            for mt in metas:
                stem = mt[:-10]
                if not has_draft(files, stem):
                    self.add("TRIPLET_MISSING", "error", f"02-topics/{name}/{dname}/{mt}",
                             "有 _meta.json 但没有对应蒸馏稿 .md", "补蒸馏稿", topic=name)
            # naming style
            if dname == "00-收集" and mds:
                style, outliers = self.naming_style(name, ttype, mds)
                obj["corpus_style"] = style
                for f in outliers:
                    known = any(k in f for k in KNOWN_NAMING_EXCEPTIONS)
                    self.add("NAMING_OUTLIER", "info" if known else "warning",
                             f"02-topics/{name}/{dname}/{f}",
                             f"文件名不符合本专题主流命名（{style}）" + ("；已知历史例外" if known else ""),
                             "改名并同步 wikilink；历史例外可在结构约定中登记", topic=name, known=known)
            # raw coverage: count only corpus files that follow the dominant naming,
            # so a stray draft doesn't inflate the number.
            if dname == "00-收集" and raws and mds:
                style = obj.get("corpus_style") or ""
                corpus_mds = [f for f in mds if re.search(r"\d{3}[：:]", f)] if style.startswith("episodes") \
                    else ([f for f in mds if re.match(r"^\d{2,3}-", f)] if style.startswith("numbered") else mds)
                raw_stems = {r[:-8] for r in raws}
                raw_nums = set()
                for r in raws:
                    mnum = re.search(r"(\d{3})[：:]", r)
                    if mnum:
                        raw_nums.add(mnum.group(1))
                without_raw = []
                for f in corpus_mds:
                    if f[:-3] in raw_stems:
                        continue
                    fnum = re.match(r"^(\d{3})-", f)
                    if fnum and fnum.group(1) in raw_nums:
                        continue
                    without_raw.append(f)
                if without_raw:
                    self.add("RAW_COVERAGE", "info", f"02-topics/{name}/{dname}",
                             f"{len(corpus_mds)} 篇集号稿中 {len(without_raw)} 篇没有同名 `_raw.txt`（`{{标题}}_raw.txt`）",
                             "在 index 的原始素材区标注；若需逐字引用，补同名 raw（只增不改）", topic=name)
            # episode number gaps (gaps explained in _coverage.md are not reported)
            cov = os.path.join(cdir, "_coverage.md")
            if dname == "00-收集" and (obj.get("corpus_style") or "").startswith("episodes"):
                nums = []
                for f in mds:
                    mnum = re.search(r"(\d{3})[：:]", f)
                    if mnum:
                        nums.append(int(mnum.group(1)))
                if nums:
                    missing = sorted(set(range(min(nums), max(nums) + 1)) - set(nums))
                    explained = set()
                    if os.path.exists(cov):
                        mm = re.search(r"缺号[：:]\s*\[([^\]]*)\]", read_text(cov))
                        if mm:
                            explained = {int(x) for x in re.findall(r"\d+", mm.group(1))}
                    unexplained = [n for n in missing if n not in explained]
                    if unexplained:
                        shown = "、".join(f"{n:03d}" for n in unexplained[:20])
                        more = f" 等 {len(unexplained)} 个" if len(unexplained) > 20 else ""
                        self.add("EPISODE_GAP", "warning", f"02-topics/{name}/{dname}",
                                 f"集号缺口（未在 _coverage.md 解释）：{shown}{more}",
                                 "补采或补蒸馏；在 _coverage.md 记录缺号原因", topic=name)
                    dups = sorted(n for n, c in Counter(nums).items() if c > 1)
                    if dups:
                        self.add("EPISODE_DUPLICATE", "info", f"02-topics/{name}/{dname}",
                                 f"重复集号：{'、'.join(f'{n:03d}' for n in dups)}",
                                 "确认是否重复上传；在 _coverage.md 记录", topic=name)
            # coverage staleness
            if os.path.exists(cov):
                txt = read_text(cov)
                m = re.search(r"生成日期[：:]\s*(\d{4}-\d{2}-\d{2})", txt)
                if m:
                    newest = max((mtime(os.path.join(cdir, f)) for f in files), default=0)
                    newest_date = datetime.fromtimestamp(newest).date() if newest else None
                    cov_date = datetime.strptime(m.group(1), "%Y-%m-%d").date()
                    if newest_date and (newest_date - cov_date).days > 7:
                        self.add("COVERAGE_STALE", "warning", f"02-topics/{name}/{dname}/_coverage.md",
                                 f"覆盖度报告 {cov_date}，目录里最新文件 {newest_date}",
                                 "重跑采集工具的 coverage 生成；或手动补新增条目", topic=name)

        # hub coverage
        if hub and obj["hub_kind"] in ("index", "book") and content_names:
            hub_path = os.path.join(tp, hub)
            hub_txt = strip_code(read_text(hub_path))
            linked = {link_target(m.group(1)) for m in MD_LINK_RE.finditer(hub_txt)}
            linked_bases = {os.path.basename(x) for x in linked}
            missing = sorted(n for n in content_names if n not in linked and n not in linked_bases)
            obj["coverage"]["unlisted"] = missing
            if missing:
                sev = "info" if obj["hub_kind"] == "book" else "error"
                self.add("HUB_UNLISTED", sev, f"02-topics/{name}/{hub}",
                         f"00-收集/ 有 {len(content_names)} 篇，中枢未登记 {len(missing)} 篇",
                         "未登记条目只追加；已有条目的事实错误（链接、数量、raw 状态）必须一并修正", topic=name)
            broken = [link_target(m.group(1)) for m in MD_LINK_RE.finditer(hub_txt)
                      if not m.group().startswith("!") and not self.resolve(m.group(1), f"02-topics/{name}/{hub}")]
            if broken:
                obj["coverage"]["broken_hub"] = sorted(set(broken))[:50]
                self.add("HUB_LINK_BROKEN", "warning", f"02-topics/{name}/{hub}",
                         f"中枢页有 {len(set(broken))} 个链接指向不存在的文件",
                         "改名或删除后必须同步中枢页；先确认目标是否被改名", topic=name)
                self.hub_broken_paths.add(f"02-topics/{name}/{hub}")
            # generated blocks
            starts = Counter(GEN_START_RE.findall(hub_txt))
            ends = Counter(GEN_END_RE.findall(hub_txt))
            for k in set(starts) | set(ends):
                if starts[k] != ends[k]:
                    self.add("HUB_GENERATED_BLOCK_UNBALANCED", "error", f"02-topics/{name}/{hub}",
                             f"工具生成区块标记不配对：{k} start={starts[k]} end={ends[k]}",
                             "不要手改标记内内容；重跑对应采集工具修复", topic=name)

        # external coverage
        ext_dir = os.path.join(tp, "00-收集-外部")
        if os.path.isdir(ext_dir) and hub:
            ext = {f[:-3] for f in os.listdir(ext_dir) if f.endswith(".md") and not f.startswith("_")}
            # progress.md is a checklist, not a hub; don't require it to list external files.
            if ext and obj.get("hub_kind") != "progress":
                hub_txt = strip_code(read_text(os.path.join(tp, hub)))
                linked = {link_target(m.group(1)) for m in MD_LINK_RE.finditer(hub_txt)}
                missing = sorted(n for n in ext if n not in linked)
                if missing:
                    self.add("HUB_UNLISTED_EXTERNAL", "warning", f"02-topics/{name}/{hub}",
                             f"00-收集-外部/ 有 {len(ext)} 篇，中枢未登记 {len(missing)} 篇",
                             "在「外部素材」区补登记", topic=name)

        # portrait-specific
        if ttype == "portrait":
            self.check_portrait(name, tp)

        # empty dirs inside topic
        for root, dirs, files in os.walk(tp):
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
            if not dirs and not files:
                self.add("EMPTY_DIR", "info", self.rel(root), "空目录", "确认无用后删除（删除需 ink 确认）", topic=name)
        self.topic_objs.append(obj)

    def naming_style(self, name, ttype, mds):
        ep = [f for f in mds if re.search(r"\d{3}[：:]", f)]
        num = [f for f in mds if re.match(r"^\d{2,3}-", f)]
        n = len(mds)
        if len(ep) / n >= 0.6:
            return "episodes（三位集号：）", [f for f in mds if f not in ep]
        if len(num) / n >= 0.6:
            return "numbered（NN-标题）", [f for f in mds if f not in num]
        return "articles（无编号，按原标题）", []

    def check_portrait(self, name, tp):
        pdir = os.path.join(tp, "10-画像")
        if not os.path.isdir(pdir):
            return
        finals = [f for f in os.listdir(pdir)
                  if f.endswith(".md") and "思维操作系统" in f and not f.startswith("_")]
        if not finals:
            self.add("PORTRAIT_MISSING", "error", f"02-topics/{name}/10-画像",
                     "没有最终画像文件（*思维操作系统*.md）", "先产出画像 v1，再写输出", topic=name)
            return

        def version_key(f):
            m = re.search(r"思维操作系统\s*(\d+(?:\.\d+)?)", f)
            return float(m.group(1)) if m else 1.0

        finals.sort(key=version_key)
        latest = finals[-1]
        for f in finals:
            is_latest = (f == latest)
            p = os.path.join(pdir, f)
            fm, body, _ = parse_frontmatter(read_text(p))
            # Mandatory sections apply to the latest version; older versions are
            # historical and must not be rewritten ("版本号只增不改").
            if is_latest and fm and not re.search(r"^movable-skills\s*:", fm, re.M):
                self.add("PORTRAIT_NO_MOVABLE_SKILLS", "warning", self.rel(p),
                         "画像 frontmatter 缺 movable-skills", "补最硬的可迁移技能，作为跨人物索引", topic=name)
            if is_latest and "诚实边界" not in body:
                self.add("PORTRAIT_NO_HONEST_BOUNDARY", "warning", self.rel(p),
                         "最新画像缺「诚实边界」章节",
                         "补「诚实边界」；若已有等价内容（铁律 + 附录 B 未证实清单），在 schema 登记等价写法", topic=name)
            if is_latest and "未证实" not in body:
                self.add("PORTRAIT_NO_APPENDIX", "info", self.rel(p),
                         "最新画像未出现「未证实清单」", "外源结论必须区分实锤/指控/传闻", topic=name)

        # _调研 shard coverage vs collected episode numbers
        rndir = os.path.join(pdir, "_调研")
        coll = os.path.join(tp, "00-收集")
        if os.path.isdir(rndir) and os.path.isdir(coll):
            covered = set()
            for f in os.listdir(rndir):
                if not f.endswith(".md"):
                    continue
                for a, b in re.findall(r"[A-Za-z]?(\d{3})\s*[-–—~]\s*[A-Za-z]?(\d{3})", f):
                    covered.update(range(int(a), int(b) + 1))
            nums = set()
            for f in os.listdir(coll):
                m = re.search(r"(\d{3})[：:]", f)
                if m:
                    nums.add(int(m.group(1)))
            uncovered = sorted(nums - covered)
            exc = {}
            exc_path = os.path.join(tp, "_meta", "audit-exceptions.json")
            if os.path.exists(exc_path):
                try:
                    exc = json.loads(read_text(exc_path) or "{}")
                except json.JSONDecodeError:
                    exc = {}
            if covered and uncovered and exc.get("research_coverage_gap"):
                self.add("EXCEPTION_REGISTERED", "info", f"02-topics/{name}/_meta/audit-exceptions.json",
                         f"已登记例外：{exc['research_coverage_gap']}",
                         "无需处理；复核时看最新画像是否引用了未覆盖集号", topic=name)
            elif covered and uncovered:
                parts, start, prev = [], uncovered[0], uncovered[0]
                for n in uncovered[1:]:
                    if n == prev + 1:
                        prev = n
                        continue
                    parts.append(f"{start:03d}" + (f"-{prev:03d}" if prev != start else ""))
                    start = prev = n
                parts.append(f"{start:03d}" + (f"-{prev:03d}" if prev != start else ""))
                self.add("RESEARCH_COVERAGE_GAP", "warning", f"02-topics/{name}/10-画像/_调研",
                         f"分片调研覆盖 {len(covered)} 集，未覆盖 {len(uncovered)} 集："
                         f"{'、'.join(parts[:8])}" + ("…" if len(parts) > 8 else ""),
                         "补做分片提炼；若最新画像直接读了全量，在专题 `_meta/audit-exceptions.json` 登记为例外", topic=name)

    def check_links(self):
        legacy = self.profile == "ink-legacy"
        authors = set()
        if legacy:
            for path in self.md_files:
                fm, _, _ = parse_frontmatter(read_text(path))
                for author in fm_list(fm, "author"):
                    authors.add(link_target(author.replace("[[", "").replace("]]", "")))

        author_missing = Counter()
        for path in self.md_files:
            rp = self.rel(path)
            if not self.in_scope(rp) or (legacy and rp.startswith("07_meta/")):
                continue
            try:
                text = Path(path).read_text(encoding="utf-8-sig")
            except (OSError, UnicodeError):
                self.add("UNREADABLE", "error", rp, "无法读取笔记", "确认访问权限和 UTF-8 编码")
                continue
            self.stats["eagle_links"] += text.count("eagle://item/")
            _, body, offset = parse_frontmatter(text)
            first = text.count("\n", 0, offset) + 1
            for line, content in enumerate(mask_examples(body).splitlines(), first):
                for match in MD_LINK_RE.finditer(content):
                    target = link_target(match.group(1))
                    if not target or self.resolve(target, rp):
                        continue
                    if match.group().startswith("!"):
                        self.add("MEDIA_MISSING", "error", rp, f"内嵌文件不存在 [[{target}]]",
                                 "核对附件位置或修改引用", line=line)
                    elif target in authors or posixpath.basename(target) in authors:
                        author_missing[target] += 1
                    elif rp not in self.hub_broken_paths:
                        self.add("LINK_BROKEN_CONTENT", "warning", rp, f"找不到双链目标 [[{target}]]",
                                 "核对笔记名称和路径", line=line)
                for embed, target in markdown_links(content):
                    if self.resolve(target, rp, wiki=False):
                        continue
                    if embed:
                        self.add("MEDIA_MISSING", "error", rp, f"图片不存在 {target}",
                                 "核对图片位置或修改引用", line=line)
                    else:
                        self.add("LINK_BROKEN_CONTENT", "warning", rp, f"找不到链接目标 {target}",
                                 "从当前笔记所在目录核对相对路径", line=line)
        for name, n in sorted(author_missing.items(), key=lambda kv: (-kv[1], kv[0])):
            self.add("LINK_BROKEN_AUTHOR", "info", "", f"未解析的作者链接 [[{name}]] × {n} 处",
                     "需要跨文章聚合时再建作者档案", known=True)

    def check_content(self):
        vocab = set(BASE_VOCAB)
        vocab_file = os.path.join(self.vault, "07_meta", "audit-vocab.txt")
        if os.path.exists(vocab_file):
            for line in read_text(vocab_file).splitlines():
                line = line.strip()
                if line and not line.startswith("#"):
                    vocab.add(line)
        for name in os.listdir(os.path.join(self.vault, "02-topics")) if os.path.isdir(os.path.join(self.vault, "02-topics")) else []:
            vocab.add(name)

        for p in self.md_files:
            rp = self.rel(p)
            if rp.startswith("07_meta/"):
                continue
            parts = rp.split(os.sep)
            in_content = ("00-收集" in parts or "00-收集-外部" in parts or "10-画像" in parts
                          or "20-输出" in parts or parts[0] == "03-memory")
            if not in_content:
                continue
            b = os.path.basename(p)
            if b.startswith("_") or "_调研" in rp or b in ("index.md", "导读.md", "MEMORY.md", "00-索引.md"):
                continue
            txt = read_text(p)
            fm, body, _ = parse_frontmatter(txt)
            is_external = "00-收集-外部" in parts
            is_original = "00-收集" in parts or is_external
            typo_sev = "info" if is_original else "warning"
            if parts[0] == "03-memory":
                ttype = "memory"
            elif parts[0] == "02-topics" and len(parts) > 1:
                ttype = self.detect_type(os.path.join(self.vault, "02-topics", parts[1]))
            else:
                ttype = "collection"
            if not fm:
                # External material uses the body-only template in the schema; no frontmatter required.
                if is_external:
                    pass
                else:
                    auxiliary = (ttype == "book" or "20-输出" in parts
                                 or (ttype == "portrait" and "思维操作系统" not in b))
                    sev = "info" if auxiliary else "warning"
                    self.add("FM_MISSING", sev, rp, "内容文件缺 frontmatter", "补最小 frontmatter（title/source/created/tags 视类型而定）")
            else:
                if ttype == "memory":
                    for k in ("name", "description", "type"):
                        if not re.search(rf"^{k}\s*:", fm, re.M):
                            self.add("MEM_FM_MISSING", "error", rp, f"记忆 frontmatter 缺 {k}", "补三字段：name / description / type")
                    t = fm_scalar(fm, "type")
                    if t and t not in ("user", "feedback", "project", "reference"):
                        self.add("MEM_BAD_TYPE", "warning", rp, f"记忆 type={t} 不在 user/feedback/project/reference", "改成四类之一")
                else:
                    if not fm_scalar(fm, "title"):
                        self.add("FM_KEY_MISSING", "warning" if "00-收集" in parts else "info", rp, "frontmatter 缺 title", "补标题")
                    if is_original and not is_external:
                        if not fm_scalar(fm, "source"):
                            self.add("FM_KEY_MISSING", "warning", rp, "frontmatter 缺 source", "补原始链接")
                        if not fm_scalar(fm, "created") and not fm_scalar(fm, "date"):
                            self.add("FM_KEY_MISSING", "warning", rp, "frontmatter 缺 created/date", "补入库日期 YYYY-MM-DD")
                        tags = fm_list(fm, "tags")
                        if not tags:
                            self.add("TAG_MISSING", "warning", rp, "frontmatter 缺 tags", "按受控词表补标签")
                        for t in tags:
                            if t not in vocab:
                                self.add("TAG_UNKNOWN", "info", rp, f"标签「{t}」不在受控词表",
                                         "先查 `_meta/复刻指南.md` 第九节；真不够再加，并同步该表（或建 `_meta/audit-vocab.txt`）")
                for k in ("created", "published", "date", "updated"):
                    v = fm_scalar(fm, k)
                    if v and not DATE_RE.match(v):
                        self.add("FM_BAD_DATE", "warning", rp, f"{k}={v} 不是 YYYY-MM-DD", "统一成绝对日期")
            # typography
            clean = strip_code(body)
            if "『" in clean or "』" in clean:
                self.add("TYPO_CORNER", typo_sev, rp, "使用了禁用符号『』",
                         "原文剪藏保留原样；自制内容改用「」并列或改述" if is_original else "改用「」并列或改述（见排版标准）")
            if "（【" in clean or "【）" in clean:
                self.add("TYPO_NESTED", typo_sev, rp, "括号内嵌套【】",
                         "原文剪藏保留原样；自制内容拆开" if is_original else "拆开；括号内禁止出现【】")
            dash_lines = [ln for ln in clean.splitlines() if ln.count("——") > 1]
            if dash_lines:
                self.add("TYPO_DASH", "info", rp, f"{len(dash_lines)} 行出现多处 ——", "一行最多一个 ——")
            for ln in clean.splitlines():
                if re.match(r"^\s*\*\*(背景|观点|案例|AI 经验)\*\*[ \t　]+\S", ln):
                    self.add("TYPO_LABEL_SAME_LINE", typo_sev, rp, "标签与正文同行",
                             "原文剪藏保留原样；自制内容标签独占一行" if is_original else "标签独占一行，内容另起一行")
                    break
            if "10-画像" in parts or "20-输出" in parts:
                n = 0
                for ln in clean.splitlines():
                    s = ln.lstrip()
                    if not s or s.startswith(("**", "|", "#", ">", "-", "*")):
                        continue
                    if re.search(r"\*\*.+?\*\*", s):
                        n += 1
                if n:
                    self.add("TYPO_INLINE_BOLD", "info", rp,
                             f"{n} 行句中使用加粗（低优先级，全文排版时再统一处理）",
                             "句中强调改用【】；加粗只做行首标签")

    def check_memory(self):
        mdir = os.path.join(self.vault, "03-memory")
        if not os.path.isdir(mdir):
            return
        idx = os.path.join(mdir, "MEMORY.md")
        idx_txt = read_text(idx)
        idx_links = {link_target(m.group(1)) for m in MD_LINK_RE.finditer(idx_txt)}
        mems = {f[:-3] for f in os.listdir(mdir) if f.endswith(".md") and f != "MEMORY.md"}
        for m in sorted(mems - idx_links):
            self.add("MEM_NOT_INDEXED", "warning", f"03-memory/{m}.md", "记忆文件未登记到 MEMORY.md", "在索引补一行：- [[文件名]] — 一句话钩子")
        for l in sorted(idx_links - mems):
            self.add("MEM_INDEX_BROKEN", "warning", "03-memory/MEMORY.md", f"索引链接 [[{l}]] 没有对应文件", "补文件或删索引行")
        for f in sorted(os.listdir(mdir)):
            if not f.endswith(".md") or f == "00-索引.md":
                continue
            p = os.path.join(mdir, f)
            txt = read_text(p)
            for ln in strip_code(txt).splitlines():
                if any(w in ln for w in ("今天", "昨天", "刚刚", "上周", "最近")):
                    self.add("MEM_RELATIVE_TIME", "info", f"03-memory/{f}", f"相对时间：{ln.strip()[:80]}", "改成绝对日期（除非是引用内容）")
                    break

    def check_schema(self):
        schema = read_text(os.path.join(self.vault, "07_meta", "结构约定.md"))
        tdir = os.path.join(self.vault, "02-topics")
        if os.path.isdir(tdir):
            for name in sorted(os.listdir(tdir)):
                if os.path.isdir(os.path.join(tdir, name)) and name not in schema:
                    self.add("SCHEMA_TOPIC_UNREGISTERED", "warning", f"02-topics/{name}", "专题未在 _meta/结构约定.md 登记", "先改 schema，再改实践；把专题名和模板写进结构约定")
        # topic-like dirs outside topics/
        for root, dirs, files in os.walk(os.path.join(self.vault, "01-notes")):
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
            if "00-收集" in dirs and self.rel(root).split(os.sep)[0] != "02-topics":
                rp = self.rel(root)
                self.add("SCHEMA_LOCATION_DIVERGENCE", "warning", rp,
                         "这是一个专题形态的目录，但不在 02-topics/ 下",
                         "确认是历史位置还是误放；要么移到 02-topics/，要么在结构约定中登记为例外")

    def check_topics(self):
        tdir = os.path.join(self.vault, "02-topics")
        if not os.path.isdir(tdir):
            return
        self.included_topics = set()
        for name in sorted(os.listdir(tdir)):
            tp = os.path.join(tdir, name)
            if not os.path.isdir(tp):
                continue
            if self.topic_filter and name != self.topic_filter:
                continue
            if self.cutoff:
                latest = max((mtime(os.path.join(r, f)) for r, ds, fs in os.walk(tp) for f in fs), default=0)
                if latest < self.cutoff:
                    continue
            self.included_topics.add(name)
            self.check_topic(name)

    def run(self, skill_checks=None, skills_only=False):
        if not skills_only:
            self.audit_vault()
        for name, report in (skill_checks or {}).items():
            for issue in report["issues"]:
                severity = "warning" if issue["level"] == "warn" else issue["level"]
                self.add(name.upper(), severity, "", issue["msg"])
        return self.report(skill_checks, skills_only)

    def audit_vault(self):
        if not os.path.isdir(self.vault):
            self.add("VAULT_MISSING", "error", "", f"库根不存在：{self.vault}", "检查 --vault 路径")
            return
        self.detected = detect_profile(self.vault)
        if self.profile == "auto":
            self.profile = self.detected
        self.walk()
        if self.profile == "ink-legacy":
            self.check_top_level()
            self.check_topics()
            self.check_content()
            self.check_memory()
            self.check_schema()
        else:
            self.check_requirements()
        self.check_links()

    def report(self, skill_checks, skills_only):
        self.findings.sort(key=lambda x: (SEVERITY_ORDER[x["severity"]], x["code"], x["path"]))
        counts = Counter(f["severity"] for f in self.findings)
        code_counts = Counter(f["code"] for f in self.findings)
        return {
            "vault": None if skills_only else self.vault,
            "skill_checks": skill_checks or {},
            "generated_at": datetime.now().isoformat(timespec="seconds"),
            "scope": {"topic": self.topic_filter, "since_days": self.since_days,
                      "profile": None if skills_only else self.profile,
                      "detected_profile": self.detected},
            "summary": {
                "errors": counts.get("error", 0),
                "warnings": counts.get("warning", 0),
                "infos": counts.get("info", 0),
                "md_files": self.stats.get("md", 0),
                "all_files": self.stats.get("files", 0),
                "eagle_links": self.stats.get("eagle_links", 0),
                "topics": len(self.topic_objs),
            },
            "topics": self.topic_objs,
            "code_counts": dict(sorted(code_counts.items())),
            "findings": self.findings,
        }


def human_report(result):
    s = result["summary"]
    lines = []
    lines.append(f"# 知识库盘点 · {result['vault']}" if result["vault"] else "# 技能盘点")
    for name, data in result.get("skill_checks", {}).items():
        meta = data["meta"]
        numbers = ", ".join(f"{k}={v}" for k,v in meta.items() if isinstance(v,(str,int)))
        lines.append(f"- {name} · {numbers}")
    active = result["scope"].get("profile")
    scope = f"Markdown {s['md_files']} 篇 ｜ " if result["vault"] else ""
    if active == "ink-legacy":
        scope += f"专题 {s['topics']} 个 ｜ "
    lines.append(f"> {result['generated_at']} ｜ {scope}"
                 f"🔴 {s['errors']} ｜ 🟡 {s['warnings']} ｜ 🔵 {s['infos']}")
    detected = result["scope"].get("detected_profile")
    if active:
        lines.append(f"> 检查规则 · {LABELS.get(active, active)}")
        if active == "generic" and detected in ("ink-node", "ink-legacy"):
            lines.append(f"> 目录类似 {LABELS[detected]}，需要结构检查时加 `--profile {detected}`。")
    if result["scope"].get("topic"):
        lines.append(f"> 范围：专题 {result['scope']['topic']}")
    if result["scope"].get("since_days"):
        lines.append(f"> 范围：最近 {result['scope']['since_days']} 天改动的内容")
    lines.append("")

    if not result["vault"]:
        lines.append("仅检查技能，未扫描知识库。")
    elif active == "ink-legacy":
        lines.append("## 专题概览")
        lines.append("| 专题 | 模板 | 语料形态 | 收集稿 | 中枢 | 未登记 |")
        lines.append("| --- | --- | --- | --- | --- | --- |")
        for t in result["topics"]:
            unlisted = len(t.get("coverage", {}).get("unlisted", []))
            n_md = t["counts"].get("00-收集_md", t["counts"].get("00-收集", 0))
            lines.append(f"| {t['name']} | {t['type']} | {t.get('corpus_style') or '-'} | "
                         f"{n_md} | {t.get('hub') or '缺失'} | {unlisted} |")
        lines.append("")

    labels = {
        "REQUIRED_FILE_MISSING": "缺少必需文件", "REQUIRED_DIR_MISSING": "缺少必需目录",
        "UNREADABLE": "未能读取",        "SKILL_FORMAT": "技能入口格式", "SKILL_VERSIONS": "技能版本差异",
        "SKILL_TRIGGERS": "技能触发词重叠",
        "TOPIC_NO_HUB": "中枢缺失", "TOPIC_NO_INDEX": "只有 progress", "HUB_UNLISTED": "中枢未登记",
        "HUB_UNLISTED_EXTERNAL": "外部素材未登记", "HUB_LINK_BROKEN": "中枢断链",
        "HUB_GENERATED_BLOCK_UNBALANCED": "生成块标记不配对", "TRIPLET_MISSING": "三件套缺失",
        "LINK_BROKEN_CONTENT": "内容断链", "MEDIA_MISSING": "媒体缺失", "FM_MISSING": "缺 frontmatter",
        "FM_KEY_MISSING": "frontmatter 缺键", "FM_BAD_DATE": "日期格式", "TAG_MISSING": "缺标签",
        "TAG_UNKNOWN": "标签越界", "MEM_NOT_INDEXED": "记忆未索引", "MEM_INDEX_BROKEN": "记忆索引断链",
        "MEM_FM_MISSING": "记忆缺字段", "MEM_BAD_TYPE": "记忆 type 错", "MEM_RELATIVE_TIME": "记忆相对时间",
        "TYPO_CORNER": "禁用『』", "TYPO_NESTED": "括号嵌套", "TYPO_DASH": "多处——",
        "TYPO_LABEL_SAME_LINE": "标签同行", "TYPO_INLINE_BOLD": "句内加粗",
        "COLLECT_NOT_FLAT": "收集目录不扁平", "NAMING_OUTLIER": "命名不合流",
        "RAW_COVERAGE": "缺 raw", "COVERAGE_STALE": "覆盖度过期", "DUP_QUARANTINE": "去重隔离区",
        "EPISODE_GAP": "集号缺口", "EPISODE_DUPLICATE": "重复集号",
        "SCHEMA_TOPIC_UNREGISTERED": "schema 未登记", "SCHEMA_LOCATION_DIVERGENCE": "专题在 notes 下",
        "EMPTY_DIR": "空目录", "RULE_DOC_MISSING": "规则文件缺失", "PROJECT_CLAUDE_MISSING": "项目入口缺失", "CLAUDE_SYMLINK_BROKEN": "CLAUDE symlink 断",
        "PORTRAIT_MISSING": "画像缺失", "PORTRAIT_NO_MOVABLE_SKILLS": "画像缺 movable-skills",
        "PORTRAIT_NO_HONEST_BOUNDARY": "画像缺诚实边界", "PORTRAIT_NO_APPENDIX": "画像缺未证实清单",
        "RESEARCH_COVERAGE_GAP": "调研分片断档", "EXCEPTION_REGISTERED": "已登记例外",
        "UNEXPECTED_TOP_LEVEL": "顶层多余目录", "TOPIC_TYPE_UNKNOWN": "模板不明", "DS_STORE": ".DS_Store",
        "LINK_BROKEN_AUTHOR": "作者未解析链接", "VAULT_MISSING": "库根不存在",
    }
    order = ["error", "warning", "info"]
    titles = {"error": "🔴 必须处理", "warning": "🟡 建议处理", "info": "🔵 知悉即可"}
    for sev in order:
        group = [f for f in result["findings"] if f["severity"] == sev]
        if not group:
            continue
        lines.append(f"## {titles[sev]}（{len(group)}）")
        by_code = defaultdict(list)
        for f in group:
            by_code[f["code"]].append(f)
        for code, items in sorted(by_code.items(), key=lambda kv: (-len(kv[1]), kv[0])):
            lines.append(f"### {labels.get(code, code)} · {len(items)}")
            for it in items[:6]:
                loc = f"`{it['path']}` " if it["path"] else ""
                if "line" in it:
                    loc += f"第 {it['line']} 行 · "
                lines.append(f"- {loc}{it['detail']}")
                if it.get("suggestion"):
                    lines.append(f"  - 处理：{it['suggestion']}")
            if len(items) > 6:
                lines.append(f"- …另有 {len(items) - 6} 条同类（用 --json 看全部）")
        lines.append("")
    if not s["errors"] and not s["warnings"]:
        lines.append("所选范围内没有需要处理的错误或警告。")
    return "\n".join(lines)


def task_list(result):
    """Export every actionable finding, including items truncated by human_report."""
    def inline(value):
        text = " ".join(str(value or "").split())
        return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("[", r"\[").replace("]", r"\]")

    lines = ["# 盘点待办", ""]
    for level, title in [("error", "必须处理"), ("warning", "建议处理")]:
        group = [f for f in result["findings"] if f["severity"] == level]
        if not group:
            continue
        lines.extend([f"## {title}（{len(group)}）", ""])
        for f in group:
            path = inline(f.get("path")).replace("`", "&#96;")
            if "line" in f:
                path += f" 第 {f['line']} 行"
            item = "- [ ] " + " · ".join(filter(None, (f["code"], path, inline(f["detail"]))))
            if f.get("suggestion"):
                item += " → " + inline(f["suggestion"])
            lines.append(item)
        lines.append("")
    if len(lines) == 2:
        lines.append("没有需要处理的错误或警告。")
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    layout = ap.add_mutually_exclusive_group()
    layout.add_argument("--profile", choices=PROFILES, help="默认只查通用问题，auto 按目录特征选择规则")
    layout.add_argument("--rules", type=Path, help="自定义必需文件和目录的 JSON 规则")
    ap.add_argument("--include-skills", action="store_true", help="同时检查本机和项目常用技能目录")
    ap.add_argument("--vault", default=None)
    ap.add_argument("--topic", default=None, help="only audit one topic (plus global checks)")
    ap.add_argument("--since", default=None, help="e.g. 7d: only topics touched in the last N days")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    ap.add_argument("--tasks", action="store_true", help="输出含全部错误和警告的 Markdown 待办清单")
    ap.add_argument("--write-report", default=None, help="write JSON report to this path")
    ap.add_argument("--only", help="Comma-separated skill checks, no vault scan")
    ap.add_argument("--skills-dir", action="append", help="Skill parent directory, repeatable. Replaces default paths.")
    ap.add_argument("--skip-skills", action="store_true", help="Keep the original vault-only scope")
    args = ap.parse_args()
    if args.tasks and args.json:
        ap.error("Choose either --tasks or --json")
    if args.only is not None and (args.profile or args.rules or args.include_skills):
        ap.error("--only 只检查技能，不能指定库规则或 --include-skills")
    if args.topic and (args.rules or args.profile not in (None, "ink-legacy")):
        ap.error("--topic 仅适用于 ink-legacy 规则")
    if args.skip_skills and (args.only or args.skills_dir or args.include_skills):
        ap.error("--skip-skills cannot be combined with --only, --include-skills or --skills-dir")
    if args.only is not None and (args.topic or args.since):
        ap.error("--only cannot be combined with --topic or --since")
    names = list(skill_audit.CHECKS) if args.only is None else [x.strip() for x in args.only.split(",")]
    if any(x not in skill_audit.CHECKS for x in names):
        ap.error("Choose from " + ", ".join(skill_audit.CHECKS))

    since_days = None
    if args.since:
        m = re.match(r"^(\d+)d$", args.since.strip())
        if not m or len(m.group(1)) > 9:
            ap.error("--since expects Nd, e.g. 7d")
        since_days = int(m.group(1))
        if since_days < 1:
            ap.error("--since 需要正整数天数，例如 7d")

    skills_only = args.only is not None
    vault = (args.vault or ".") if skills_only else resolve_vault(args.vault)
    root = Path(vault).expanduser().absolute()
    try:
        rules = load_rules(args.rules) if args.rules else None
    except (OSError, ValueError) as exc:
        ap.error(f"无法读取自定义规则：{exc}")
    audit = Audit(str(root), args.topic, since_days, args.profile, rules)
    checks = {}
    if skills_only or args.skills_dir or args.include_skills:
        directories = [str(Path(p).expanduser().absolute()) for p in (args.skills_dir or [])]
        checks = skill_audit.run_checks(root, names, directories)
    result = audit.run(checks, skills_only)
    if args.write_report:
        try:
            with open(args.write_report, "x", encoding="utf-8") as f:
                json.dump(result, f, ensure_ascii=False, indent=2)
        except OSError as exc:
            ap.error(f"无法新建报告，请用未占用的路径：{exc}")
    if args.tasks:
        print(task_list(result), end="")
    elif args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(human_report(result))
    return 0 if result["summary"]["errors"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
