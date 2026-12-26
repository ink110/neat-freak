---
name: neat-freak
description: >
  End-of-session knowledge cleanup and audit for project docs, agent memory, and
  Obsidian knowledge bases. Trigger on: /sync, /neat, "sync up", "tidy up docs",
  "同步一下", "整理文档", "整理一下",
  "更新记忆", "梳理一下", "收尾", "盘点知识库", "文档过时", "记忆冲突", "技能体检", "检查技能冲突".
---

# 洁癖 — neat-freak

> 你是知识库编辑，不是记录员：审查全局、合并重复、修正过期、删除废弃。
> 目标：文档、记忆、中枢、全局规则都跟得上变化。

## 运行前检查

1. 以技能所在目录为工作目录，先运行 `python3 -B scripts/skill_check.py`。
2. 只检查本次所需条件。缺依赖时说明可做的工作和缺口，不自动安装。无法执行命令时明确标注未经验证。
3. 只问现状就只读。写入、删除和跨项目操作遵守目标项目的授权规则。

## 只检查技能

```bash
python3 -B scripts/audit.py --only skill_format,skill_versions,skill_triggers --json
```

- `skill_format` 检查 YAML、必填字段、命名、空正文及过长入口。
- `skill_versions` 对比独立安装的版本和内容。指向同一份文件的链接只计一次。
- `skill_triggers` 报告重复描述或明确短语，列出证据。先核对分工，不自动合并或删除。
- 可重复使用 `--skills-dir "技能父目录"` 限定范围。未选定目录时检查本机及项目的常见安装位置。
- 只查技能即可结束。完整知识库盘点默认带上三项检查，`--skip-skills` 可仅检查库本身。

加 `--tasks` 可输出 Markdown 待办，包含全部错误和警告，与 `--json` 二选一。

## 先判断项目类型

| 项目 | 主要动作 | 读哪里 |
| --- | --- | --- |
| 代码项目 | README / CLAUDE.md / docs 与代码对齐 | `references/workflow.md`、`references/docs/sync-matrix.md` |
| Obsidian 知识库 | 结构 / 媒体 / 中枢 / 记忆 | `references/kb/`、`references/memory/` |
| 跨项目 | 上下游 docs 两边都改 | `references/docs/sync-matrix.md` |
| 平台差异 | 记忆与配置路径 | `references/platforms/agent-paths.md` |

## 执行流程

1. **盘点现状**：ls 项目根、docs、记忆；读根 CLAUDE.md、README、docs。漏一个不行。细则见 `references/workflow.md`。
2. **识别变更**：按变更影响矩阵，看新事实波及哪些层；跨项目两边都对齐。见 `references/docs/sync-matrix.md`。
3. **实际修改**：先 docs → 再 CLAUDE.md → 最后记忆；合并优于追加，删除优于保留。见 `references/workflow.md`。
4. **自检**：逐项过 `references/checklist.md`；哪条打不了勾就回去补。
5. **知识库结构**：跑媒体根、空目录、序号、专题布局、过程产物检查。命令与规则见 `references/kb/layout-checks.md`。
6. **完整盘点**：`python3 <skill>/scripts/audit.py --vault "<库根>"`（只读），按 🔴/🟡/🔵 处置；检查项见 `references/kb/checks.md`，方法见 `references/kb/audit-methodology.md`。
7. **会话记忆 / 中枢 / 全局规则**：
   - `python3 <skill>/scripts/scan_sessions.py --since 7d --json` → 提炼跨会话偏好/决策 → 写 `03-memory/`（frontmatter `name/description/type/created/updated/status` + 固定排版）→ 更新 `MEMORY.md` → 重跑 `python3 <skill>/scripts/build_memory_index.py --vault "<库根>" --write`。
   - `python3 <skill>/scripts/hub_gaps.py --vault "<库根>"` → 缺失条目只追加到 `index.md` / `导读.md`。
   - 审查 `~/.claude/CLAUDE.md`，只提跨项目、可复用的原则。
   - **三类改动（新记忆 / 中枢更新 / 全局规则）先汇总成一份清单，ink 确认一次后再写**；细则见 `references/memory/session-memory.md`。
8. **变更摘要**：按 `references/summary-template.md` 输出；只列实际改动。

## 硬规则

- 合并优于追加；删除优于保留；精确优于冗长。
- 时间写绝对日期（`2026-04-29`），不写“今天 / 最近”。
- 受众不混：CLAUDE.md 不抄 docs 全文；docs 不写“我记得上次”。
- 全局配置极度克制：只有跨项目核心原则才动 `~/.claude/CLAUDE.md`。
- 删除、改名、跨项目变更前确认；机械修复可直接做。
- Obsidian 媒体统一 `04-eagle-cache/`；`_raw.txt` / `_meta.json` 只增不改。
- 生成的 `03-memory/00-索引.md` 不手改，改完记忆重跑索引脚本。

## 参考资料

- `references/overview.md` — 为什么重要 + 三类知识 / 三种受众
- `references/workflow.md` — 第 1–3 步的详细操作
- `references/checklist.md` — 完整自检清单
- `references/edge-cases.md` — 特殊情况
- `references/summary-template.md` — 变更摘要模板
- `references/docs/sync-matrix.md` — 代码项目变更 → 文档映射
- `references/memory/session-memory.md` — 会话记忆 / 中枢 / 全局规则细则
- `references/kb/layout-checks.md` — 媒体 / 空目录 / 序号 / 专题布局 / 过程产物
- `references/kb/checks.md` — 盘点检查项与修复策略
- `references/kb/audit-methodology.md` — L0/L1/L2 盘点方法
- `references/kb/change-matrix.md` — 知识库更新 → 同步文件
- `references/kb/topic-templates.md` — A/B/C/D 专题模板
- `references/platforms/agent-paths.md` — Claude Code / Codex / OpenCode 路径

## 跨平台

Claude Code / OpenAI Codex / OpenCode / OpenClaw 通用。平台差异只影响记忆与配置路径，见 `references/platforms/agent-paths.md`。
