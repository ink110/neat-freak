"""Offline checks for skill entry points, independent installations and routing."""
from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import unicodedata

ALIASES = {"线框向导": "wireframe-wizard", "线框渲染": "wireframe-render"}
SKIP = {"md-common", "tome-src", "__MACOSX", "node_modules", "__pycache__"}
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
RUBY = r"""
items = JSON.parse(STDIN.read)
puts JSON.generate(items.map do |text|
  begin
    data = YAML.safe_load(text)
    data.is_a?(Hash) ? data : nil
  rescue StandardError
    nil
  end
end)
"""

@dataclass
class Entry:
    path: Path
    managed: bool
    name: str
    version: str
    description: str
    prompts: tuple
    lines: int

    @property
    def label(self):
        return str(self.path).replace(str(Path.home())+"/","~/",1)

def roots(root):
    for base in [Path.home(), Path(root)]:
        for parent in (".dsh", ".agents", ".codex", ".claude", ".opencode", ".openclaw"):
            folder = base/parent/"skills"
            yield folder, parent == ".dsh"
            if parent == ".codex":
                yield folder/".system",False

def discover(locations):
    """Scan registered entry directories only. Never descend into repositories."""
    seen, paths, missing, scanned = set(), [], [], []
    repeats = 0
    for folder, managed in locations:
        if not folder.is_dir():
            continue
        scanned.append(str(folder))
        for child in sorted(folder.iterdir()):
            if child.name.startswith(".") or child.name in SKIP or not child.is_dir():
                continue
            path = child/"SKILL.md"
            if not path.is_file():
                if managed:
                    missing.append(str(path))
                continue
            for f in [path]+sorted(child.glob("*/SKILL.md")):
                if f != path and (f.parent.name.startswith(".") or f.parent.name in SKIP):
                    continue
                try:
                    ident = f.resolve(strict=True)
                except (OSError,RuntimeError):
                    missing.append(str(f))
                    continue
                if ident in seen:
                    repeats += 1
                    continue
                seen.add(ident)
                paths.append((f,managed))
    return paths, missing, scanned, repeats

def split_header(text):
    lines = text.lstrip("\ufeff").splitlines()
    if not lines or lines[0].rstrip() != "---":
        raise ValueError("第一行缺 ---")
    end = next((i for i,s in enumerate(lines[1:],1) if s.rstrip()=="---"),None)
    if end is None:
        raise ValueError("文件头缺结束标记 ---")
    return "\n".join(lines[1:end]), "\n".join(lines[end+1:]).strip()

def parse_batch(headers):
    try:
        import yaml
    except ImportError:
        try:
            run = subprocess.run(["ruby","-ryaml","-rjson","-e",RUBY], input=json.dumps(headers),
                                 capture_output=True,text=True,check=True,timeout=10)
            result = json.loads(run.stdout)
            if len(result) == len(headers):
                return result,"Ruby YAML"
        except (OSError,subprocess.SubprocessError,ValueError):
            pass
        result = []
        for text in headers:
            fields = {}
            for m in re.finditer(r"^([a-zA-Z_-]+):[ \t]*(.*(?:\n[ \t]+[^\n]*)*)",text,re.M):
                value = m[2].strip()
                fields[m[1]] = re.sub(r"^[>|][-+]?\s+","",value).strip().strip("\"'")
            result.append(fields)
        return result,"basic"
    result = []
    for text in headers:
        try:
            data = yaml.safe_load(text)
            result.append(data if isinstance(data,dict) else None)
        except (yaml.YAMLError,ValueError,RecursionError):
            result.append(None)
    return result,"PyYAML"

def problem(level,msg):
    return {"level":level,"msg":msg}

