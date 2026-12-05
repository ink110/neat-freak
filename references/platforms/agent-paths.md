# Agent 平台路径速查

> 不同平台的记忆系统和配置路径不同，先确认当前 agent 属于哪个平台。

## Claude Code

- **跨会话记忆**：`~/.claude/projects/<URL-encoded-project-path>/memory/`
  - 索引文件：`MEMORY.md`
  - 记忆文件：`*.md`
- **全局配置**：`~/.claude/CLAUDE.md`
- **项目级配置**：`<project-root>/CLAUDE.md`
- **Skills**：`~/.claude/skills/<name>/SKILL.md`
- **项目级 Skills**（如有）：`<project-root>/.claude/skills/`
> ink 的知识库项目已关闭原生自动记忆（`.claude/settings.json` 的 `autoMemoryEnabled: false`），长期记忆以库根 `03-memory/` 为准；扫描时优先读项目根 `CLAUDE.md` 指定的记忆入口。

> URL-encoded-project-path 示例：`/Users/you/my-project` → `Users-you-my-project`

## OpenAI Codex

- **跨会话配置**：`~/.codex/AGENTS.md` 或 `$CODEX_HOME/AGENTS.md`
- **项目级配置**：`<project-root>/AGENTS.md`
- **Override**：`<project-root>/AGENTS.override.md`
- **记忆机制**：Codex **没有独立的"记忆文件 + 索引"机制**，所有跨会话信息靠 AGENTS.md 和 AGENTS.override.md
- **Skills**：放 `~/.codex/skills/`（Codex 也读 Claude Code 的 skills 目录做兼容）

## OpenCode

- **配置目录**：`~/.config/opencode/` 和 `.opencode/`
- **Skills**：`.opencode/skills/`
- **兼容性**：OpenCode 同时读取 Claude Code 和 Codex 的目录做 skills 兼容

## OpenClaw

- **Skills**：`~/.openclaw/skills/` 和 `.openclaw/skills/`
- **优先级**：workspace skills > global skills
- **记忆机制**：OpenClaw **没有独立的记忆文件系统**

## 没有记忆系统的 Agent 怎么办

如果当前 agent 没有独立的记忆系统（如 Codex、OpenClaw），**把功夫全花在项目根 markdown 和 docs/ 上**。这些是所有 agent 都能读到的最小公约数。

对于跨平台项目，建议同时保留 `CLAUDE.md` 和 `AGENTS.md` 在项目根（可以用 symlink 同步），`docs/` 保持平台中立。

## 快速判断当前平台

| 特征 | 平台 |
|------|------|
| 有 `~/.claude/` 目录 | Claude Code |
| 有 `~/.codex/` 或 `AGENTS.md` | OpenAI Codex |
| 有 `.opencode/` 或 `~/.config/opencode/` | OpenCode |
| 有 `.openclaw/` 或 `~/.openclaw/` | OpenClaw |
