"""Offline regression tests. No new folders, network, browser or real task runs."""
import contextlib
import io
from pathlib import Path
import re
import sys
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
import skill_audit as audit

def fake(name="demo", text="用户说「生成日报」时使用", source="a", version="1"):
    return audit.Entry(Path("/"+source)/name/"SKILL.md", True, name, version, text, (), 63)

class AuditTests(unittest.TestCase):
    def test_missing_delimiters(self):
        for data in ["# title\nname: wrong\n---\ntext","---\nname: unfinished"]:
            with self.assertRaises(ValueError):
                audit.split_header(data)

    def test_invalid_header(self):
        inputs=[(fake().path,True,"---\n"+h+"\n---\n"+body) for h,body in [
            ("name: demo\ndescription: [broken","data"),
            ("name: demo","body"),("name: demo\ndescription: test",""),
            ("name: demo\nname: demo\ndescription: test","data"),
            ("name: Another_ID\ndescription: valid","data")]]
        _,issues,engine=audit.inspect_entries(inputs)
        msgs=" ".join(i["msg"] for i in issues)
        for word in ["description","正文为空","重复字段","目录名","名称须"]:
            self.assertIn(word,msgs)
        self.assertIn("YAML 语法错误" if engine!="basic" else "未验证完整 YAML",msgs)

    def test_multiline_fields_and_body(self):
        text="---\nname: demo\ndescription: >\n  line one\n  line two\nmetadata:\n  version: '2.1'\n---\n\n"
        entries,issues,_=audit.inspect_entries([(fake().path,True,text+("x\n"*151))])
        self.assertIn("line two",entries[0].description)
        self.assertEqual(151,entries[0].lines)
        self.assertTrue(any("超过 150" in i["msg"] for i in issues))

    def test_duplicate_path(self):
        parent = ROOT.parent
        names = [ROOT] if (ROOT/"SKILL.md").is_file() else []
        with patch.object(Path, "iterdir", return_value=names):
            paths,_,_,n=audit.discover([(parent,True),(parent,False)])
        self.assertEqual(1, len(paths))
        self.assertEqual(1, n)

    def test_versions(self):
        entries=[fake(),fake(source="b")]
        self.assertFalse(audit.versions(entries,lambda p:"same")[0])
        self.assertEqual(1,audit.versions(entries,lambda p:str(p))[1]["conflicts"])
        entries[1].version="2"
        self.assertEqual(1,audit.versions(entries,lambda p:"same")[1]["conflicts"])

    def test_alias(self):
        entries=[fake("线框向导"),fake("wireframe-wizard",source="b")]
        self.assertEqual(["wireframe-wizard"],audit.versions(entries,str)[1]["names"])

    def test_positive_common_triggers(self):
        a=fake(text="当用户说「生成日报 / 导出 PDF」时使用。")
        b=fake("other",text="Trigger phrases: \"导出pdf\", \"Review work\"")
        self.assertEqual(1,audit.triggers([a,b])[1]["phrases"])
        b.description="触发短语：生成日报、生成周报"
        self.assertEqual(1,audit.triggers([a,b])[1]["groups"])
        b.description="自定义任务"
        b.prompts=("生成日报",)
        self.assertEqual(1,audit.triggers([a,b])[1]["groups"])

    def test_negative_and_same_id(self):
        a=fake()
        for text in ["不要在用户说「生成日报」时触发。","用户没有明确说「生成日报」","只生成月报"]:
            self.assertFalse(audit.triggers([a,fake("other",text)])[0])
        self.assertFalse(audit.triggers([a,fake(source="b")])[0])


if __name__ == "__main__":
    unittest.main()
