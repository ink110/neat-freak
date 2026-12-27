"""Optional local reference checks on an inventory. No discovery or writes.

Mentions are hints, never proof of dependency or its absence. Only listed,
unchanged, single-link UTF-8 text files are opened. No archive traversal,
execution, remote lookup, Obsidian alias expansion or dynamic path resolution.
"""

from collections import Counter, defaultdict
from contextlib import contextmanager
import hashlib
from html import unescape
import os
from pathlib import Path
import re
import stat
from urllib.parse import unquote

if __package__:
    from .file_inventory import key, meta_dir, protected, stamp
else:
    from file_inventory import key, meta_dir, protected, stamp


MARKDOWN = {".md", ".markdown", ".mdx"}
TEXT = MARKDOWN | {".html", ".htm", ".txt", ".canvas"}
MAX_FILE = 4 * 1024**2
MAX_TOTAL = 256 * 1024**2
MAX_MENTIONS = 10000
MAX_INTERNAL = 500  # Reserve space for inbound and absolute links.
MAX_LINK_CHARS = 4096
MAX_PATHS_PER_FILE = 10000
MAX_PATHS = 250000
MIN_BODY = 300
GENERIC = {
    "readme",
    "index",
    "main",
    "config",
    "app",
    "license",
    "package",
    "setup",
    "skill",
    "agents",
    "claude",
    "requirements",
    "default",
    "untitled",
    "未命名",
}
PRIVATE = re.compile(
    r"会话|聊天记录|微信收发|密钥|密码|令牌|凭据|私钥|记忆|助记词|恢复码|"
    r"(?:^|[^a-z])(?:memory|sessions?|chats?|history|credentials?|secrets?|"
    r"keychains?|passwords?|tokens?|cookies?|(?:api|private)[ _-]?keys?|"
    r"passphrases?|wallets?|auth|recovery[ _-]?codes?)(?:[^a-z]|$)"
)
END = re.compile(r"[^\s/](?![\w-])")
# Recognize local Markdown, wiki, HTML and Canvas links and bare path tokens.
# Delimiters bound each alternative. No regex is built from a path.
LINK = re.compile(
    r"""\[\[(?P<wiki>[^\[\]|\r\n]+)(?=[\]|])"""
    r"""|\]\(\s*<(?P<angle>[^<>\r\n]+)>"""
    r"""|\]\((?P<md>[^()\[\]\r\n]*(?:\([^()\[\]\r\n]*\)[^()\[\]\r\n]*){0,3})\)"""
    r"""|(?:\b(?:src|href)\s*=|["']file["']\s*:)\s*["'](?P<attr>[^"'\r\n]+)["']"""
    r"""|(?P<plain>[^\s<>"'\x60\[\](){}|]+)""",
    re.IGNORECASE,
)
SCHEME = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.\-]*:")


def _local_links(line, base):
    """Resolve literal paths lexically. Never stat a destination or resolve a symlink."""
    for match in LINK.finditer(line):
        if match.end() - match.start() > MAX_LINK_CHARS:
            continue
        name = match[match.lastgroup].strip()
        if match.lastgroup == "plain":
            if "/" not in name and "%2f" not in name.lower():
                continue
            name = name.rstrip(".,;，。；")
        if match.lastgroup == "md":
            name = re.sub(r"""(?<=\s)["'][^"']*["']$""", "", name).rstrip()
        name = unquote(name.partition("#")[0].partition("?")[0])
        if name.lower().startswith("file:///"):
            name = name[7:]
        if not name or "\x00" in name or name.startswith("//") or SCHEME.match(name):
            continue
        kind = "absolute" if name.startswith("/") else "relative"
        resolved = os.path.normpath(os.path.join(base, name))
        yield key(resolved), kind, match.lastgroup == "wiki"


def _allowed(path):
    return (
        path.is_absolute()
        and path.anchor == "/"
        and ".." not in path.parts
        and not any(
            name.startswith(".")
            or PRIVATE.search(name.casefold())
            or protected(Path(name))
            or meta_dir(Path(name))
            for name in path.parts[1:]
        )
    )


@contextmanager
def _parent(path):
    """Use directory descriptors so even a replaced parent cannot redirect a read."""
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open("/", flags)
    try:
        for part in path.parts[1:-1]:
            child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def _read(path, row):
    with _parent(path) as parent:
        before = os.stat(path.name, dir_fd=parent, follow_symlinks=False)
        expected = stamp(before)
        if (
            not stat.S_ISREG(before.st_mode)
            or before.st_nlink != 1
            or before.st_size != row["size"]
            or before.st_mtime != row.get("mtime")
            or getattr(before, "st_flags", 0) & 0x40000000
            or ("stamp" in row and row["stamp"] not in (expected, list(expected)))
        ):
            raise OSError("changed or unavailable")
        fd = os.open(
            path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent
        )
        with os.fdopen(fd, "rb") as stream:
            if stamp(os.fstat(fd)) != expected:
                raise OSError("changed before read")
            data = stream.read(before.st_size + 1)
            if len(data) != before.st_size or stamp(os.fstat(fd)) != expected:
                raise OSError("changed during read")
    with _parent(path) as parent:
        if stamp(os.stat(path.name, dir_fd=parent, follow_symlinks=False)) != expected:
            raise OSError("replaced during read")
    return data


