# LLM-Wiki Agent V5 使用说明

这份文档说明如何使用当前 V5 版本的 `llm-wiki`，把 ChatGPT、Claude、DeepSeek、Kimi、豆包等大模型对话整理成 Obsidian 里的个人 wiki。

V5 的核心变化是：**不只写入，还要可读、可审、可追溯。**
它继续使用 V4 的 `raw -> query -> action -> wiki page` 结构，但增强了 review 展示、wiki 页面质量、source 反链、首页导航和 slug 健康检查。

推荐日常流程：

```text
llm-wiki -> /edit 或 /file -> r 审核 -> c 提交 -> 读 wiki/overview.md
```

## 1. V5 会写到哪里

你的默认 Vault：

```text
/Users/mars/Documents/Obsidian Vault
```

主要目录：

```text
AI Knowledge/
├── purpose.md
├── schema.md
├── raw/sources/          # 完整原始输入
├── wiki/
│   ├── overview.md       # 日常阅读首页
│   ├── index.md          # 全量目录
│   ├── log.md            # commit 记录
│   ├── queries/          # 一次完整导入的整理结果
│   ├── concepts/         # 稳定概念和方法
│   ├── comparisons/      # 对比
│   ├── synthesis/        # 综合判断
│   ├── entities/         # 人物、产品、组织、模型、工具
│   └── sources/          # source 摘要和反链地图
└── .llm-wiki/inbox/      # 待审核 query/actions
```

最常读的入口：

```text
AI Knowledge/wiki/overview.md
AI Knowledge/wiki/index.md
```

## 2. 第一次或重建结构

进入项目目录：

```bash
cd "/Users/mars/Documents/New project/personal-wiki"
```

初始化：

```bash
llm-wiki init-v4 --vault "/Users/mars/Documents/Obsidian Vault"
```

虽然命令名仍叫 `init-v4`，但它创建的是 V5 继续沿用的 project-wiki 目录结构。

检查配置：

```bash
llm-wiki doctor
```

检查 V5 wiki 质量：

```bash
llm-wiki health --vault "/Users/mars/Documents/Obsidian Vault"
```

## 3. 最快日常用法

启动：

```bash
llm-wiki
```

启动后会列出配置中的 Vault，以及本机扫描/Spotlight 发现到的 Obsidian Vault。在真实终端里可以用 `↑` / `↓` 选择，也可以输入数字编号，然后按 `Enter` 确认；非交互环境仍然可以输入数字或完整路径。

常用指令：

```text
/edit        打开临时 Markdown，适合整段长对话
/file PATH   导入已有 .md 或 .txt 文件
/i           输入短知识点，优先追加到已有页面
r            只审核本次会话新增 pending
ra           审核当前 Vault 全部 pending
c            提交本次会话 pending
ca           提交当前 Vault 全部 pending
doctor       检查配置和依赖
vault        切换 Vault
q            退出
```

一句话记忆：

```text
长内容 /edit，已有文件 /file，短补充 /i，先 r 看清楚，再 c 入库。
```

## 4. 整理完整 ChatGPT 对话

在 shell 中输入：

```text
/edit
```

系统会打开临时 Markdown 文件。把完整对话粘进去，保存并关闭编辑器。

适合 `/edit` 的内容：

- 长 ChatGPT/Claude/DeepSeek 回答。
- 带 Markdown 表格的回答。
- 带代码块的技术说明。
- 多轮对话总结。
- 不适合直接粘进终端的大段文本。

然后：

```text
r
c
y
```

V5 会生成：

- `raw/sources/`：完整原文。
- `wiki/queries/`：本次对话的整理记录。
- `.llm-wiki/inbox/actions/`：待审核的新建或追加建议。
- commit 后正式进入 `wiki/concepts/`、`wiki/synthesis/` 等页面。

## 5. 从文件导入

如果你已经把内容保存为文件：

```text
/file /Users/mars/Desktop/chat.md
```

再执行：

```text
r
c
y
```

命令行模式：

```bash
llm-wiki ingest --v4 \
  --vault "/Users/mars/Documents/Obsidian Vault" \
  --input-file "/Users/mars/Desktop/chat.md" \
  --platform chatgpt \
  --model gpt-4o
```

## 6. 输入短知识点

短内容用：

```text
/i
```

输入后用：

```text
/done
```

取消：

```text
/cancel
```

