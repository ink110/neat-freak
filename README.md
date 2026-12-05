# neat-freak

> 知识库收尾与审计技能：会话记忆 → 文档对齐 → 知识库盘点 → 全局规则审查。

neat-freak 是一个 [Claude Code](https://claude.com/claude-code) Skill，也可用于 OpenAI Codex / OpenCode / OpenClaw。它把「收尾」当成一次编辑工作，而不是流水账：审查全局、合并重复、修正过期、删除废弃，让文档、记忆和知识库结构跟得上实际变化。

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

要求 Python 3.10+，脚本只依赖标准库。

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
