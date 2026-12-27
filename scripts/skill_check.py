#!/usr/bin/env python3
"""Report available audit capabilities without opening vaults or starting services."""

import argparse
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True

FILES = {
    "文件与项目体检": [
        "files.py",
        "file_inventory.py",
        "project_review.py",
        "file_context.py",
        "review_history.py",
        "review_charts.py",
        "review_report.py",
        "review_ui/index.html",
        "review_ui/theme.css",
        "review_ui/app.js",
        "review_ui/dashboard.js",
        "review_ui/dashboard.css",
        "review_ui/vendor/gsap.min.js",
        "review_ui/vendor/font.css",
        "review_ui/vendor/OFL.txt",
        "review_server.py",
        "review_changes.py",
        "organize_actions.py",
        "native_trash.py",
    ],
    "知识库盘点": ["audit.py", "skill_audit.py", "vault_rules.py"],
    "技能检查": ["audit.py", "skill_audit.py", "vault_rules.py"],
    "记忆索引": ["build_memory_index.py"],
    "会话盘点": ["scan_sessions.py"],
    "中枢检查": ["hub_gaps.py"],
    "目录与素材": [
        "check_empty_dirs.py",
        "check_topic_layout.py",
        "check_meta_hygiene.py",
        "check_media_root.py",
        "article_numbering.py",
    ],
}


def check():
    base = Path(__file__).resolve().parent
    ready, missing = [], {}
    for title, files in FILES.items():
        needs = [name for name in files if not (base / name).is_file()]
        minimum = (3, 9) if title in ("技能检查", "文件与项目体检") else (3, 10)
        if sys.version_info < minimum:
            needs.append(f"Python {minimum[0]}.{minimum[1]}+")
        if needs:
            missing[title] = needs
        else:
            ready.append(title)
    if (base / "skill_audit.py").is_file():
        from skill_audit import parse_batch

        _, engine = parse_batch(["name: demo"])
        if engine == "basic":
            missing["完整 YAML 检查"] = ["PyYAML 或 Ruby YAML，可退回基础字段检查"]
        else:
            ready.append("完整 YAML 检查 (" + engine + ")")
    return {
        "ready": ready,
        "missing": missing,
        "verify": "另行核对目标目录与访问权限。",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    result = check()
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print("可用", "、".join(result["ready"]) or "无")
        for title, needs in result["missing"].items():
            print(title, "缺少", "、".join(needs))
        print(result["verify"])
    sys.exit(int("知识库盘点" in result["missing"] and "技能检查" in result["missing"]))