def inspect_entries(inputs):
    errors, entries, staged = [], [], []
    for path,managed,text in inputs:
        try:
            header,body = split_header(text)
        except ValueError as exc:
            errors.append(problem("error" if managed else "warn",f"{path} · {exc}"))
            continue
        staged.append((path,managed,header,body))
    data,engine = parse_batch([s[2] for s in staged])
    if engine=="basic":
        errors.append(problem("warn","缺可用的 PyYAML 或 Ruby YAML，仅查基础字段，未验证完整 YAML 语法。"))
    for (path,managed,header,body),info in zip(staged,data):
        severity = "error" if managed else "warn"
        if info is None:
            errors.append(problem(severity,f"{path} · YAML 语法错误或文件头不是键值表"))
            continue
        for key in ("name","description","metadata","version","triggers"):
            if len(re.findall(r"^"+key+r"\s*:",header,re.M))>1:
                errors.append(problem(severity,f"{path} · 重复字段 {key}"))
        for key in ("name","description"):
            if not isinstance(info.get(key),str) or not info[key].strip():
                errors.append(problem(severity,f"{path} · {key} 缺失或非有效字符串"))
        name = info.get("name") if isinstance(info.get("name"),str) else ""
        desc = info.get("description") if isinstance(info.get("description"),str) else ""
        lines = len(body.splitlines())
        if not lines:
            errors.append(problem(severity,f"{path} · 正文为空"))
        if name and managed and (not SLUG.fullmatch(name) or len(name)>64):
            errors.append(problem(severity,f"{path} · 名称须为 1–64 位小写英文、数字和单连字符"))
        if name and path.parent.name != name:
            errors.append(problem("warn",f"{path} · 目录名和声明名 {name} 不同，按声明名调用，跨产品需复核"))
        if lines>150:
            errors.append(problem("warn",f"{path} · 正文 {lines} 行，超过 150 行"))
        if managed and len(desc)>1024:
            errors.append(problem("warn",f"{path} · 描述超过 1024 字符"))
        metadata = info.get("metadata",{})
        if not isinstance(metadata,dict):
            errors.append(problem(severity,f"{path} · metadata 应为键值表"))
            metadata={}
        prompts=[]
        for source in (info,metadata):
            for key in ("triggers","trigger_phrases","trigger","触发词"):
                raw=source.get(key,[])
                if isinstance(raw,str):
                    raw=[raw]
                if isinstance(raw,list):
                    prompts.extend(x for x in raw if isinstance(x,str))
        version = info.get("version") or metadata.get("version") or "未标版"
        if name.strip():
            entries.append(Entry(path,managed,name.strip(),str(version),desc.strip(),tuple(prompts),lines))
    return entries, errors, engine

def fingerprint(path):
    # Compare code and public skill resources only. Never read credentials,
    # caches, local run logs, generated output, or the user's configuration.
    base = path.parent
    digest = sha256()
    files = [path]
    for folder in ("scripts","references","assets","templates","scenarios","intake","lib","bin","agents"):
        sub = base/folder
        if sub.is_symlink() or not sub.is_dir():
            continue
        for parent,dirs,names in os.walk(sub):
            dirs[:] = [x for x in dirs if x not in SKIP and not x.startswith(".")]
            for name in names:
                file = Path(parent)/name
                if file.is_symlink() or not file.is_file() or name.startswith(".") or "config" in name.lower():
                    continue
                if file.suffix.lower() in (".py",".js",".mjs",".sh",".cjs",".md",".swift",".html",".css",".ts",".yaml",".svg"):
                    files.append(file)
    for file in sorted(files):
        digest.update(str(file.relative_to(base)).encode()+b"\0")
        with file.open("rb") as f:
            for chunk in iter(lambda:f.read(65536),b""):
                digest.update(chunk)
        digest.update(b"\0")
    return digest.hexdigest()

def versions(entries,hash_fn=fingerprint):
    groups,issues,conflicts = defaultdict(list),[],[]
    for e in entries:
        groups[ALIASES.get(e.name,e.name).casefold()].append(e)
    checked = 0
    for key,items in sorted(groups.items()):
        if len(items)<2:
            continue
        checked+=1
        try:
            values = [(e,hash_fn(e.path)) for e in items]
        except OSError as exc:
            issues.append(problem("warn",f"{key} · 比较未完成 {exc}"))
            continue
        if len({(e.version,h) for e,h in values})==1:
            continue
        detail = [f"{e.label} [{e.version} / {h[:8]}]" for e,h in values]
        conflicts.append(key)
        issues.append(problem("warn",f"{key} · 独立安装版本或内容不同，"+"，".join(detail)))
    return issues,{"groups":checked,"conflicts":len(conflicts),"names":conflicts}

