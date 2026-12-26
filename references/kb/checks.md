# 检查项目录

默认检查本地链接与媒体，按需检查指定目录或 Skill。先看[规则选择](profiles.md)，再核对报告中的代码。

## 通用与自定义检查

| 代码 | 级别 | 要核对的内容 |
| --- | --- | --- |
| `VAULT_MISSING` | 错误 | 库根是否存在，路径是否正确 |
| `UNREADABLE` | 错误 | 笔记编码、目录或文件读取权限 |
| `LINK_BROKEN_CONTENT` | 警告 | Markdown 行内链接或双链指向的文件是否移动或改名 |
| `MEDIA_MISSING` | 错误 | 图片或嵌入文件是否能在库内找到 |
| `REQUIRED_DIR_MISSING` / `REQUIRED_FILE_MISSING` | 错误 | Ink Node 或自定义规则指定的目录和文件是否存在 |
| `UNEXPECTED_TOP_LEVEL` | 警告 | 在 Ink Node 或旧版 Ink 规则下发现额外的顶层目录 |
| `SKILL_FORMAT` / `SKILL_VERSIONS` / `SKILL_TRIGGERS` | 依问题而定 | 按需检查入口格式、多个安装版本和触发歧义 |

报告里的 `line` 从文件第 1 行算起，包含文件头和空行。待办保留所有错误与警告。只做检查时不修改文件。

## 旧版 Ink 规则

下列细项针对 `--profile ink-legacy`。修复建议只供核对，实际写入需符合任务授权与项目约定。

## 结构

| code | 默认 | 含义 | 修复策略 |
| --- | --- | --- | --- |
| `VAULT_MISSING` | 🔴 | 库根不存在 | 检查 `--vault` 或环境变量 `INK_VAULT` |
| `RULE_DOC_MISSING` | 🔴 | `07_meta/结构约定.md` 或 `03-memory/MEMORY.md` 缺失 | 恢复；schema 先行 |
| `CLAUDE_SYMLINK_BROKEN` | 🔴 | `07_meta/CLAUDE.md` symlink 指向不存在 | 重建到 `~/.claude/CLAUDE.md` |
| `PROJECT_CLAUDE_MISSING` | 🔴 | 库根 `CLAUDE.md` 缺失 | 建项目入口：目录路由 / 硬规则 / `@03-memory/MEMORY.md` |
| `UNEXPECTED_TOP_LEVEL` | 🟡 | 顶层出现约定外目录 | 新需求优先做 `02-topics/` 专题；确实要加先改 schema |
| `DS_STORE` | 🔵 | macOS 垃圾文件 | 可删 |
| `TOPIC_TYPE_UNKNOWN` | 🟡 | 专题不符合 A/B/C 任一模板 | 选一种模板，不要混搭 |
| `TOPIC_NO_HUB` | 🔴 | 没有 index / 导读 / progress | 建中枢页并登记现有内容 |
| `TOPIC_NO_INDEX` | 🟡 | 只有 `_meta/progress.md`，没有 `index.md` | 补 index；progress 只记录进度，不替代中枢 |
| `COLLECT_NOT_FLAT` | 🟡 | `00-收集/` 下出现非隔离区子目录 | 收集类必须平铺；只允许 `_duplicates-YYYYMMDD/` |
| `EMPTY_DIR` | 🔵 | 空目录 | 确认无用后删除（删除需 ink 确认） |

## 中枢与索引

| code | 默认 | 含义 | 修复策略 |
| --- | --- | --- | --- |
| `HUB_UNLISTED` | 🔴（A/B）/ 🔵（成书） | `00-收集/` 有内容但中枢没登记 | 把未登记条目补进中枢页；只追加，不改已有内容 |
| `HUB_UNLISTED_EXTERNAL` | 🟡 | `00-收集-外部/` 有内容但中枢没登记 | 在「外部素材」区补登记 |
| `HUB_LINK_BROKEN` | 🟡 | 中枢页链接指向不存在的文件 | 先确认是改名还是删除；改名后同步 |
| `HUB_GENERATED_BLOCK_UNBALANCED` | 🔴 | `<!-- xxx:start -->` 与 `:end` 不配对 | 不手改标记；重跑对应采集工具 |
| `PORTRAIT_MISSING` | 🔴 | 人物专题没有 `*思维操作系统*.md` | 先产出画像 v1，再写输出 |
| `PORTRAIT_NO_MOVABLE_SKILLS` | 🟡 | 画像 frontmatter 缺 `movable-skills` | 补最硬的可迁移技能，作为跨人物索引 |
| `PORTRAIT_NO_HONEST_BOUNDARY` | 🟡 | 画像缺「诚实边界」章节 | 写明语料来源、缺哪些外部验证、不能证明什么 |
| `PORTRAIT_NO_APPENDIX` | 🔵 | 最新画像没有「未证实清单」 | 外源结论必须区分实锤 / 指控 / 传闻 |
| `RESEARCH_COVERAGE_GAP` | 🟡 | `10-画像/_调研/` 的分片没有覆盖全部收集集号 | 补做分片提炼；若最新画像直接读了全量，在专题 `_meta/audit-exceptions.json` 写 `research_coverage_gap` 登记为例外 |
| `EXCEPTION_REGISTERED` | 🔵 | 该专题已有 `_meta/audit-exceptions.json` 登记例外 | 无需处理；复核画像是否引用了未覆盖集号 |

## 内容完整性

