[![neat-freak · 知识库体检](.github/cover.png)](https://ink110.github.io/ink110/#neat-freak)

<p align="center">
  <strong><a href="https://ink110.github.io/ink110/#neat-freak">试试清单 ↗</a></strong>　·　
  <a href="#先看待办">快速试用</a>　·　
  <a href="#安装">安装</a>　·　
  <a href="references/kb/profiles.md">检查规则</a>
</p>

# neat-freak

**只读扫描 Markdown 和 Obsidian 知识库，把断链、双链和缺图整理成带行号的待办清单。**

解决知识库搬家、改名后手动翻找失效链接的痛点：纯只读检查，**绝不改动原文件**，输出可直接贴进 Obsidian 或 GitHub Issue 的修复待办；也支持独立检查 AI Skill 的格式、版本与触发冲突。

`纯只读不改稿` · `本地运行` · `Python 3.10+` · `支持自定义规则 & Skill 体检`

*Find broken local links and missing images in a Markdown vault. Export a checklist with file names and line numbers, or audit your agent skills separately.*

<picture>
  <source media="(max-width: 640px)" srcset=".github/audit-mobile.png">
  <img src=".github/audit.png" width="100%" alt="同一份模拟库，旧版列出 11 条无关的目录提醒，漏掉了断链。新版只报告 wiki/评审.md 第 3 行找不到 ../raw/访谈.md。">
</picture>

这组对照来自同一个 Ink Node 模拟库。旧版按另一套目录约定检查，要求补上 3 份专用文件，又把 8 个目录列成例外。1.1 默认只查通用问题。补齐链接指向的笔记后，再查得到 0 条待办。

## 先看待办

准备 Python 3.10 或更高版本。仓库里的[演示库](examples/demo)特意留了一条断链，试用时无需打开自己的知识库。

```bash
git clone https://github.com/ink110/neat-freak.git
cd neat-freak
python3 -B scripts/audit.py --vault examples/demo --tasks
```

可以直接把输出粘贴到 Obsidian 或 GitHub Issue。

```markdown
- [ ] LINK_BROKEN_CONTENT · wiki/评审.md 第 3 行 · 找不到链接目标 ../raw/访谈.md → 从当前笔记所在目录核对相对路径
```

看一眼[出错的笔记](examples/demo/wiki/评审.md)和[实际文件](examples/demo/raw/访谈纪要.md)，就能发现两者相差「纪要」两个字。工具会指出问题，修改由你决定。

## 检查自己的知识库

把下面的路径换成你的库根。检查器会索引目录，读取范围内的笔记。请先确认目标项目允许这次扫描。

```bash
python3 -B scripts/audit.py --vault "/你的知识库" --tasks
```

| 想检查什么 | 可选参数 |
| --- | --- |
| 只查断链、双链和缺图 | 保持默认，不限制目录名称 |
| 让工具根据目录结构选规则 | `--profile auto` |
| 检查 Ink Node 的八个目录和三个入口 | `--profile ink-node` |
| 继续按旧版 Ink 的专题、记忆和中枢约定检查 | `--profile ink-legacy` |
| 指定自己团队的必需文件和目录 | `--rules examples/team.json`，可复制这份[示例](examples/team.json)修改 |
| 只报告近七天改过的笔记里的链接问题 | `--since 7d`，仍会索引旧文件名 |

默认只提示识别出的结构，使用 `auto` 时才自动套用目录规则。两种结构共存或无法判断时保持通用模式。[查看规则和适用范围](references/kb/profiles.md)

**检查边界**　支持常见 Markdown 行内文档链接、图片和 Obsidian 双链、嵌入。普通链接按所在目录找文件，其他地方同名的文件不能替代它。跳过常见代码示例和外部网址。不检查网页、文内标题、引用式链接或图片能否解码。

**结果与保存**　不带输出参数时显示摘要。`--tasks` 列出所有错误和警告，`--json` 保留详细记录。需要保存 JSON 才加 `--write-report "报告.json"`，同名文件会保留。退出码 0 可能还有警告，1 表示有错误，2 表示参数、规则或报告路径问题。分享报告前请检查私人路径。

## 安装

只在终端运行时无需安装 Skill。若要让助手调用，可将仓库放入对应平台的技能目录。已有同名目录时先核对本地改动。

```bash
git clone https://github.com/ink110/neat-freak.git ~/.claude/skills/neat-freak
```

| 平台 | 技能目录 |
| --- | --- |
| Claude Code | `~/.claude/skills/neat-freak/` |
| Codex | `~/.codex/skills/neat-freak/` |
| OpenCode | `.opencode/skills/neat-freak/` |
| OpenClaw | `~/.openclaw/skills/neat-freak/` |

安装后试着说「用 Neat Freak 检查这份示例库里的失效链接，列出文件名和行号，只给待办，不改笔记」。

## 技能体检

单独检查 Skill 时无需 Obsidian。支持 Python 3.9+，完整 YAML 检查可选 PyYAML 或 Ruby YAML。缺少解析器时会提示仅检查基础字段。

```bash
python3 -B scripts/skill_check.py
python3 -B scripts/audit.py --only skill_format,skill_versions,skill_triggers --skills-dir ~/.claude/skills
```

- **格式**　核对文件头、必填字段和空正文。
- **版本**　比较同名技能的独立安装版本。指向同一原件的链接只计一次。
- **触发**　列出重复描述和重叠短语供排查，实际选择仍受请求上下文影响。

传入技能的父目录。可重复指定 `--skills-dir`，省略时会搜索用户和项目常见的技能目录。

## 从旧版升级

默认检查知识库时不再附带扫描个人技能目录。想沿用原来的完整检查，可在仓库目录执行以下命令。

```bash
python3 -B scripts/audit.py --vault "/你的知识库" --profile ink-legacy --include-skills
```

指定专题 `--topic` 会沿用旧版规则。`--skip-skills` 仍兼容。库根优先使用 `--vault`，其次是 `~/.config/tome/config.json` 的 `obsidian.vault`，最后是 `INK_VAULT`。

## 其他用途

- [Skill 使用说明](SKILL.md)和[检查项说明](references/kb/checks.md)
- [项目文档同步](references/workflow.md)与[旧版专题维护](references/kb/audit-methodology.md)
- 会话记忆、索引生成、文件重命名和清理属于独立维护操作，常规体检不会运行。
- 在本仓库运行 `python3 -B -m unittest discover -s scripts` 可执行离线回归测试。

[Ink 的全部作品](https://ink110.github.io/ink110/) · [MIT License](LICENSE)
