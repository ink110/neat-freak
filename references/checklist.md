# 自检清单

改完后逐条检查。哪条打不了勾，回去补。

- [ ] 第一步列出的每个文件，都判断了“不用改”或“已改”
- [ ] 记忆索引（若有）里的每个链接指向存在的文件
- [ ] 每个记忆文件的 description 和内容对得上
- [ ] 记忆之间没有互相矛盾
- [ ] CLAUDE.md / AGENTS.md 里提到的路径 / 命令 / 工具 / 环境变量在代码中真实存在
- [ ] README 的安装 / 运行步骤跟代码一致
- [ ] 新增 API 路由：**在 integration-guide 和 architecture 都出现了**
- [ ] 新增环境变量：**在 runbook 和项目根 markdown 都出现了**
- [ ] 新增数据库表：**在 architecture 的 Data Model 和项目根 markdown 都出现了**
- [ ] 跨项目影响：下游项目的 docs 也跟着改了
- [ ] 没有相对时间遗留（`grep -E "今天|昨天|刚刚|最近|上周|today|yesterday|recently"` 清零）
- [ ] 媒体根检查通过：库根 `04-eagle-cache/` 之外没有媒体，笔记没有 `assets/` / `attachments/` 链接
- [ ] 没有空目录（`check_empty_dirs.py` 通过）
- [ ] 每个专题 `00-收集` 的文章都有升序序号，且与添加顺序一致（`article_numbering.py` 通过）
- [ ] 没有 `30-视频` / `30-图文` / `30-音频` 这类按媒体拆分的笔记目录（`check_topic_layout.py` 通过）
- [ ] 非内容文件都在 `_meta/`，过程产物已清理或归档（`check_meta_hygiene.py` 通过）
- [ ] 近期对话中的关键偏好 / 决策已提炼进 `03-memory/`，更新 `MEMORY.md`，并重跑 `build_memory_index.py` 刷新 `00-索引.md`
- [ ] 每个专题的中枢页已排查，缺失条目已追加（`hub_gaps.py` 通过）
- [ ] 全局规则已审查；有建议先给 ink 确认，未擅自改
