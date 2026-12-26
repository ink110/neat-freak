"""Offline checks against disposable vaults. Never read real skill roots or notes."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

CLI = Path(__file__).resolve().with_name("audit.py")


class Vault(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.vault = self.base / "示例 库"
        self.vault.mkdir()

    def write(self, relative, text=""):
        path = self.vault / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def ink(self):
        for name in "raw wiki claims maps styles writing visuals system".split():
            (self.vault / name).mkdir()
        for name in ("AGENTS.md", "index.md", "log.md"):
            self.write(name)

    def cli(self, *args, status=0):
        env = dict(os.environ, HOME=str(self.base), USERPROFILE=str(self.base), INK_VAULT="")
        result = subprocess.run([sys.executable, "-B", str(CLI), "--vault", str(self.vault), *args],
                                env=env, cwd=self.base, timeout=10, text=True, capture_output=True)
        self.assertEqual(status, result.returncode, result.stdout + result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        return result.stdout if status != 2 else result.stderr

    def audit(self, *args, status=0):
        return json.loads(self.cli(*args, "--json", status=status))

    def snapshot(self):
        return {x.relative_to(self.vault): (x.stat().st_mtime_ns, x.read_bytes() if x.is_file() else None)
                for x in self.vault.rglob("*")}

    def test_generic_does_not_require_layout_or_scan_agent_configs(self):
        for path in ("05_skills/收件箱.md", "项目/体验.md", "03-memory/回顾.md"):
            self.write(path, "普通笔记，没有元数据。")
        self.write(".claude/skills/demo/SKILL.md", "[示例](missing.md)")
        self.write(".obsidian/demo.md", "[示例](missing.md)")
        result = self.audit()
        self.assertEqual("generic", result["scope"]["profile"])
        self.assertEqual(3, result["summary"]["md_files"])
        self.assertEqual({}, result["skill_checks"])
        self.assertEqual([], result["findings"])

    def test_reproduced_empty_vault_and_single_regression(self):
        self.assertEqual([], self.audit()["findings"])
        self.ink()
        result = self.audit()
        self.assertEqual("ink-node", result["scope"]["detected_profile"])
        self.assertFalse(result["findings"])
        self.write("wiki/评审.md", "# 评审记录\n\n参考[上次的访谈](../raw/访谈.md)。\n")
        result = self.audit()
        self.assertEqual({"LINK_BROKEN_CONTENT": 1}, result["code_counts"])
        issue, = result["findings"]
        self.assertEqual(("wiki/评审.md", 3, "warning"), (issue["path"], issue["line"], issue["severity"]))
        self.assertIn("../raw/访谈.md", issue["detail"])
        self.write("raw/访谈.md")
        self.assertFalse(self.audit()["findings"])

    def test_explicit_and_auto_node(self):
        self.ink()
        self.assertFalse(self.audit("--profile", "ink-node")["findings"])
        (self.vault / "log.md").unlink()
        (self.vault / "claims").rmdir()
        self.assertFalse(self.audit()["findings"])
        for profile in ("auto", "ink-node"):
            result = self.audit("--profile", profile, status=1)
            self.assertEqual("ink-node", result["scope"]["profile"])
            self.assertEqual({"REQUIRED_DIR_MISSING": 1, "REQUIRED_FILE_MISSING": 1}, result["code_counts"])

    def test_legacy_rules_are_available_without_affecting_generic(self):
        self.ink()
        old = self.audit("--profile", "ink-legacy", status=1)
        self.assertEqual((3, 8), (old["summary"]["errors"], old["summary"]["warnings"]))
        self.assertFalse(self.audit()["findings"])

    def test_conflicting_layout_signals_fall_back_to_generic(self):
        self.ink()
        for folder in ("02-topics", "03-memory", "07_meta"):
            (self.vault / folder).mkdir()
        result = self.audit("--profile", "auto")
        self.assertEqual("generic", result["scope"]["profile"])
        self.assertFalse(result["findings"])

    def test_custom_rules_are_explicit(self):
        path = self.base / "rules.json"
        path.write_text(json.dumps({"required_dirs": ["项目", "项目/资料"],
                                    "required_files": ["项目/索引.md"]}), encoding="utf-8")
        self.write("项目/索引.md")
        findings = self.audit("--rules", str(path), status=1)["findings"]
        self.assertEqual(["项目/资料"], [row["path"] for row in findings])
        (self.vault / "项目/资料").mkdir()
        self.assertFalse(self.audit("--rules", str(path))["findings"])

    def test_reject_bad_rules(self):
        path = self.base / "rules.json"
        for obj in ({"required_dirs": ["../outside"]}, {"required_files": ["/tmp/a"]},
                    {"required_dirs": "wiki"}, {"require_dirs": []},
                    {"required_dirs": ["a/"], "required_files": ["a"]}):
            path.write_text(json.dumps(obj), encoding="utf-8")
            self.cli("--rules", str(path), status=2)

    def test_wiki_aliases_root_paths_spaces_unicode_and_parentheses(self):
        self.write("资料/一 页(2).md")
        self.write("资料/图 #1.png")
        self.write("资料/é.md")
        self.write("wiki/文档.md", r"""