class _Targets:
    """Index literal suffixes instead of constructing a regex from user paths."""

    def __init__(self, files, targets):
        self.paths = defaultdict(list)
        self.lengths = defaultdict(set)
        requested = set(targets)
        valid = {p for p in requested if _allowed(Path(p))}
        self.ignored = len(requested) - len(valid)
        self.directories = valid.difference(files)
        self.remaining = MAX_PATHS
        self.paths_truncated = False
        self.members = {}
        if self.directories:
            for p, row in files.items():
                if row.get("metadata_only", True):
                    continue
                normalized = key(p)
                # Case-folding/Unicode collisions are not proof of identity.
                self.members[normalized] = p if normalized not in self.members else None
        names = (
            Counter(key(os.path.basename(p)) for p in set(files) | valid)
            if valid
            else {}
        )
        for target in sorted(valid):
            path = Path(target)
            self.paths[key(target)].append(target)
            if path.suffix and key(path.stem) not in GENERIC:
                self.paths[key(path.name)].append(target)
        self.ambiguous = {
            k for k in self.paths if names.get(k, 0) > 1 or len(self.paths[k]) > 1
        }
        self.width = min([6] + [len(k) for k in self.paths])
        for name in self.paths:
            self.lengths[name[-self.width :]].add(len(name))
        self.lengths = {k: sorted(v, reverse=True) for k, v in self.lengths.items()}

    def _dependencies(self, line, base):
        for dest, kind, wiki in _local_links(line, base):
            if not self.remaining or not self.file_remaining:
                self.paths_truncated = True
                return
            self.remaining -= 1
            self.file_remaining -= 1
            if wiki and dest not in self.members and dest not in self.paths:
                dest += ".md"
            for target in self.paths.get(dest, ()):
                yield (
                    target,
                    kind if dest not in self.ambiguous else "ambiguous",
                    target,
                )
            member = self.members.get(dest)
            if member:
                for slash in re.finditer("/", dest):
                    for folder in self.paths.get(dest[: slash.start()], ()):
                        if folder in self.directories and _allowed(Path(member)):
                            yield folder, kind, member

    def find(self, text, source):
        base = os.path.dirname(source)
        self.file_remaining = MAX_PATHS_PER_FILE
        for number, raw in enumerate(text.splitlines(), 1):
            raw = unescape(raw)
            if any(mark in raw for mark in ("/", "]]", "](", "=", "%", 'file"')):
                if self.remaining and self.file_remaining:
                    for target, kind, member in self._dependencies(raw, base):
                        yield target, number, kind, member
                else:
                    self.paths_truncated = True
            line = key(unquote(raw))
            for end in END.finditer(line):
                j = end.end()
                if j < self.width or (
                    line[j : j + 1] == "." and line[j + 1 : j + 2].isalnum()
                ):
                    continue
                for length in self.lengths.get(line[j - self.width : j], ()):
                    i = j - length
                    if i < 0 or (i and (line[i - 1].isalnum() or line[i - 1] in "_.-")):
                        continue
                    candidate = line[i:j]
                    if candidate not in self.paths:
                        continue
                    absolute = candidate.startswith("/")
                    if (
                        i
                        and line[i - 1] == "/"
                        and not (absolute and line.startswith("file://", i - 7))
                    ):
                        # A published manuscript may show a shortened local source
                        # path in code spans. Flag as a name hint, not a resolved link.
                        start = line.rfind(chr(96), 0, i)
                        prefix = line[start + 1 : i]
                        if (
                            absolute
                            or start < 0
                            or "://" in prefix
                            or prefix.startswith(("/", "//"))
                            or not line[j:].startswith(chr(96))
                        ):
                            continue
                    kind = "absolute" if absolute else "filename"
                    if candidate in self.ambiguous:
                        kind = "ambiguous"
                    for target in self.paths[candidate]:
                        if target in self.directories and line[j : j + 1] == "/":
                            continue  # Only report descendants verified against the inventory.
                        yield target, number, kind, target
                    break  # Prefer the longest literal, especially an absolute path.