| code | 默认 | 含义 | 修复策略 |
| --- | --- | --- | --- |
| `TRIPLET_MISSING` | 🔴 | raw / 蒸馏稿 / meta 三件套缺一件 | 补齐；raw 和 meta 只增不改 |
| `RAW_COVERAGE` | 🔵 | 有集号稿但没有同名 `{标题}_raw.txt` | 在中枢「原始素材」区标注；要逐字引用再补同名 raw |
| `EPISODE_GAP` | 🟡 | 集号有缺口，且 `_coverage.md` 的 `缺号：[]` 没列出 | 补采或补蒸馏；在 `_coverage.md` 的 `缺号：[]` 登记原因，脚本会自动消警 |
| `EPISODE_DUPLICATE` | 🔵 | 同一集号出现多次 | 确认是否重复上传；在 `_coverage.md` 记录 |
| `NAMING_OUTLIER` | 🟡 | 文件名不符合本专题主流命名 | 改名并同步 wikilink；历史例外在 schema 登记 |
| `COVERAGE_STALE` | 🟡 | `_coverage.md` 生成日期早于目录最新文件 7 天以上 | 重跑采集工具；或手动补新增条目 |
| `DUP_QUARANTINE` | 🔵（<30 天）/ 🟡（更久） | 去重隔离区文件数与年龄 | 确认无用后再删；删除必须 ink 确认 |

## 链接与媒体

| code | 默认 | 含义 | 修复策略 |
| --- | --- | --- | --- |
| `LINK_BROKEN_CONTENT` | 🟡 | 正文 Markdown 行内链接或双链指向不存在的文件 | 确认改名 / 删除；改名后全库同步 |
| `LINK_BROKEN_AUTHOR` | 🔵 | `[[作者名]]` 没有作者页（按作者聚合） | 不需要作者页可忽略；要跨文章聚合就建作者档案 |
| `MEDIA_MISSING` | 🔴 | 内嵌图片 / 视频不存在 | 恢复文件或改纯文字；`eagle-cache` 副本可由插件重建 |

## Frontmatter 与标签

| code | 默认 | 含义 | 修复策略 |
| --- | --- | --- | --- |
| `FM_MISSING` | 🟡（成书 / 输出降 🔵） | 内容文件缺 frontmatter | 补最小 frontmatter；外部素材按 schema 本来就没有 frontmatter，不报 |
| `FM_KEY_MISSING` | 🟡 | 缺 `title` / `source` / `created` | 按类型补键 |
| `FM_BAD_DATE` | 🟡 | 日期不是 `YYYY-MM-DD` | 统一绝对日期；注意 `published: created:` 这类粘行 |
| `TAG_MISSING` | 🟡 | 收集稿没有 tags | 按受控词表补 |
| `TAG_UNKNOWN` | 🔵 | 标签不在受控词表 | 先查 `07_meta/复刻指南.md` 第九节；真不够再加，并同步该表（或建 `07_meta/audit-vocab.txt`） |

## 记忆

| code | 默认 | 含义 | 修复策略 |
| --- | --- | --- | --- |
| `MEM_NOT_INDEXED` | 🟡 | `03-memory/*.md` 没进 `MEMORY.md` | 索引补一行：`- [[文件名]] — 一句话钩子` |
| `MEM_INDEX_BROKEN` | 🟡 | `MEMORY.md` 链接没有对应文件 | 补文件或删索引行 |
| `MEM_FM_MISSING` | 🔴 | 记忆缺 `name` / `description` / `type` | 补三字段 |
| `MEM_BAD_TYPE` | 🟡 | `type` 不在 user/feedback/project/reference | 改成四类之一 |
| `MEM_RELATIVE_TIME` | 🔵 | 记忆出现「今天 / 最近」等 | 改绝对日期；若是引用内容则保留 |

## 排版

> 排版规则的目标是手机（微信读书）阅读。**原文剪藏保留原样**，所以 `00-收集/`、`00-收集-外部/` 的排版问题降为 🔵。

| code | 默认 | 含义 | 修复策略 |
| --- | --- | --- | --- |
| `TYPO_CORNER` | 🟡（原文 🔵） | 使用禁用符号 `『』` | 自制内容改用 `「」` 并列或改述 |
| `TYPO_NESTED` | 🟡（原文 🔵） | `（【】）` 括号嵌套 | 拆开；括号内禁止 `【】` |
| `TYPO_DASH` | 🔵 | 一行出现多处 `——` | 一行最多一个 |
| `TYPO_LABEL_SAME_LINE` | 🟡（原文 🔵） | `**背景** 正文` 同行 | 标签独占一行，内容另起一行 |
| `TYPO_INLINE_BOLD` | 🔵 | 画像 / 输出句中使用加粗 | 句中强调改用 `【】`；加粗只做行首标签 |

## 结构演进

| code | 默认 | 含义 | 修复策略 |
| --- | --- | --- | --- |
| `SCHEMA_TOPIC_UNREGISTERED` | 🟡 | 专题存在但 `07_meta/结构约定.md` 没登记 | 先改 schema，再改实践 |
| `SCHEMA_LOCATION_DIVERGENCE` | 🟡 | 专题形态的目录在 `01-notes/` 下 | 确认是历史位置还是误放；移入 `02-topics/` 或登记为例外 |

## 扩展检查项

新增检查时，保持三件事一致：
1. `audit.py` 里 `self.add(code, severity, path, detail, suggestion)`；
2. 本文件的表格；
3. SKILL.md 里不需要逐项列，但要在报告标签 `labels` 里补中文名（`human_report` 函数）。