[[一 页(2)#段落|描述]] [[资料/一 页(2)]] [[一 页(2)\|描述]] ![[图 %231.png|200]]
[绝对](/资料/一%20页(2).md?lang=zh#小节)
[转义](../资料/一%20页\(2\).md "标题")
[括号](<../资料/一 页(2).md> '参考')
![图](../资料/图%20%231.png)
[归一化](../资料/e%CC%81.md)
""")
        self.assertEqual([], self.audit()["findings"])

    def test_long_spacing_in_pasted_links(self):
        spaces = " " * 4096
        self.write("正文.md", f'[缺失](first{spaces}note.md{spaces}"标题") [正常](正文.md{spaces})')
        issue, = self.audit()["findings"]
        self.assertIn(f"first{spaces}note.md", issue["detail"])
        self.assertNotIn("标题", issue["detail"])

    def test_literal_hash_and_heading_are_not_interchangeable(self):
        self.write("图#1.png")
        self.write("正文.md", "![图](图%231.png) [本页](#标题) [[正文#标题]] [外页](丢失.md#标题)")
        issue, = self.audit()["findings"]
        self.assertIn("丢失.md#标题", issue["detail"])

    def test_auto_legacy_and_topic_workflow(self):
        for name in ["CLAUDE.md", "03-memory/MEMORY.md", "07_meta/结构约定.md"]:
            self.write(name, "演示")
        self.write("02-topics/演示/index.md")
        (self.vault / "02-topics/演示/00-收集").mkdir()
        self.assertFalse(self.audit()["findings"])
        result = self.audit("--profile", "auto")
        self.assertEqual("ink-legacy", result["scope"]["profile"])
        self.assertEqual(1, result["summary"]["topics"])
        self.assertEqual("ink-legacy", self.audit("--topic", "演示")["scope"]["profile"])

    def test_directory_mismatch_not_hidden_by_same_basename(self):
        self.write("a/同名.md")
        self.write("a/foo.jpg")
        self.write("b/阅读.md", "[错](同名.md) [[错误/同名]] ![错](foo.jpg) [[同名]]")
        result = self.audit(status=1)
        self.assertEqual({"LINK_BROKEN_CONTENT": 2, "MEDIA_MISSING": 1}, result["code_counts"])

    def test_ignore_code_comments_frontmatter_and_remote_urls(self):
        self.write("演示.md", """---
example: "[x](missing.md)"
---
`[示例](a.md)` 和 ``[[示例]]``
<!-- ![[秘密图片.png]] -->
```md
[示例](b.md)
```
~~~
![图](c.png)
~~~
[网页](https://example.org) [锚点](#核对) [[#仅标题]] [邮件](mailto:a@example.org)
[应用](<evernote:///view/1/>) ![图片](//example.org/a.jpg)
[真问题](gone.md)
""")
        issue, = self.audit()["findings"]
        self.assertEqual(14, issue["line"])
        self.assertIn("gone.md", issue["detail"])

    def test_no_double_count_for_embedded_media(self):
        self.write("索引.md", "![[丢失.png|400]]\n![图](bad.jpg)\n[[缺页|下一页]]")
        result = self.audit(status=1)
        self.assertEqual({"LINK_BROKEN_CONTENT": 1, "MEDIA_MISSING": 2}, result["code_counts"])
        tasks = self.cli("--tasks", status=1)
        self.assertEqual(3, tasks.count("- [ ]"))
        self.assertIn("索引.md 第 2 行", tasks)

    def test_read_only_tasks_json_and_existing_report(self):
        note = self.write("笔记.md", "[上版](v1.md)")
        before = self.snapshot()
        self.assertIn("第 1 行", self.cli())
        self.assertEqual(1, self.cli("--tasks").count("- [ ]"))
        self.audit()
        self.cli("--write-report", str(note), status=2)
        self.assertEqual(before, self.snapshot())
        saved = self.base / "report.json"
        self.cli("--write-report", str(saved))
        self.assertEqual(1, json.loads(saved.read_text(encoding="utf-8"))["summary"]["warnings"])

    def test_time_filter_keeps_older_link_targets(self):
        source = self.write("旧文.md", "[失效](没有.md)")
        os.utime(source, (1000000000, 1000000000))
        self.write("新文章.md", "[旧文](旧文.md)")
        self.assertFalse(self.audit("--since", "7d")["findings"])
        self.assertEqual(1, self.audit()["summary"]["warnings"])

    def test_skills_only_does_not_touch_vault(self):
        self.write("demo.md", "![[bad.jpg]]")
        folder = self.base / "skills"
        (folder / "demo").mkdir(parents=True)
        (folder / "demo/SKILL.md").write_text("---\nname: demo\ndescription: simple\n---\nBody", encoding="utf-8")
        result = self.audit("--only", "skill_format", "--skills-dir", str(folder))
        self.assertIsNone(result["vault"])
        self.assertEqual(0, result["summary"]["md_files"])
        self.assertIn("skill_format", result["skill_checks"])
        both = self.audit("--skills-dir", str(folder), status=1)
        self.assertIn("skill_format", both["skill_checks"])
        self.assertEqual(1, both["code_counts"]["MEDIA_MISSING"])

    def test_missing_vault_and_invalid_mode_combinations(self):
        self.vault.rmdir()
        self.assertEqual({"VAULT_MISSING": 1}, self.audit(status=1)["code_counts"])
        self.assertFalse(self.vault.exists())
        self.cli("--only", "skill_versions", "--profile", "auto", status=2)
        self.cli("--topic", "示例", "--profile", "generic", status=2)
        self.cli("--tasks", "--json", status=2)
        self.cli("--since", "0d", status=2)


if __name__ == "__main__":
    unittest.main()
