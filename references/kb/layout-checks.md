# 知识库结构检查（第 5–6 步）

> 适用于 Obsidian 知识库项目；没有知识库时跳过。

## 第五步：媒体根检查

```bash
python3 <skill>/scripts/check_media_root.py --vault "<库根>"
```

规则（ink 的硬约束）：

- 所有图片 / GIF / 音频 / 视频统一放 `<库根>/04-eagle-cache/`；
- 禁止 `02-topics/`、`01-notes/` 下出现 `assets/`、`attachments/`、局部 `eagle-cache/`；
- 笔记里的媒体链接统一 `![[04-eagle-cache/...]]`。

输出非 0 时，把清单写进「未处理」或按 `media.local_root` 做迁移；**不要自动删除原文件**，迁移前先备份。

## 第六步：空目录、文章序号、专题布局与过程产物

```bash
python3 <skill>/scripts/check_empty_dirs.py --vault "<库根>"
python3 <skill>/scripts/article_numbering.py --vault "<库根>"
python3 <skill>/scripts/check_topic_layout.py --vault "<库根>"
python3 <skill>/scripts/check_meta_hygiene.py --vault "<库根>" --organize --clean --archive-completed
```

规则：

- 空目录直接删；确认没有隐藏文件/占位文件后加 `--delete`。
- `02-topics/<专题>/00-收集/*.md` 的每篇文章都要有序号，且按添加顺序升序。
- 标题里已有 `001：` / `马云013：` 这类序号时，用**同号前缀**，不要按文件创建时间重排。
- 视频 / 图文 / 文章笔记统一放 `02-topics/<专题>/00-收集`；不要出现 `30-视频` / `30-图文` / `30-音频` 这类按媒体拆分的笔记目录。
- **非内容文件统一进 `_meta/`**：`progress.md`、`_ai-report.md`、`_dedup.md`、`scripts/`、`CLAUDE.md`、`manifest.json` 都不留在专题根或 `00-收集`。
- **过程产物有结果就清理**：`_distill-plan.json` / `_distill-results.json` / `*.tmp` / `*.log` / `*.bak` 用 `--clean` 删除；已完成的 `_meta/progress.md` 用 `--archive-completed` 归档到 `_meta/archive/`。
- `check_meta_hygiene.py` 的 `--organize` 会把遗漏的非内容文件移进 `_meta/`；neat-freak 在结果确认后直接跑这条命令。
- 序号脚本默认 dry-run；加 `--apply` 才改名并同步 wikilink（含表格里的 `\|` 转义）。