V5 会优先查找已有正式 wiki 页面。如果有唯一高置信匹配，会生成 `append` action；如果没有，就生成 `create` action。提交时，append 只写入目标页的：

```text
## 补充与更新
```

不会静默重写旧正文。

## 7. 如何审核

交互模式中：

```text
r
```

只看本次会话新增内容。

```text
ra
```

查看所有历史 pending。

CLI：

```bash
llm-wiki review --v4 --vault "/Users/mars/Documents/Obsidian Vault"
```

V5 review 会按 source 分组，让你看到：

- 这次导入的 query 是什么。
- 哪些页面会被创建。
- 哪些旧页面会被追加。
- 每条 action 的置信度。
- 是否有 quality warnings。

如果看到 `meta-instruction`、`empty-definition`、`empty-scenarios` 等高风险 warning，commit 会默认阻止，避免把低质量内容写进正式 wiki。

## 8. 如何提交

交互模式：

```text
c
y
```

提交本次会话 pending。

```text
ca
y
```

提交当前 Vault 全部 pending，适合清理历史待审核内容。

CLI：

```bash
llm-wiki commit --v4 --vault "/Users/mars/Documents/Obsidian Vault" --all
```

提交后会更新：

- `wiki/overview.md`
- `wiki/index.md`
- `wiki/sources/`
- `wiki/log.md`
- `AI 知识整理.base`

## 9. 读哪里

日常阅读从这里开始：

```text
AI Knowledge/wiki/overview.md
```

它会展示：

- 最近整理。
- 核心主线。
- 对比与综合。
- 最近更新来源。
- 开放问题。

查全量目录：

```text
AI Knowledge/wiki/index.md
```

追溯来源：

```text
AI Knowledge/wiki/sources/
AI Knowledge/raw/sources/
```

`wiki/sources/{id}.md` 会列出该 source 贡献了哪些 query、concept、synthesis 等页面；`raw/sources/{id}.md` 保留完整原文。

## 10. 健康检查和 slug 修复

检查当前 wiki：

```bash
llm-wiki health --vault "/Users/mars/Documents/Obsidian Vault"
```

输出内容包括：

- 不可读 slug，例如 `u5de5-u5177...`。
- 空章节页面。
- 缺少 source 链接的正式页面。
- 没有反链的 source summary。

机器可读：

```bash
llm-wiki health --vault "/Users/mars/Documents/Obsidian Vault" --json
```

预览 slug 修复：

```bash
llm-wiki rebuild --vault "/Users/mars/Documents/Obsidian Vault" --slugs --json
```

确认无误后应用：

```bash
llm-wiki rebuild --vault "/Users/mars/Documents/Obsidian Vault" --slugs --apply
```

默认是 dry-run，只有加 `--apply` 才会重命名文件并修复 wiki links。

## 11. 重建索引

如果你手动改了 wiki 页面，可以运行：

```bash
llm-wiki rebuild --vault "/Users/mars/Documents/Obsidian Vault"
```

它会重建 overview、index、source summaries 和 Base 文件。

## 12. 常见问题

### `/edit` 打开后终端没反应

这是正常的。`llm-wiki` 正在等待编辑器关闭。你需要在打开的 Markdown 文件里粘贴内容，保存，然后关闭窗口，终端才会继续处理。

### 为什么 commit 被阻止

通常是 action 有 high-risk quality warning，例如：

- 正文是 “Create a new concept page...” 这类元指令。
- 新建页面关键章节为空。
- 内容太短。

这类内容应该先重新 ingest 或手动修正 pending action。

### 为什么仍然有 `--v4`

V5 沿用 V4 的目录和命令 flag。可以理解为：`--v4` 代表 project-wiki 工作流，V5 是该工作流的质量升级版。

### 旧的 Atomic/Packs/Topics 还用吗

日常不用。当前主结构是：

```text
raw/
wiki/
.llm-wiki/
```

旧目录只为兼容历史迁移或旧脚本保留。

## 13. 实用习惯

- 一次导入一个完整问题或主题，不要把完全无关的多段对话混在一起。
- 长对话优先 `/edit`，不要直接粘终端。
- `r` 时重点看 action 是 `create` 还是 `append`。
- 提交后先读 `overview.md`，再进入具体 concept。
- 每隔一段时间跑一次 `health`，清理空章节和不可读 slug。
