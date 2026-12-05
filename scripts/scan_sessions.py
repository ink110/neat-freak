#!/usr/bin/env python3
"""列出近期 Claude Code 对话中的用户原话，供 neat-freak 提炼长期记忆。

只读，不改任何文件。过滤工具结果、系统提醒、斜杠命令和重复消息。

用法：
  python3 scan_sessions.py --since 7d
  python3 scan_sessions.py --since 14d --json --limit 200
  python3 scan_sessions.py --project -Users-you --since 7d
"""
import argparse
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

DEFAULT_ROOT = Path.home() / ".claude" / "projects"


def parse_since(value):
    m = re.fullmatch(r"(\d+)([hdwm])", value.strip())
    if not m:
        raise argparse.ArgumentTypeError("--since 用 7d / 24h / 2w")
    n = int(m.group(1))
    unit = m.group(2)
    days = {"d": 1, "w": 7, "h": 1 / 24, "m": 1 / 1440}[unit]
    return datetime.now(timezone.utc) - timedelta(days=n * days)


def extract_text(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if not isinstance(block, dict):
                continue
            btype = block.get("type")
            if btype == "tool_result":
                return None
            if btype == "text":
                parts.append(block.get("text", ""))
        return "\n".join(parts) if parts else None
    return None


def clean_text(text, max_chars):
    text = text.strip()
    if len(text) < 8:
        return None
    if text.startswith("<") or text.startswith("Caveat:"):
        return None
    if re.match(r"^/[A-Za-z][\w-]*", text):
        return None
    # 工具输出/JSON 大块不当作偏好
    if text.startswith("{") or text.startswith("["):
        return None
    return text[:max_chars]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(DEFAULT_ROOT))
    ap.add_argument("--project", default=None, help="只扫描项目目录名包含该串的会话")
    ap.add_argument("--since", type=parse_since, default=parse_since("7d"))
    ap.add_argument("--limit", type=int, default=120, help="最多输出多少条用户原话")
    ap.add_argument("--per-session", type=int, default=20)
    ap.add_argument("--max-chars", type=int, default=400)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    root = Path(args.root).expanduser()
    if not root.is_dir():
        raise SystemExit(f"找不到会话目录：{root}")

    files = sorted(root.rglob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)
    sessions = []
    seen = set()
    total = 0

    for fp in files:
        try:
            mtime = datetime.fromtimestamp(fp.stat().st_mtime, timezone.utc)
        except OSError:
            continue
        if mtime < args.since:
            break
        if args.project and args.project not in str(fp.parent):
            continue
        messages = []
        try:
            with fp.open(encoding="utf-8", errors="ignore") as f:
                for line in f:
                    try:
                        rec = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if rec.get("type") != "user" or rec.get("isSidechain"):
                        continue
                    if rec.get("toolUseResult"):
                        continue
                    msg = rec.get("message") or {}
                    if msg.get("role") != "user":
                        continue
                    text = extract_text(msg.get("content"))
                    if not text:
                        continue
                    text = clean_text(text, args.max_chars)
                    if not text:
                        continue
                    key = re.sub(r"\s+", "", text.lower())[:120]
                    if key in seen:
                        continue
                    seen.add(key)
                    messages.append({
                        "timestamp": rec.get("timestamp"),
                        "text": text,
                    })
                    total += 1
                    if len(messages) >= args.per_session or total >= args.limit:
                        break
        except OSError:
            continue
        if messages:
            sessions.append({
                "session": fp.stem,
                "project": fp.parent.name,
                "file": str(fp),
                "mtime": mtime.isoformat(),
                "messages": messages,
            })
        if total >= args.limit:
            break

    if args.json:
        print(json.dumps({"since": args.since.isoformat(), "sessions": sessions}, ensure_ascii=False, indent=2))
        return

    print(f"# 近期用户原话（since {args.since.date()}，{total} 条）\n")
    for s in sessions:
        print(f"## {s['project']} · {s['session']} · {s['mtime'][:10]}")
        for m in s["messages"]:
            ts = (m.get("timestamp") or "")[:16].replace("T", " ")
            print(f"- [{ts}] {m['text'].replace(chr(10), ' ')}")
        print()


if __name__ == "__main__":
    main()
