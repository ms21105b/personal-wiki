# LLM-Wiki Agent V4 使用说明

这份文档说明如何使用当前 V4 版本的 `llm-wiki`，把 ChatGPT、Claude、DeepSeek、Kimi、豆包等大模型对话中的高价值内容整理进 Obsidian。

V4 的核心思路是：**完整原文可追溯，长对话变成 query，稳定知识进入 concepts，短知识点优先合并，首页由 overview/index 承担。**

推荐日常流程：

```text
llm-wiki -> /edit 或 /file 导入 -> r 审核 -> c 提交 -> 在 wiki/overview.md 或 wiki/index.md 阅读
```

## 1. V4 做什么

`llm-wiki` 是一个本地 CLI agent，用来整理你主动选择的大模型对话内容。

V4 会把内容整理到这些位置：

- `raw/sources/`：完整原始输入，保留 Markdown、表格、代码块和长对话。
- `wiki/queries/`：一次完整对话或一次文件导入的整理结果。
- `wiki/concepts/`：稳定概念、方法、技术和可复用知识。
- `wiki/comparisons/`：并列对比，例如 zero-shot vs few-shot。
- `wiki/synthesis/`：跨多次来源形成的综合判断。
- `wiki/entities/`：人物、组织、产品、模型、工具。
- `wiki/sources/`：来源摘要，链接 raw source。
- `.llm-wiki/inbox/`：V4 待审核内容和 actions。

V4 不做这些事：

- 不自动抓取浏览器里的完整聊天历史。
- 不自动读取你所有 ChatGPT 对话。
- 不跳过 review 直接改正式 wiki。
- 不静默重写旧页面正文；默认追加到 `## 补充与更新`。

## 2. 当前本机路径

项目目录：

```bash
cd "/Users/mars/Documents/New project/personal-wiki"
```

默认 Obsidian Vault：

```text
/Users/mars/Documents/Obsidian Vault
```

当前 AI Knowledge 目录：

```text
/Users/mars/Documents/Obsidian Vault/AI Knowledge
```

检查配置：

```bash
llm-wiki doctor
```

检查命令：

```bash
llm-wiki --help
```

V4 相关命令应包括：

```text
init-v4
migrate-v4
rebuild
ingest --v4
review --v4
commit --v4
```

## 3. 第一次初始化 V4

如果 Vault 还没有 V4 结构，运行：

```bash
llm-wiki init-v4 --vault "/Users/mars/Documents/Obsidian Vault"
```

它会创建：

```text
AI Knowledge/
├── purpose.md
├── schema.md
├── raw/
│   ├── sources/
│   └── assets/
├── wiki/
│   ├── overview.md
│   ├── index.md
│   ├── log.md
│   ├── queries/
│   ├── concepts/
│   ├── comparisons/
│   ├── synthesis/
│   ├── entities/
│   └── sources/
└── .llm-wiki/
    ├── inbox/
    └── history/
```

你的当前 Vault 已经清理为 V4 主结构，日常不需要再使用旧的 `Atomic/`、`Packs/`、`Topics/`。

## 4. 最快日常用法

启动交互模式：

```bash
llm-wiki
```

选择你的 Vault 后，常用指令如下：

```text
/edit        打开临时 Markdown，适合整段 ChatGPT/Claude/DeepSeek 对话
/file PATH   从已有 .md/.txt 文件导入
/i           输入短知识点，优先合并到已有 wiki 页面
r            review 本次会话 pending
ra           review 当前 Vault 全部 pending
c            commit 本次会话 pending
ca           commit 当前 Vault 全部 pending
vault        切换 Vault
doctor       检查配置和依赖
help         查看帮助
q            退出
```

一句话记忆：

```text
长内容用 /edit 或 /file，短知识点用 /i，看结果用 r，确认入库用 c。
```

## 5. 整理完整对话

推荐用 `/edit`。

在 `llm-wiki` shell 中输入：

```text
/edit
```

系统会打开一个临时 Markdown 文件。你把完整对话粘进去，保存并关闭编辑器。

适合 `/edit` 的内容：

- 完整 ChatGPT 回答。
- 带 Markdown 表格的解释。
- 带代码块的长回复。
- 多轮对话总结。
- 不适合直接粘到终端的大段文本。

整理完成后：

```text
r
c
y
```

提交后通常会生成或更新：

```text
AI Knowledge/raw/sources/
AI Knowledge/wiki/queries/
AI Knowledge/wiki/sources/
AI Knowledge/wiki/overview.md
AI Knowledge/wiki/index.md
```

## 6. 从文件导入

如果你已经把对话保存为 Markdown 或 txt 文件，用 `/file`。

示例：

```text
/file /Users/mars/Desktop/chat.md
```

然后：

```text
r
c
y
```

命令行模式也可以：

```bash
llm-wiki ingest --v4 \
  --vault "/Users/mars/Documents/Obsidian Vault" \
  --input-file "/Users/mars/Desktop/chat.md" \
  --platform chatgpt \
  --model gpt-4o
```

审核：

```bash
llm-wiki review --v4 --vault "/Users/mars/Documents/Obsidian Vault"
```

提交全部 pending：

```bash
llm-wiki commit --v4 --vault "/Users/mars/Documents/Obsidian Vault" --all
```

## 7. 输入短知识点

短知识点用 `/i`。

```text
/i
```

输入内容后，用：

```text
/done
```

取消本次输入：

```text
/cancel
```

V4 会优先尝试把短内容合并到已有页面，例如：

```text
wiki/concepts/
wiki/comparisons/
wiki/synthesis/
wiki/entities/
```

