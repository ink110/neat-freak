---
name: neat-freak
description: 只读检查 Markdown 和 Obsidian 知识库的断链、缺图、目录规则，生成带行号的待办。也能检查 Skill 格式、版本差异和触发词重叠，或在授权范围内同步项目文档。适用于「盘点知识库」「查缺图」「检查技能冲突」「整理项目文档」、/neat 和 /sync。只说「整理一下」时先看上下文，不默认扫描整个知识库或会话。
metadata:
  version: "1.1.0"
---

# Neat Freak · 知识库体检

先明确检查对象、范围和用户要的是报告还是修改。遵守目标项目的读取顺序和权限。普通问答、单篇核对或仅查技能时，不运行全库盘点。

在本技能目录运行 `python3 -B scripts/skill_check.py` 查看本机可用能力。把用户的相对路径转换为实际路径。无需联网。若缺少依赖，只说明受影响的部分，未验证的结果不要当作通过。

## 只查知识库

确认用户要检查这个库且项目规则允许扫描后，先用通用模式。

```bash
python3 -B scripts/audit.py --vault "库根" --tasks
```

- 默认检查正文里的本地 Markdown 行内链接、图片、Obsidian 双链和嵌入，不强制任何目录名。普通报告和 JSON 会显示识别出的结构。只要查链接就用通用模式。
- 明确要求检查目录时，根据用户约定选 `--profile ink-node`、`--profile ink-legacy` 或 `--rules "规则.json"`。希望自动判断时用 `--profile auto`。特征不明确时只做通用检查。见[规则选择](references/kb/profiles.md)。
- `--since 7d` 只筛选最近修改的内容，仍需遍历目录建立链接索引。只准读取指定文件时直接逐条核对。旧版专题筛选支持 `--topic "专题名"`。
- `--tasks` 输出全部错误与警告，`--json` 用于结构化结果，二选一。默认只打印报告。只有用户要保存时才使用 `--write-report` 指向未占用的 JSON 路径。
- 报告错误数、警告数、受影响的文件、行号、目标和下一步。不要用文件同名推断替换路径。退出码 1 表示发现错误，0 仍可能有警告，2 表示参数、规则或报告路径问题。

用户只要检查时到此结束，不清理、移动、重命名或删除，不读取会话、记忆和全局规则。

## 只查技能

```bash
python3 -B scripts/audit.py --only skill_format,skill_versions,skill_triggers --skills-dir "技能父目录" --json
```

- 可重复指定 `--skills-dir`。只查特定目录时务必传入路径。省略时会检查用户和项目的常用技能目录。
- 只查格式、版本或触发词时，`--only` 仅传对应名称。链接到同一份文件的入口只算一次。独立版本差异可能来自平台适配，先列出具体差异再判断。
- 触发词重叠用于定位分工问题，不能据此断定模型一定会选错。不要自动合并或删除 Skill。
- 用户明确要求知识库和技能一起查时，给知识库命令加 `--include-skills` 或显式指定技能目录。

## 用户要求修改时

1. 只处理明确授权的项目与文件。先确认受影响的入口和引用，保护手改内容、原始资料和不同观点。来源不明的修复先列为待办。
2. 代码项目按[文档同步流程](references/workflow.md)和[影响矩阵](references/docs/sync-matrix.md)更新相关说明。没有对应文件时不要机械补齐整套文档。
3. Ink Node 按库内 `AGENTS.md` 的渐进读取、原件、图片和日志规则处理。旧版 Ink 的[专题布局](references/kb/layout-checks.md)、[记忆索引](references/memory/session-memory.md)及[中枢](references/kb/change-matrix.md)只在使用该结构并要求相应维护时适用。
4. 重命名、删除、跨项目操作、扫描历史会话或写入全局配置应有明确授权。只提到知识库体检时不运行这些动作。
5. 使用相同范围复核，按[自检清单](references/checklist.md)说明实际改动、前后对比和仍需确认的项目。

## 进一步查阅

- [检查项及含义](references/kb/checks.md)与[盘点方法](references/kb/audit-methodology.md)
- [旧版专题模板](references/kb/topic-templates.md)与[平台路径](references/platforms/agent-paths.md)
- [特殊情况](references/edge-cases.md)与[交付摘要](references/summary-template.md)
