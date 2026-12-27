[![Neat Freak · 找出大文件，收好小零碎。点击试着整理 24 张截图。](docs/media/cover.png)](https://ink110.github.io/ink110/try/neat-freak/)

<p align="center">
  <a href="https://ink110.github.io/ink110/try/neat-freak/"><strong>试着整理 24 张截图 ↗</strong></a> ·
  <a href="https://ink110.github.io/ink110/try/neat-freak/video/">看 32 秒演示</a> ·
  <a href="references/getting-started.md#安装与使用">在我的 Mac 上使用</a>
</p>

# Neat Freak

**剪完一支短片，桌面还剩 32 项。原片、截图、缓存，先动哪一份？**

Neat Freak 是一款整理 Mac 文件的 AI 技能。它把你指定的文件夹做成一页报告，告诉你哪些东西占空间、哪些能放在一起、旧项目当初是做什么的。你来决定保留、归档或清理。

## 先把桌面从 32 项变成 8 项

[打开海岛短片示例](https://ink110.github.io/ink110/try/neat-freak/)，点「一键归类 24 项」，给文件夹改个名字，再点「24 项加入整理方案」。按这个方案，挑封面时截的 24 张图会归入「文稿」下的新文件夹，桌面预计只剩 8 项。想留几张在桌面？加入方案前展开列表，取消勾选就行。

**网页可以直接试。** 示例只用虚构数据，不读取你的电脑，刷新就能重来。整理自己的文件需要在 Mac 本机运行，见[安装与使用](references/getting-started.md#安装与使用)。

[![模拟报告。最大占用是 18.60 GiB 的原片，可清理的是 4.20 GiB 的缓存。右侧显示归类前后的桌面数量。](docs/media/report.png)](https://ink110.github.io/ink110/try/neat-freak/)

## 要腾空间，先分清原片和缓存

最占地方的是 **18.60 GiB 原片**，剪辑工程还要用它。**4.20 GiB 预览缓存**可以重新生成，确认不用后才适合清理。点「加入清理方案」再看右上角的整理方案，核对选中的是哪一份。

![示例中的交付版已标记保留，预览缓存待移到废纸篓。两项均未执行。](docs/media/decisions.png)

**标红的「过程产物」也可能是你还要用的源稿。** 项目里有代码仓库或未提交的修改时，先读影响提示。点「自主清理」，可以选整个项目，也可以只选已列出的版本。

## 在你的 Mac 上怎么用

在 Codex 或 Claude Code 中[安装 Neat Freak](references/getting-started.md#安装与使用)，向助手发一句话。也可以用 Python 3.9 或更高版本[直接生成报告](references/getting-started.md#自己生成文件报告)。

> 用 Neat Freak 体检我的桌面和下载目录，先找最占空间的项目，再把数量最多的散文件分组。给我一份可操作的报告，先别动文件。

体检只读原件。拿到报告后，你可以分三步整理。

1. **选择。** 在本机报告目录双击 `启动整理.command`，给文件标记保留、归档或清理。直接打开 HTML 可以离线预览和拟定方案。
2. **核对。** 点「核验并预览」查看原位置和去向。文件变了，先看差异，再点「一键重新核验」。之前的选择会保留。
3. **执行。** 输入页面提示的确认文字再执行。成功处理的项目会从报告移除。建议先移到废纸篓，清空前仍占空间。永久删除必须单独选择，无法撤销。

报告、草稿和操作记录保存在本机，可能包含私人路径和预览，请妥善保管。

---

[安装与使用](references/getting-started.md#安装与使用) · [文件体检](references/getting-started.md#文件体检) · [查 Obsidian 断链和缺图](references/getting-started.md#知识库体检) · [查重复技能](references/getting-started.md#技能体检) · [Skill 说明](SKILL.md)

[Ink 的作品](https://ink110.github.io/ink110/#neat-freak) · [MIT License](LICENSE) · [Figtree 字体](scripts/review_ui/vendor/OFL.txt) · [GSAP](https://gsap.com/)