def normalize(value):
    value=unicodedata.normalize("NFKC",value).casefold()
    return re.sub(r"[\W_]+","",value)

def phrases(e):
    """Only explicit examples and lists. No fuzzy matching on generic nouns."""
    samples=list(e.prompts)
    text=e.description
    for chunk in re.split(r"[。；;\n]",text):
        for match in re.finditer(r'「([^」]+)」|“([^”]+)”|"([^"]+)"',chunk):
            prefix=chunk[:match.start()]
            if re.search(r"不要|不触发|不用于|不用|排除|避免|不适用|没有明确|未明确|do not|not for|exclude",prefix,re.I):
                continue
            if re.search(r"当用户|用户说|说|触发|示例|trigger|when|example",chunk,re.I) or re.search(r"trigger on:",text,re.I):
                samples.append(next(x for x in match.groups() if x))
        found = re.search(r"(?:触发词|触发短语|trigger phrases?|triggers?)\s*[:：]\s*(.+)",chunk,re.I)
        if found and not re.search(r'[「“"]',found[1]) and not re.search(r"不|排除|exclude",chunk[:found.start()]):
            samples.append(found[1])
    out={}
    for phrase in samples:
        for term in re.split(r"[,，、;；\n|]|\s+/\s+",phrase):
            term = term.strip(" \t'\"「」“”")
            key=normalize(term)
            if 2<=len(key)<=64:
                out[key]=term
    if text:
        out["="+normalize(text)]="完整描述相同"
    return out

def triggers(entries):
    index, collisions,issues=defaultdict(list),defaultdict(list),[]
    for entry in entries:
        for key,phrase in phrases(entry).items():
            index[key].append((entry,phrase))
    for key,items in index.items():
        names={e.name for e,_ in items}
        if len(names)<2:
            continue  # repeated installations of the same ID belong to versions
        signature=tuple(sorted({e.label for e,_ in items}))
        collisions[signature].append(items[0][1])
    for paths,evidence in sorted(collisions.items()):
        words="、".join(sorted(evidence)[:6])
        issues.append(problem("warn",f"疑似触发冲突「{words}」 · "+" ↔ ".join(paths)))
    return issues,{"groups":len(collisions),"phrases":sum(map(len,collisions.values()))}

@lru_cache(maxsize=4)
def snapshot(root, directories=()):
    locations = [(Path(p), True) for p in directories] if directories else roots(root)
    paths,missing,scanned,repeats=discover(locations)
    inputs,issues=[],[]
    if not paths:
        issues.append(problem("warn","没有找到技能入口。可用 --skills-dir 指定技能父目录。"))
    for directory in directories:
        if not Path(directory).is_dir():
            issues.append(problem("error",f"技能目录不存在 {directory}"))
    for file in missing:
        issues.append(problem("error",f"技能入口不存在或链接失效 {file}"))
    for path,managed in paths:
        try:
            inputs.append((path,managed,path.read_text(encoding="utf-8")))
        except (OSError,UnicodeError) as exc:
            issues.append(problem("error" if managed else "warn",f"{path} · 无法读取 {exc}"))
    entries,problems,engine=inspect_entries(inputs)
    meta={"entries":len(paths),"managed":sum(x[1] for x in paths),"same_source":repeats,"yaml":engine,
          "roots":scanned,"lengths":{e.name:e.lines for e in entries if e.managed}}
    return entries,issues+problems,meta


CHECKS = ("skill_format", "skill_versions", "skill_triggers")

def run_checks(root, names=CHECKS, directories=()):
    entries, diagnostics, meta = snapshot(str(root), tuple(directories))
    checks = {}
    for name in names:
        if name == "skill_format":
            issues, details = list(diagnostics), meta
        else:
            issues, details = (versions if name == "skill_versions" else triggers)(entries)
            if not entries or len(entries) != meta["entries"] or meta["yaml"] == "basic":
                issues.append(problem("warn","技能分析范围受限，请同时查看 skill_format。"))
        checks[name] = {"issues": issues, "meta": details}
    return checks