如果只有一个高置信目标，它会生成 append action。commit 后内容会追加到目标页的：

```text
## 补充与更新
```

这样可以减少零碎小 note。

命令行短输入：

```bash
llm-wiki ingest --v4 --short \
  --vault "/Users/mars/Documents/Obsidian Vault" \
  --input-file "/Users/mars/Desktop/short.md" \
  --platform chatgpt \
  --model gpt-4o
```

## 8. Review 和 Commit

交互模式里：

```text
r    查看本次会话 pending
ra   查看当前 Vault 所有 pending
c    提交本次会话 pending
ca   提交当前 Vault 全部 pending
```

命令行查看 pending：

```bash
llm-wiki review --v4 --vault "/Users/mars/Documents/Obsidian Vault"
```

JSON 输出：

```bash
llm-wiki review --v4 --vault "/Users/mars/Documents/Obsidian Vault" --json
```

按 ID 提交：

```bash
llm-wiki commit --v4 \
  --vault "/Users/mars/Documents/Obsidian Vault" \
  --ids 1,2
```

提交全部：

```bash
llm-wiki commit --v4 \
  --vault "/Users/mars/Documents/Obsidian Vault" \
  --all
```

## 9. 阅读整理结果

V4 的主要入口是：

```text
AI Knowledge/wiki/overview.md
AI Knowledge/wiki/index.md
```

`overview.md` 用来看当前知识地图：

- 最近整理。
- 核心概念。
- 对比与综合。
- 开放问题。

`index.md` 是完整目录：

- Queries
- Concepts
- Comparisons
- Synthesis
- Entities
- Sources

如果你觉得 overview/index 没刷新，可以运行：

```bash
llm-wiki rebuild --vault "/Users/mars/Documents/Obsidian Vault"
```

## 10. V4 目录解释

当前应保留的结构：

```text
AI Knowledge/
├── purpose.md
├── schema.md
├── AI 知识整理.base
├── .llm-wiki/
├── raw/
└── wiki/
```

不要再把下面这些旧目录作为日常入口：

```text
Atomic/
Packs/
Sources/
Topics/
_Inbox/
```

这些是 V3 时代结构。你的 Vault 已经清理过，V4 正常使用不需要它们。

## 11. 从 V3 迁移

如果以后另一个 Vault 还保留 V3 结构，先 dry run：

```bash
llm-wiki migrate-v4 \
  --vault "/path/to/Vault" \
  --dry-run
```

确认后再 apply：

```bash
llm-wiki migrate-v4 \
  --vault "/path/to/Vault" \
  --apply
```

迁移规则：

```text
Packs/       -> wiki/queries/
Atomic/      -> wiki/concepts/
Sources/     -> raw/sources/ + wiki/sources/
Topics/      -> 不作为 V4 主结构使用
```

V4 migration 默认复制旧文件，不删除旧数据。你的当前 Vault 已经手动清理了 V3 残留，所以日常不需要再跑迁移。

## 12. 配置模型

查看配置：

```bash
llm-wiki doctor
```

DeepSeek 示例：

```bash
llm-wiki config \
  --api-key '${ENV:DEEPSEEK_API_KEY}' \
  --model deepseek-v4-flash \
  --base-url https://api.deepseek.com/v1 \
  --vault "/Users/mars/Documents/Obsidian Vault"
```

也可以使用 preset：

```bash
llm-wiki config --preset deepseek --vault "/Users/mars/Documents/Obsidian Vault"
llm-wiki config --preset openai --vault "/Users/mars/Documents/Obsidian Vault"
llm-wiki config --preset kimi --vault "/Users/mars/Documents/Obsidian Vault"
llm-wiki config --preset doubao --vault "/Users/mars/Documents/Obsidian Vault"
```

不要把真实 API key 写进文档或 GitHub。推荐使用环境变量。

## 13. 常见问题

### 终端粘贴长 Markdown 很危险怎么办？

用 `/edit`，不要直接把大段表格、代码块、shell 命令粘进终端。

### 整理后我应该打开哪里？

优先打开：

```text
AI Knowledge/wiki/overview.md
```

需要完整目录时打开：

```text
AI Knowledge/wiki/index.md
```

### 为什么短内容没有生成新 note？

这是 V4 的目标。短知识点优先变成 append action，合并到已有页面，避免碎片化。

### `.llm-wiki/inbox/` 里有东西可以删吗？

不要手动删。它是 pending 区。先用：

```bash
llm-wiki review --v4 --vault "/Users/mars/Documents/Obsidian Vault"
```

确认后用 commit。

### raw/sources 可以删吗？

不建议。这里保存完整原文，是可追溯性的根。

### 旧的 V1/V2/V3 CLI 还能用吗？

代码仍保留兼容命令，但日常建议统一使用 V4：

```bash
llm-wiki ingest --v4 ...
llm-wiki review --v4 ...
llm-wiki commit --v4 ...
```

旧的非 V4 `ingest/review/commit` 只建议用于调试或旧脚本兼容。

## 14. 推荐工作习惯

- 完整对话：用 `/edit`。
- 已保存文件：用 `/file PATH`。
- 一两句话知识点：用 `/i`。
- 每次 commit 前先 `r` 看一下。
- 不要把所有聊天都入库，只整理以后会复用的内容。
- 多看 `wiki/overview.md`，少从文件夹里随机翻。
- 如果页面变乱，先整理 `concepts/` 和 `synthesis/`，不要继续增加碎片。

最短流程：

```text
llm-wiki
/edit
r
c
y
q
```
