[![neat-freak · 知识库体检](.github/cover.png)](https://ink110.github.io/ink110/#neat-freak)

**[试用检查清单 ↗](https://ink110.github.io/ink110/#neat-freak)**　·　[检查规则](references/kb/checks.md)　·　[安装](#安装)　·　[Ink 的全部作品](https://ink110.github.io/ink110/)

# neat-freak

收工前，找出文档、会话记忆和 Obsidian 知识库里需要跟进的问题，带走一份按优先级排列的待办。

*Audit an Obsidian vault or an agent skill library and export a Markdown checklist.*

## 先看待办

在仓库根目录用 Python 3.10+ 运行。指定一个存放技能的父目录，下面以 Claude Code 为例。

```bash
python3 -B scripts/audit.py --only skill_format --skills-dir ~/.claude/skills --tasks
```

`--tasks` 输出可直接粘贴进 GitHub Issue 或 Obsidian 的 Markdown 复选框，列出全部错误和警告。普通提示仍可在完整报告里查看。审计脚本只读，报告可能含本机路径，分享前请先检查。

## 它解决什么问题

- 会话里做出的决定散落在对话中，下次开工已经想不起来。
- README / CLAUDE.md / docs 和代码各说各话。
- Obsidian 知识库越用越乱：死链、空目录、序号错乱、专题缺中枢页。
- 记忆越堆越多，互相冲突、过期没人清理。

## 安装

把本仓库放进 Skills 目录即可：

```bash
git clone https://github.com/ink110/neat-freak.git ~/.claude/skills/neat-freak
```

或者下载后放到 `~/.claude/skills/neat-freak/`。其他平台对应目录：

| 平台 | 目录 |
| --- | --- |
| Claude Code | `~/.claude/skills/neat-freak/` |
| Codex | `~/.codex/skills/neat-freak/` |
| OpenCode | `.opencode/skills/neat-freak/` |
| OpenClaw | `~/.openclaw/skills/neat-freak/` |

全量检查要求 Python 3.10+，单独检查技能可用 Python 3.9+。基础功能只依赖标准库。完整的技能文件头解析可使用 PyYAML 或 Ruby YAML，缺少两者会明确提示检查范围受限。

## 技能体检

在本仓库运行，无需配置 Obsidian。

```bash
python3 -B scripts/skill_check.py
python3 -B scripts/audit.py --only skill_format,skill_versions,skill_triggers
python3 -B scripts/audit.py --only skill_versions --skills-dir ~/.claude/skills --skills-dir ~/.agents/skills --json
```

- 格式检查覆盖文件头、必填字段和空正文。超过 150 行会提示精简。长入口建议保留 60–100 行，将示例放入 references。
- 版本检查对比同名技能及已知别名的独立安装。链接到同一原件只计一次。差异可能来自平台适配，需人工核对。
- 触发检查比较声明的短语、触发列表及相同描述。结果是排查线索，不能预测每个模型实际会选择哪个技能。
- 默认在用户和项目的 DSH、Agents、Codex、Claude、OpenCode、OpenClaw 技能目录检查。指定 `--skills-dir` 后只用给定目录，可多次指定。报告可能包含本机路径，分享前请检查。
- 全库盘点包含技能检查。`--skip-skills` 保留原有的知识库检查范围。指定专题或时间段时，默认跳过全局技能扫描。


## 怎么用

对 Claude 说以下任意一句即可触发：

- `/sync`、`/neat`
- 「同步一下」「整理文档」「收尾」「梳理一下」
- 「更新记忆」「盘点知识库」「文档过时」「记忆冲突」

技能会先判断项目类型（代码项目 / Obsidian 知识库 / 跨项目），再按对应流程执行。

## 包含什么

```
SKILL.md                    技能入口与执行流程
references/
  overview.md               为什么重要 + 三类知识 / 三种受众
  workflow.md               盘点、识别变更、修改的详细操作
  checklist.md              自检清单
  edge-cases.md             特殊情况
  summary-template.md       变更摘要模板
  docs/sync-matrix.md       代码变更 → 文档映射
  memory/session-memory.md  会话记忆 / 中枢 / 全局规则
  kb/                       知识库盘点、结构检查、变更矩阵、专题模板
  platforms/agent-paths.md  各平台记忆与配置路径
scripts/
  audit.py                  知识库全量盘点（只读）
  scan_sessions.py          扫描近期会话中的用户原话
  build_memory_index.py     生成 03-memory/00-索引.md
  hub_gaps.py               找中枢页未登记的内容
  article_numbering.py      文章序号修复
  check_*.py                空目录 / 媒体根 / 元信息 / 专题布局检查
```

## 库根怎么指定

脚本按以下顺序解析 Obsidian 库根：

1. `--vault "<库根>"`
2. `~/.config/tome/config.json` 中的 `obsidian.vault`
3. 环境变量 `INK_VAULT`

## 安全

- 仓库不包含任何 API key、token、密码或私钥。
- 脚本只读扫描本地内容；写操作（记忆索引、序号修复等）需要显式参数或确认。
- 删除、改名、跨项目变更默认先征求确认。

## License

MIT © 2026 ink
