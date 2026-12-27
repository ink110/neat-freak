"""Local inventory. No writes. File equality means content only."""

import hashlib
import os
import stat
import sys
import time
import unicodedata
from collections import defaultdict
from pathlib import Path

IGNORE = {
    ".ssh",
    ".aws",
    ".gnupg",
    ".config",
    ".claude",
    ".codex",
    ".obsidian",
    ".env",
    ".local",
    ".trash",
    "library",
    "keychains",
    "03-memory",
    "login data",
    "cookies",
    ".kube",
    "credentials",
    ".docker",
    ".npmrc",
    "tokens",
    "secrets",
    ".netrc",
    ".azure",
    ".gcloud",
    ".password-store",
    ".pki",
    ".git-credentials",
    "sessions",
    "history",
    "browser_data",
    "system volume information",
}
META = {
    ".git",
    ".svn",
    ".hg",
    ".npm-cache",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    ".pytest_cache",
    ".next",
    ".turbo",
    ".gradle",
    ".build",
    ".cache",
}
PACKAGES = (
    ".app",
    ".photoslibrary",
    ".sparsebundle",
    ".framework",
    ".bundle",
    ".keychain-db",
)
MARKERS = {
    ".git",
    "package.json",
    "pyproject.toml",
    "Cargo.toml",
    "go.mod",
    "SKILL.md",
    "index.html",
    "Package.swift",
    "build-profile.json5",
    "requirements.txt",
    "pom.xml",
    "Dockerfile",
    "project.godot",
    "CLAUDE.md",
    "AGENTS.md",
    ".obsidian",
}
PRIVATE = (
    ".pem",
    ".key",
    ".p12",
    ".pfx",
    ".sqlite",
    ".sqlite3",
    ".db",
    ".keychain",
    ".kdbx",
    ".icloud",
)


def absolute(name):
    p = Path(os.path.abspath(os.path.expanduser(str(name))))
    # These system aliases are present in paths produced by tempfile on macOS.
    if sys.platform == "darwin" and p.parts[1:2] in [("tmp",), ("var",)]:
        alias = Path("/") / p.parts[1]
        if alias.is_symlink() and os.readlink(alias) in {
            "private/" + alias.name,
            "/private/" + alias.name,
        }:
            return Path("/private").joinpath(*p.parts[1:])
    return p


def key(path):
    return unicodedata.normalize("NFC", str(path)).casefold()


def meta_dir(p):
    return p.name.casefold() in META or p.name.casefold().endswith(PACKAGES)


def safe_parents(p, blocked=()):
    for part in reversed(p.parents):
        if (
            key(part) in blocked
            or protected(part)
            or stat.S_ISLNK(part.lstat().st_mode)
        ):
            return False
    return True


def protected(p):
    n = p.name.casefold()
    return (
        n in IGNORE
        or n.startswith(
            (
                ".env.",
                "id_rsa",
                "id_ed25519",
                "credentials.",
                "secrets.",
                "token.",
                "password.",
                "cookies.",
            )
        )
        or any(token in n for token in ("密钥", "密码索引", "passwords", "bookmarks_"))
        or n.endswith(("-profile",) + PRIVATE)
        or n in ("browser-profile", "user data")
    )


def stamp(s):
    return (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns, s.st_nlink)


def digest(f):
    h = hashlib.sha256()
    for block in iter(lambda: f.read(1024 * 1024), b""):
        h.update(block)
    return h.hexdigest()


def read_hash(p, expected):
    if not safe_parents(p):
        raise OSError("ancestor changed before hashing")
    fd = os.open(
        p, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    )
    with os.fdopen(fd, "rb") as f:
        s = os.fstat(fd)
        if not stat.S_ISREG(s.st_mode) or stamp(s) != expected:
            raise OSError("changed before hashing")
        value = digest(f)
        if stamp(os.fstat(fd)) != expected or stamp(p.lstat()) != expected:
            raise OSError("changed during hashing")
        return value


