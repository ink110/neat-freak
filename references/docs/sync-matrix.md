# 变更影响矩阵 — Change Impact Matrix

> 不确定某个改动要改哪些文档时，先查这张表。

## 代码变更 → 文档映射

| 变更类型 | 影响的文档位置 | 说明 |
|----------|--------------|------|
| 新增 API / 路由 | 根 markdown 路由清单、integration-guide、architecture 的 Routes 章节 | "四处都补"的起点 |
| 修改 API 签名 | integration-guide（示例+错误码）、architecture（如有接口契约） | 破坏性变更要标版本 |
| 新增 / 改名 / 删除 环境变量 | 根 markdown 环境变量表、runbook、下游 integration-guide | 运维和接入方都要知道 |
| 新增数据库表 / 改 schema | architecture 的 Data Model、根 markdown | 涉及迁移要标命令 |
| 改用户流程 | user flow 文档、README 示例、handoff | 外部可见的行为变化 |
| 新增大特性（跨多文件） | 以上全部 + architecture 新章节 + handoff 已完成清单 | 必须写架构层面怎么工作 |
| 改术语 / 命名约定 | glossary + 全局搜索替换 | 一处改，全文改 |
| 改媒体存储 / 素材根 | config `media.local_root` / `media.link_prefix`、tome / tome-wechat / tome-clip / lecture SKILL、README | 所有媒体必须在库根 `04-eagle-cache/`；禁止专题内 `assets/` / `attachments/` |
| 新增 / 整理文章 | `02-topics/<专题>/00-收集` 文件名序号、`index.md` wikilinks、其他笔记引用 | 所有媒体笔记统一 `00-收集`；序号按添加顺序升序；已有标题内序号用同号前缀；不建 `30-视频` / `30-图文` |
| 新增过程产物 / 报告 | `02-topics/<专题>/_meta/`、`00-收集` 只留编号文章 | progress / reports / scripts / 项目约定 / manifest 统一进 `_meta/`；过程产物有结果后清理，完成的 progress 归档 |
| 部署 / 基础设施变更 | runbook、deployment 章节 | 运维视角 |
| 改认证 / 授权方式 | integration-guide、runbook、security 文档 | 所有接入方受影响 |
| 性能优化（外部可见） | CHANGELOG、architecture（如有取舍说明） | 用户可感知的才写 |
| Bugfix（外部可见行为） | CHANGELOG | 修复了什么、影响范围 |
| 重构（无外部行为变化） | 通常不写，除非架构图过时 | 不是每次重构都要同步 |
| 依赖升级（破坏性） | README 安装步骤、runbook、integration-guide | 下游可能锁版本 |
| 删除废弃功能 | integration-guide（删）、architecture（标废弃）、CHANGELOG | 清理比追加难，要主动做 |
| 新增跨会话偏好 / 关键决策 | 库根 `03-memory/<主题>.md` + `03-memory/MEMORY.md`；`~/.claude/CLAUDE.md`（仅跨项目原则） | 一条一个事实；feedback/project 带 Why / How to apply；先汇总给 ink 确认一次 |

## 记忆层规则

| 问题 | 处理方式 |
|------|----------|
| 相对时间（"今天"、"昨天"、"最近"） | 转为绝对日期 `2026-04-29` |
| 过期事实 | 更新或删除，不要留着 |
| 重复记忆 | 合并为一条，删掉冗余 |
| 已完成待办 | 删除，或移到 handoff/CHANGELOG |
| 推翻的决策 | 删除旧决策，写新决策，不要并存 |
| 临时上下文 | 会话结束就删 |

## 跨项目检查清单

改完上游后，确认下游这些文档是否也要改：

- [ ] 下游项目的 integration-guide（SDK 版本、API 地址、调用方式）
- [ ] 下游项目的根 markdown（环境变量、依赖版本）
- [ ] 共享配置仓库（如果有）
- [ ] Auth / 认证相关文档（如果改了认证方式）
- [ ] 基础设施 / 部署文档（如果改了子域、端口、部署方式）

## 标准动作速记

新增一个能力（API、flow、特性）的标准动作是**四处都补**：

1. **integration-guide** — 教别人**怎么用**（curl / SDK 示例 / 错误码表）
2. **architecture** — 教别人**怎么工作**（数据流、状态机、设计取舍）
3. **runbook** — 教别人**怎么运维**（冒烟命令、故障排查、环境变量）
4. **handoff / CHANGELOG** — 记录**已完成**

结构化速查信息（API 速查表、环境变量表、术语表）**必须保持"所见即最新"**——看到不对就改，不要等。

## 知识库媒体根检查

- 规则：所有图片 / GIF / 音频 / 视频统一在 `<vault>/04-eagle-cache/`；`01-notes/`、`02-topics/` 下不得有 `assets/`、`attachments/`、局部 `eagle-cache/`。
- 检查：`python3 <skill>/scripts/check_media_root.py --vault "<库根>"`
- 发现分叉：先报告清单，按 `media.local_root` 迁移；迁移前备份，不自动删除原文件。

## 空目录与文章序号检查

- 空目录：`python3 <skill>/scripts/check_empty_dirs.py --vault "<库根>"`；确认后加 `--delete`。
- 文章序号：`python3 <skill>/scripts/article_numbering.py --vault "<库根>"`；`--apply` 改名并同步 wikilink。
- 顺序：优先用标题里的 `001：` / `马云013：` 序号；没有时按 `index.md` 顺序，再按文件创建时间。
- 专题布局：`python3 <skill>/scripts/check_topic_layout.py --vault "<库根>"`；视频/图文/文章笔记统一在 `00-收集`，不应有 `30-视频` / `30-图文` / `30-音频`。
- `_meta` 卫生：`python3 <skill>/scripts/check_meta_hygiene.py --vault "<库根>" --organize --clean --archive-completed`；非内容文件进 `_meta/`，过程产物清理，完成的 progress 归档。
