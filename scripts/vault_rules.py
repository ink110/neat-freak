"""Small, offline vault profiles and local Markdown link helpers."""
from __future__ import annotations

import json
import re
from pathlib import Path, PurePosixPath, PureWindowsPath
from urllib.parse import unquote

NODE_DIRS = ("raw", "wiki", "claims", "maps", "styles", "writing", "visuals", "system")
NODE_FILES = ("AGENTS.md", "index.md", "log.md")
PROFILES = ("generic", "auto", "ink-node", "ink-legacy")
LABELS = {"generic": "通用", "ink-node": "Ink Node", "ink-legacy": "Ink 旧版", "custom": "自定义"}


def detect_profile(root):
    """A suggestion only, unless the user explicitly selected auto."""
    root = Path(root)
    node = (all((root / name).is_dir() for name in ("raw", "wiki", "maps", "system"))
            and sum((root / name).is_file() for name in NODE_FILES) >= 2)
    legacy = all((root / name).is_dir() for name in ("02-topics", "03-memory", "07_meta"))
    if node == legacy:
        return "generic"
    return "ink-node" if node else "ink-legacy"


def load_rules(path):
    data = json.loads(Path(path).expanduser().read_text(encoding="utf-8-sig"))
    keys = {"required_dirs", "required_files"}
    if not isinstance(data, dict) or not data or set(data) - keys:
        raise ValueError("规则仅支持 required_dirs 和 required_files")
    result = {}
    for key in sorted(keys):
        entries = data.get(key, [])
        if not isinstance(entries, list):
            raise ValueError(f"{key} 应是路径数组")
        result[key] = []
        for item in entries:
            if (not isinstance(item, str) or not item.strip() or "\\" in item or "\x00" in item
                    or PureWindowsPath(item).drive or PurePosixPath(item).is_absolute()
                    or not PurePosixPath(item).parts or ".." in PurePosixPath(item).parts):
                raise ValueError(f"{key} 只能使用库内相对路径，子目录用 / 分隔")
            normalized = str(PurePosixPath(item))
            if normalized not in result[key]:
                result[key].append(normalized)
    if set(result["required_dirs"]) & set(result["required_files"]):
        raise ValueError("同一路径不能同时指定为文件与目录")
    return result


def mask_examples(text):
    """Keep line breaks and character positions so findings point to source lines."""
    def mask(match):
        return re.sub(r"[^\n]", " ", match.group())

    text = re.sub(r"^ {0,3}(`{3,}|~{3,})[^\n]*\n.*?(?:^ {0,3}\1[~`]*[ \t]*$|\Z)",
                  mask, text, flags=re.M | re.S)
    return re.sub(r"<!--.*?-->|(?<!`)(`+)(?!`)[^\n]*?\1(?!`)", mask, text, flags=re.S)


# A balanced destination may contain nested parentheses and escaped punctuation.
# Limit the label to one line. Exclude wiki syntax and escaped examples.
OPEN_LINK = re.compile(r"(?<![\\!])(!?)\[(?!\[)(?:\\.|[^\[\]\\\n])*\]\([ \t]*")
END_LINK = re.compile(r'''(?:[ \t]+(?:"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|\([^()\n]*\)))?[ \t]*\)''')


def markdown_links(line):
    """Yield (is_embed, destination) for inline Markdown links and images."""
    for match in OPEN_LINK.finditer(line):
        start = match.end()
        if line.startswith("<", start):
            end = line.find(">", start + 1)
            if end == -1 or not END_LINK.match(line, end + 1):
                continue
            target = line[start + 1:end]
        else:
            end = start
            depth = 0
            while end < len(line):
                char = line[end]
                if char == "\\":
                    end += 2
                    continue
                if char == "(":
                    depth += 1
                elif char == ")":
                    if depth == 0:
                        break
                    depth -= 1
                elif char in " \t":
                    # Check a whole whitespace run once, including in pasted paths.
                    if depth == 0 and END_LINK.match(line, end):
                        break
                    while end < len(line) and line[end] in " \t":
                        end += 1
                    continue
                end += 1
            if depth or not END_LINK.match(line, end):
                continue
            target = line[start:end]
        yield bool(match.group(1)), re.sub(r"\\([()\[\] #])", r"\1", target.strip())


def local_target(value):
    """Drop URL query/fragment before decoding literal %23, %3F and spaces."""
    if re.match(r"^(?:[a-zA-Z][a-zA-Z0-9+.\-]*:|//)", value):
        return ""
    return unquote(re.split(r"[?#]", value, maxsplit=1)[0])