def inspect(roots, exclude=(), *, archives=False, zip_dirs=None):
    started = time.time()
    blocked = {key(absolute(p)) for p in exclude}
    roots = sorted(set(map(absolute, roots)), key=lambda p: (len(p.parts), str(p)))
    if not roots or any(p.parent == p for p in roots):
        raise ValueError("请指定具体文件或文件夹，不能选择文件系统根目录")
    seen = set()
    visited_dirs = set()
    files, folders, links, skipped, errors, aliases = {}, {}, {}, {}, {}, {}
    hashes = {}
    eligible = {}
    by_size = defaultdict(list)
    inodes = {}

    def error(p, e):
        errors[str(p)] = str(e)

    def visit(p, metadata=False, dev=None):
        k = str(p)
        if k in seen:
            return
        seen.add(k)
        try:
            s = p.lstat()
            if key(p) in blocked:
                skipped[k] = "excluded"
            elif stat.S_ISLNK(s.st_mode):
                if not metadata:
                    links[k] = os.readlink(p)
            elif protected(p):
                skipped[k] = "protected"
            elif getattr(s, "st_flags", 0) & 0x40000000 and sys.platform == "darwin":
                skipped[k] = "cloud-only"
            elif dev is not None and s.st_dev != dev:
                skipped[k] = "mount"
            elif stat.S_ISDIR(s.st_mode):
                identity = (s.st_dev, s.st_ino)
                if identity in visited_dirs:
                    skipped[k] = "directory already visited"
                    return
                visited_dirs.add(identity)
                meta = metadata or meta_dir(p)
                names = sorted(os.listdir(p))
                if not metadata:
                    folders[k] = {
                        "markers": sorted(MARKERS.intersection(names))
                        if not meta
                        else [],
                        "metadata_only": meta,
                        "mtime": s.st_mtime,
                    }
                for name in names:
                    visit(p / name, meta, s.st_dev)
            elif stat.S_ISREG(s.st_mode):
                identity = (s.st_dev, s.st_ino)
                if identity in inodes:
                    aliases[k] = inodes[identity]
                    return
                inodes[identity] = k
                meta = (
                    metadata
                    or p.name.startswith(".")
                    or p.name.casefold().endswith(PACKAGES)
                )
                files[k] = {
                    "size": s.st_size,
                    "allocated": getattr(s, "st_blocks", 0) * 512,
                    "mtime": s.st_mtime,
                    "stamp": stamp(s),
                    "metadata_only": meta,
                    "nlink": s.st_nlink,
                }
                if not meta and s.st_size:
                    eligible[k] = stamp(s)
                    by_size[s.st_size].append(k)
            else:
                skipped[k] = "special"
        except OSError as e:
            error(p, e)

    for root in roots:
        try:
            parents = list(root.parents)
            if not safe_parents(root, blocked):
                skipped[str(root)] = "excluded, protected or linked ancestor"
                continue
            visit(root, any(meta_dir(p) for p in parents))
        except OSError as e:
            error(root, e)

    def hashed(k):
        if k not in hashes and k not in errors:
            try:
                hashes[k] = read_hash(Path(k), eligible[k])
            except OSError as e:
                error(k, e)
        return hashes.get(k)

    groups = defaultdict(list)
    for bucket in by_size.values():
        if len(bucket) > 1:
            for k in bucket:
                d = hashed(k)
                if d:
                    groups[d].append(k)
    packed = []
    if archives:
        packed = compare_archives(eligible, hashed, error, zip_dirs or {})
    duplicates = []
    for d, group in groups.items():
        if len(group) < 2:
            continue
        valid = []
        for k in group:
            try:
                if stamp(Path(k).lstat()) != eligible[k]:
                    raise OSError("changed after hashing")
                valid.append(k)
            except OSError as e:
                error(k, e)
        if len(valid) > 1:
            n = files[valid[0]]["size"]
            duplicates.append(
                {
                    "sha256": d,
                    "size": n,
                    "extra_bytes": n * (len(valid) - 1),
                    "paths": valid,
                    "shared": any(files[k]["nlink"] > 1 for k in valid),
                }
            )
    duplicates.sort(key=lambda row: -row["extra_bytes"])
    return {
        "roots": list(map(str, roots)),
        "started": started,
        "files": files,
        "folders": folders,
        "links": links,
        "hardlinks": aliases,
        "skipped": skipped,
        "errors": errors,
        "duplicates": duplicates,
        "archives": packed,
        "hashed": len(hashes),
        "elapsed": round(time.time() - started, 2),
    }


def member_name(m):
    name = m.filename
    if not m.flag_bits & 2048:
        try:
            name = name.encode("cp437").decode("utf-8")
        except UnicodeError:
            pass
    return name


def compare_archives(eligible, hashed, error, zip_dirs):
    """Compare content streams only. No extraction, no reads outside eligible."""
    import lzma
    import zipfile
    import zlib

    results = []
    remaining = 12 * 1024**3
    for k, expected in eligible.items():
        p = Path(k)
        if p.suffix.casefold() != ".zip":
            continue
        try:
            if not safe_parents(p):
                raise OSError("archive parent changed")
            paths = zip_dirs.get(k)
            bases = [paths] if paths else [p.parent, p.with_suffix("")]
            fd = os.open(
                p,
                os.O_RDONLY
                | getattr(os, "O_NOFOLLOW", 0)
                | getattr(os, "O_NONBLOCK", 0),
            )
            with os.fdopen(fd, "rb") as src:
                if stamp(os.fstat(fd)) != expected:
                    raise OSError("archive changed")
                with zipfile.ZipFile(src) as z:
                    items = [
                        m
                        for m in z.infolist()
                        if not m.is_dir() and not m.filename.startswith("__MACOSX/")
                    ]
                    best = []
                    for base in bases:
                        found = []
                        seen = set()
                        for m in items:
                            name = member_name(m)
                            mode = m.external_attr >> 16
                            if (
                                Path(name).is_absolute()
                                or ".." in Path(name).parts
                                or "\\" in name
                                or m.flag_bits & 1
                                or not m.file_size
                                or m.file_size > remaining
                                or m.file_size > max(1024**2, m.compress_size * 250)
                                or (stat.S_IFMT(mode) and not stat.S_ISREG(mode))
                            ):
                                continue
                            target = str(Path(base) / name)
                            if (
                                target == k
                                or target not in eligible
                                or eligible[target][2] != m.file_size
                                or key(target) in seen
                            ):
                                continue
                            seen.add(key(target))
                            remaining -= m.file_size
                            with z.open(m) as f:
                                v = digest(f)
                            if (
                                v == hashed(target)
                                and stamp(Path(target).lstat()) == eligible[target]
                            ):
                                found.append(
                                    {"member": name, "path": target, "sha256": v}
                                )
                        if len(found) > len(best):
                            best = found
                        if len(found) == len(items):
                            break
                    if stamp(os.fstat(fd)) != expected or stamp(p.lstat()) != expected:
                        raise OSError("archive changed")
                    for match in best:
                        t = match["path"]
                        if (
                            not safe_parents(Path(t))
                            or stamp(Path(t).lstat()) != eligible[t]
                        ):
                            raise OSError("counterpart changed")
                    results.append(
                        {
                            "path": k,
                            "entries": len(items),
                            "matches": best,
                            "complete": bool(best) and len(best) == len(items),
                        }
                    )
        except (
            OSError,
            zipfile.BadZipFile,
            RuntimeError,
            ValueError,
            EOFError,
            zlib.error,
            lzma.LZMAError,
        ) as e:
            error(k, e)
    return results