def _body_hash(text):
    """Only discard bounded YAML headers and known acquisition metadata."""
    lines = text.splitlines()
    if lines and lines[0].strip() == "---":
        closing = next(
            (
                i
                for i in range(1, min(len(lines), 257))
                if lines[i].strip() in {"---", "..."}
            ),
            None,
        )
        if closing is None:
            return None
        lines = lines[closing + 1 :]
    body = []
    for i, line in enumerate(lines):
        if i < 5 and re.match(r"^> (?:原文|专辑)：\[[^\]]+\]\(https?://", line):
            continue
        if re.fullmatch(r"\[Eagle\]\(eagle://item/[a-zA-Z0-9_-]+\)", line):
            continue
        body.append(line)
    normalized = "\n".join(body).strip()
    for i, _ in enumerate(re.finditer(r"\S", normalized), 1):
        if i == MIN_BODY:
            return hashlib.sha256(normalized.encode()).digest()
    return None


def scan_context(files, targets, *, near=False):
    """Scan the supplied mapping only. No target or discovered link is opened.

    Counts include all supplied rows. The optional stamp field from the
    inventory strengthens pre-read identity checks beyond size and mtime.
    Pass only known targets. Paths absent from files represent directories.
    Directory hits expose scope relative to the tree and the matched member.
    Similar groups contain one representative per distinct byte sequence.
    """
    lookup = _Targets(files, targets)
    reasons = Counter()
    hits = {}
    bodies = defaultdict(dict)
    budget = MAX_TOTAL
    scanned = 0
    truncated = False
    internal = 0
    internal_truncated = False
    supported = (
        hasattr(os, "O_NOFOLLOW")
        and hasattr(os, "O_DIRECTORY")
        and os.open in os.supports_dir_fd
        and os.stat in os.supports_dir_fd
        and os.stat in os.supports_follow_symlinks
    )
    for source, row in sorted(files.items()):
        path = Path(source)
        suffix = path.suffix.casefold()
        if suffix not in TEXT or not (lookup.paths or (near and suffix in MARKDOWN)):
            reasons["out_of_scope"] += 1
            continue
        if truncated and not (near and suffix in MARKDOWN):
            reasons["mentions_limit"] += 1
            continue
        if (
            row.get("metadata_only", True)
            or row.get("nlink") != 1
            or not _allowed(path)
        ):
            reasons["protected"] += 1
            continue
        if not supported:
            reasons["unsupported_platform"] += 1
            continue
        size = row.get("size")
        if not isinstance(size, int) or size < 0 or size > MAX_FILE or size > budget:
            reasons["size_or_budget"] += 1
            continue
        budget -= size
        try:
            data = _read(path, row)
        except (OSError, ValueError):
            reasons["changed_or_unavailable"] += 1
            continue
        try:
            text = data.decode("utf-8-sig")
            if "\x00" in text:
                raise ValueError("binary")
        except ValueError:
            reasons["not_utf8_text"] += 1
            continue
        scanned += 1
        if near and suffix in MARKDOWN:
            body = _body_hash(text)
            if body is not None:
                bodies[body].setdefault(hashlib.sha256(data).digest(), source)
        if lookup.paths and not truncated:
            for target, number, kind, member in lookup.find(text, source):
                if source == member:
                    continue
                k = (target, source, number, member)
                folder = target in lookup.directories
                inside = folder and source.startswith(target.rstrip("/") + "/")
                low_risk = inside and kind == "relative"
                if low_risk and k not in hits and internal >= MAX_INTERNAL:
                    internal_truncated = True
                    continue
                if k not in hits and len(hits) >= MAX_MENTIONS:
                    truncated = True
                    break
                if k in hits:
                    if kind == "absolute":
                        hits[k]["kind"] = kind
                    continue
                hit = {"target": target, "source": source, "line": number, "kind": kind}
                if folder:
                    hit.update(
                        target_type="directory",
                        member=member,
                        scope="internal" if inside else "external",
                    )
                    internal += int(low_risk)
                hits[k] = hit

    return {
        "mentions": list(hits.values()),
        "similar": [
            {"paths": list(group.values()), "kind": "same_body", "review_only": True}
            for group in bodies.values()
            if len(group) > 1
        ],
        "skipped": sum(reasons.values()),
        "scanned": scanned,
        "skip_reasons": dict(reasons),
        "mentions_truncated": truncated or internal_truncated or lookup.paths_truncated,
        "paths_truncated": lookup.paths_truncated,
        "internal_truncated": internal_truncated,
        "ignored_targets": lookup.ignored,
        "limits": {
            "file_bytes": MAX_FILE,
            "total_bytes": MAX_TOTAL,
            "mentions": MAX_MENTIONS,
            "body_chars": MIN_BODY,
            "internal_relative": MAX_INTERNAL,
            "link_chars": MAX_LINK_CHARS,
            "paths_per_file": MAX_PATHS_PER_FILE,
            "paths": MAX_PATHS,
        },
    }
