# LLM-Wiki Agent 使用说明

本文档说明如何在日常工作中使用 `llm-wiki` agent，把 ChatGPT、DeepSeek、Claude、Kimi、豆包等大模型对话中的高价值内容整理进 Obsidian Vault。

当前推荐工作流：

```text
选择有价值片段 -> ingest 写入 _Inbox -> review 审核 -> commit 进入正式知识库 -> 在 Obsidian 中浏览和维护
```

V4 推荐工作流：

```text
init-v4 初始化结构 -> /edit 或 /file 导入长对话 -> review V4 query/action -> commit -> overview/index 自动更新
```

V4 的核心变化是：长内容优先进入 `wiki/queries/`，短知识点优先合并进 `wiki/concepts/`、`wiki/comparisons/` 或 `wiki/synthesis/`，完整原文保存在 `raw/sources/`。

## 1. 这个 Agent 做什么

`llm-wiki` 是一个本地命令行工具，用于把你主动选择的大模型对话片段整理成 Obsidian Markdown 知识库。

它的核心原则：

- 保存完整原始来源，方便以后追溯。
- 把有价值内容编译成原子笔记，方便复用。
- 先进入 `_Inbox`，审核后才进入正式知识区。
- 不静默覆盖旧笔记。
- 生成 Obsidian 可用的 wikilink、topic page、index 和 Base 文件。

它不会做这些事：

- 不自动抓取完整聊天历史。
- 不读取浏览器里的所有对话。
- 不自动替你判断所有聊天内容都值得入库。
- 不在未审核时改写正式知识库。

## 2. 当前本机配置

当前项目目录：

```bash
cd "/Users/mars/Documents/New project/personal-wiki"
```

当前默认 Obsidian Vault：

```text
/Users/mars/Documents/Obsidian Vault
```

当前已配置的模型服务：

```text
Provider: DeepSeek
Base URL: https://api.deepseek.com/v1
Model: deepseek-v4-flash
```

注意：不要把 API key 写进文档、聊天记录或 GitHub。当前 key 已写入本机配置文件：

```text
~/.llm-wiki/config.toml
```

如果要检查配置状态，运行：

```bash
llm-wiki doctor
```

正常情况下应看到：

```text
API key: set
Model: deepseek-v4-flash
Base URL: https://api.deepseek.com/v1
Default vault: /Users/mars/Documents/Obsidian Vault
Vaults:
- /Users/mars/Documents/Obsidian Vault: ok
```

## 3. 安装和更新

进入项目目录：

```bash
cd "/Users/mars/Documents/New project/personal-wiki"
```

安装为本地可编辑命令：

```bash
/opt/anaconda3/bin/python3 -m pip install -e .
```

检查命令是否可用：

```bash
llm-wiki --help
```

你应该看到这些命令：

```text
config
doctor
vaults
ingest
review
commit
```

## 4. 找到 Obsidian Vault

列出可识别的 Vault：

```bash
llm-wiki vaults
```

如果没有找到，可以指定扫描目录：

```bash
llm-wiki vaults --root ~/Documents --max-depth 4
```

当前已验证可用的 Vault 包括：

```text
/Users/mars/Documents/Obsidian Vault
/Users/mars/Documents/数学基础
/Users/mars/Documents/研一/研一下/高宏2/高级宏观
/Users/mars/Documents/研一/经济学方法
```

## 5. 配置模型和默认 Vault

### 5.1 推荐配置：DeepSeek v4 flash

如果要重新配置 DeepSeek，推荐使用 API 支持的正式模型名：

```bash
llm-wiki config \
  --api-key '${ENV:DEEPSEEK_API_KEY}' \
  --model deepseek-v4-flash \
  --base-url https://api.deepseek.com/v1 \
  --vault "/Users/mars/Documents/Obsidian Vault"
```

然后在 shell 里设置环境变量：

```bash
export DEEPSEEK_API_KEY="你的 DeepSeek API key"
```

如果你已经把 key 写入 `~/.llm-wiki/config.toml`，也可以直接运行：

```bash
llm-wiki doctor
```

确认 `API key: set`。

### 5.2 其他 provider preset

OpenAI：

```bash
llm-wiki config --preset openai --vault "/Users/mars/Documents/Obsidian Vault"
```

DeepSeek 默认 preset：

```bash
llm-wiki config --preset deepseek --vault "/Users/mars/Documents/Obsidian Vault"
```

Kimi：

```bash
llm-wiki config --preset kimi --vault "/Users/mars/Documents/Obsidian Vault"
```

豆包：

```bash
llm-wiki config --preset doubao --vault "/Users/mars/Documents/Obsidian Vault"
```

如果使用 preset，也可以继续用 `--model` 和 `--base-url` 覆盖默认值。

## 6. 日常使用：从对话到知识库

### 6.0 V4：推荐的新结构初始化

第一次使用 V4 时，先运行：

```bash
llm-wiki init-v4 --vault "/Users/mars/Documents/Obsidian Vault"
```

它会创建：

```text
AI Knowledge/purpose.md
AI Knowledge/schema.md
AI Knowledge/raw/sources/
AI Knowledge/wiki/overview.md
AI Knowledge/wiki/index.md
AI Knowledge/wiki/queries/
AI Knowledge/wiki/concepts/
AI Knowledge/wiki/comparisons/
AI Knowledge/wiki/synthesis/
AI Knowledge/.llm-wiki/inbox/
```

之后在交互模式中，如果当前 Vault 已有 V4 结构：

```text
/edit       整段对话 -> pending query + actions
/file PATH  文件导入 -> pending query + actions
/i          短输入 -> 优先生成 append action
r           review 本次 V4 pending
c           commit 本次 V4 pending
```

命令行自动化可以这样用：

```bash
llm-wiki ingest --v4 --vault "/Users/mars/Documents/Obsidian Vault" --input-file chat.md
llm-wiki review --v4 --vault "/Users/mars/Documents/Obsidian Vault"
llm-wiki commit --v4 --vault "/Users/mars/Documents/Obsidian Vault" --all
```

短知识点文件：

```bash
llm-wiki ingest --v4 --short --vault "/Users/mars/Documents/Obsidian Vault" --input-file short.md
```

从 V3 迁移时，先 dry run：

```bash
llm-wiki migrate-v4 --vault "/Users/mars/Documents/Obsidian Vault" --dry-run
```

确认后再 apply：

```bash
llm-wiki migrate-v4 --vault "/Users/mars/Documents/Obsidian Vault" --apply
```

V4 migration 默认复制旧文件，不删除 `Packs/`、`Atomic/`、`Sources/`。

### 6.1 第一步：选择值得整理的片段

建议只选择真正值得长期复用的内容，例如：

- 一个清晰的方法论。
- 一个可迁移的判断框架。
- 一个你未来会反复用到的 prompt 策略。
- 一个模型给出的高质量解释。
- 一个项目决策背后的原因。
- 一个你想沉淀到 Obsidian 的概念。

不建议直接塞入：

- 大段闲聊。
- 临时错误输出。
- 未经筛选的完整对话。
- 没有复用价值的普通回答。

### 6.2 第二步：粘贴模式 ingest

运行：

```bash
llm-wiki ingest --platform deepseek --model deepseek-v4-flash
```

然后粘贴你选择的对话片段。

粘贴结束后，单独输入一行：

```text
END
```

这一步会：

- 调用 DeepSeek。
- 保存完整来源到 `_Inbox/Sources/`。
- 生成待审核原子笔记到 `_Inbox/Atomic/`。
- 更新 `AI 知识整理.base`。

### 6.3 文件模式 ingest

如果片段较长，建议先保存成临时文件：

```bash
printf "这里放你要整理的对话片段\n" > /tmp/llm-wiki-fragment.md
```

然后运行：

```bash
llm-wiki ingest \
  --input-file /tmp/llm-wiki-fragment.md \
  --platform deepseek \
  --model deepseek-v4-flash
```

文件模式适合：

- 长片段。
- 多次测试。
- 从其他脚本传入内容。
- 避免终端粘贴出错。

### 6.4 Dry-run 模式

如果只想看看模型会抽取什么，不想写入 Vault：

```bash
llm-wiki ingest \
  --input-file /tmp/llm-wiki-fragment.md \
  --platform deepseek \
  --model deepseek-v4-flash \
  --dry-run
```

输出会显示模型抽取出的标题和结论，但不会写文件。

### 6.5 无 API 测试模式

如果 API 暂时不可用，可以用本地 fixture 测试完整写入流程：

```bash
llm-wiki ingest \
  --input-file /tmp/llm-wiki-fragment.md \
  --platform chatgpt \
  --model gpt-4o \
  --from-json examples/extracted-notes.json
```

这会跳过真实模型调用，用示例 JSON 生成笔记。

## 7. 审核 pending notes

查看当前 `_Inbox` 中的待审核笔记：

```bash
llm-wiki review
```

输出中重点看：

- `ID`：提交时使用的临时编号。
- `Title`：生成的原子笔记标题。
- `Summary`：核心结论摘要。
- `Tags`：推荐标签。
- `Topics`：推荐主题页。
- `Merge Candidates`：可能相似的旧笔记。

如果要给脚本读取：

```bash
llm-wiki review --json
```

## 8. 提交到正式知识库

提交单条：

```bash
llm-wiki commit --ids 1
```

提交多条：

```bash
llm-wiki commit --ids 1,2,3
```

提交全部 pending notes：

```bash
llm-wiki commit --all
```

提交后再检查：

```bash
llm-wiki review
```

如果表格为空，说明 `_Inbox` 已经清空。

## 9. 处理相似旧笔记

如果 `review` 中出现 `Merge Candidates`，说明 agent 认为当前笔记和已有笔记相似。

默认 `commit` 不会改旧笔记正文：

```bash
llm-wiki commit --ids 1
```

如果你确认要建立关联链接：

```bash
llm-wiki commit --ids 1 --resolve-merges
```

这只会在旧笔记的 `相关链接` 中加入新笔记链接，不会覆盖旧内容。

## 10. Obsidian 中生成的目录

默认写入位置：

```text
/Users/mars/Documents/Obsidian Vault/AI Knowledge/
```

目录结构：

```text
AI Knowledge/
  _Inbox/
    Atomic/
    Sources/
  Atomic/
  Sources/
  Topics/
  index.md
  整理日志.md
  AI 知识整理.base
```

含义：

- `_Inbox/Atomic/`：待审核原子笔记。
- `_Inbox/Sources/`：待审核完整来源。
- `Atomic/`：正式原子笔记。
- `Sources/`：正式完整来源。
- `Topics/`：自动生成主题页。
- `index.md`：按 topic 和 tag 汇总的索引。
- `整理日志.md`：每次 commit 的记录。
- `AI 知识整理.base`：Obsidian Bases 视图。

## 11. 一条正式笔记包含什么

原子笔记通常包含 frontmatter：

```yaml
title: LLM Wiki
type: atomic-note
source_platform: deepseek
source_model: deepseek-v4-flash
source_note: '[[Sources/2026-05-30-001]]'
created: '2026-05-30'
updated: '2026-05-30'
review_state: approved
confidence: high
tags:
- ai/llm
related:
- '[[Topics/LLM Wiki]]'
```

正文结构：

```markdown
# 标题

## 核心结论

## 适用场景

## 方法或机制

## 注意事项

## 相关链接

## 来源摘录
```

完整来源笔记会保存原始片段：

```markdown
# 来源 2026-05-30-001

## 原始片段
> 这里是完整粘贴内容
```

## 12. 推荐的日常节奏

### 每天随手收集

当你在 ChatGPT、DeepSeek、Claude、Kimi、豆包里看到有价值回答：

1. 复制真正有价值的部分。
2. 运行 `llm-wiki ingest`。
3. 粘贴并输入 `END`。
4. 先不急着 commit。

### 每天或每周集中审核

运行：

```bash
llm-wiki review
```

然后按质量提交：

```bash
llm-wiki commit --ids 1,3,5
```

不想要的 pending note 可以先手动到 Obsidian 或文件系统里删除，后续可考虑给 agent 增加 `reject` 命令。

### 重要知识单独处理

对于特别重要的方法论，不要一次塞太多。建议拆成 1 到 3 个片段分别 ingest，这样生成的原子笔记更干净。

## 13. 实用命令速查

检查状态：

```bash
llm-wiki doctor
```

找 Vault：

```bash
llm-wiki vaults
```

粘贴整理：

```bash
llm-wiki ingest --platform deepseek --model deepseek-v4-flash
```

文件整理：

```bash
llm-wiki ingest --input-file /tmp/llm-wiki-fragment.md --platform deepseek --model deepseek-v4-flash
```

只预览不写入：

```bash
llm-wiki ingest --input-file /tmp/llm-wiki-fragment.md --platform deepseek --model deepseek-v4-flash --dry-run
```

审核：

```bash
llm-wiki review
```

提交单条：

```bash
llm-wiki commit --ids 1
```

提交全部：

```bash
llm-wiki commit --all
```

提交并建立相似笔记链接：

```bash
llm-wiki commit --ids 1 --resolve-merges
```

脚本友好 JSON：

```bash
llm-wiki ingest --input-file /tmp/llm-wiki-fragment.md --platform deepseek --model deepseek-v4-flash --json
llm-wiki review --json
llm-wiki commit --ids 1 --json
```

## 14. 规则定制

全局规则文件：

```text
~/.llm-wiki/AGENTS.md
```

Vault 局部规则文件：

```text
/Users/mars/Documents/Obsidian Vault/AI Knowledge/AGENTS.md
```

可以写入你的偏好，例如：

```markdown
# LLM-Wiki Rules

- 所有标题优先使用中文。
- 标签使用 domain/subdomain 格式，例如 ai/llm、workflow/research。
- 不收录临时闲聊、未经验证的事实、纯情绪表达。
- 如果来源包含英文术语，保留原词并补充中文解释。
- 如果内容更像行动建议，注意写清适用场景和限制条件。
```

规则合并顺序：

```text
内置默认规则 -> ~/.llm-wiki/AGENTS.md -> Vault/AI Knowledge/AGENTS.md
```

## 15. 多 Vault 使用

临时指定 Vault：

```bash
llm-wiki ingest \
  --vault "/Users/mars/Documents/数学基础" \
  --platform deepseek \
  --model deepseek-v4-flash
```

审核指定 Vault：

```bash
llm-wiki review --vault "/Users/mars/Documents/数学基础"
```

提交指定 Vault：

```bash
llm-wiki commit --vault "/Users/mars/Documents/数学基础" --ids 1
```

建议：

- 通用 AI 方法论放入 `/Users/mars/Documents/Obsidian Vault`。
- 数学、课程、研究专题放入对应学科 Vault。
- 不同 Vault 可以有不同的 `AI Knowledge/AGENTS.md` 规则。

## 16. 去重和相似笔记

默认会用轻量标题/关键词相似度查找可能重复的旧笔记。

如果想启用本地 embedding 去重：

```bash
/opt/anaconda3/bin/python3 -m pip install -e '.[embeddings]'
LLM_WIKI_ENABLE_EMBEDDINGS=1 llm-wiki ingest --platform deepseek --model deepseek-v4-flash
```

如果 embedding 模型或 Chroma 不可用，agent 会自动降级，不会阻塞 ingest。

## 17. 常见问题

### 17.1 `API key: missing`

运行：

```bash
llm-wiki doctor
```

如果看到：

```text
API key: missing
```

说明配置里没有可用 key。推荐使用环境变量：

```bash
export DEEPSEEK_API_KEY="你的 DeepSeek API key"
llm-wiki config \
  --api-key '${ENV:DEEPSEEK_API_KEY}' \
  --model deepseek-v4-flash \
  --base-url https://api.deepseek.com/v1 \
  --vault "/Users/mars/Documents/Obsidian Vault"
```

### 17.2 DeepSeek 返回模型名错误

如果错误提示类似：

```text
The supported API model names are deepseek-v4-pro or deepseek-v4-flash
```

把模型名改成：

```text
deepseek-v4-flash
```

### 17.3 请求失败但输入很重要

如果 `ingest` 失败，agent 会把输入备份到：

```text
/tmp/llm-wiki-backup.txt
```

可以查看：

```bash
sed -n '1,120p' /tmp/llm-wiki-backup.txt
```

### 17.4 `review` 为空

可能有三种情况：

- 还没有 ingest。
- pending notes 已经 commit。
- 写入的是另一个 Vault。

检查默认 Vault：

```bash
llm-wiki doctor
```

### 17.5 commit 报 ID 无效

`review` 里的 ID 是当前 pending list 的临时编号。每次删除、增加或提交后都可能变化。

先重新运行：

```bash
llm-wiki review
```

然后再用新的 ID：

```bash
llm-wiki commit --ids 1
```

### 17.6 误把测试笔记提交进正式区

当前 v1 没有自动删除命令。可以手动删除：

```text
AI Knowledge/Atomic/对应文件.md
AI Knowledge/Sources/对应来源.md
```

然后重新生成索引最稳妥的方式是后续再 commit 一条笔记，或者之后给 agent 增加 `reindex` 命令。

## 18. 安全注意

- 不要把 API key 提交到 GitHub。
- 不要把 API key 写进使用说明文档。
- 不要把包含隐私的完整聊天记录随意 ingest。
- 进入 `Sources/` 的内容是完整原始片段，Obsidian 同步时也会被同步。
- 如果使用 iCloud、Obsidian Sync 或 Git 同步 Vault，要确认来源片段适合被同步。

## 19. 推荐工作习惯

### 高价值原则

每次 ingest 前问自己：

```text
这段内容三个月后还会有用吗？
```

如果答案是否定的，不要入库。

### 原子化原则

一次 ingest 最好只围绕一个主题。如果一个回答里有三个独立主题，建议分三次 ingest。

### 可追溯原则

不要只保存模型总结。要保留足够上下文，方便以后知道这条知识来自什么问题、什么模型、什么场景。

### 审核制原则

`_Inbox` 是缓冲区，不要把所有 pending 都无脑 `--all`。对重要知识，先 `review`，再按 ID commit。

## 20. 一套完整示例

创建输入文件：

```bash
cat > /tmp/llm-wiki-example.md <<'EOF'
用户问：如何整理大模型对话里的高价值知识？

DeepSeek 回答：
一种好的方法是保留完整原始来源，同时把真正可复用的结论编译成原子笔记。
原始来源用于追溯，原子笔记用于复用。进入正式知识库前应该先审核。
EOF
```

预览：

```bash
llm-wiki ingest \
  --input-file /tmp/llm-wiki-example.md \
  --platform deepseek \
  --model deepseek-v4-flash \
  --dry-run
```

正式写入 Inbox：

```bash
llm-wiki ingest \
  --input-file /tmp/llm-wiki-example.md \
  --platform deepseek \
  --model deepseek-v4-flash
```

审核：

```bash
llm-wiki review
```

提交：

```bash
llm-wiki commit --ids 1
```

在 Obsidian 中查看：

```text
AI Knowledge/index.md
AI Knowledge/Atomic/
AI Knowledge/Sources/
AI Knowledge/Topics/
AI Knowledge/AI 知识整理.base
```

## 21. 当前 v1 的边界

v1 已经适合日常使用，但仍有一些刻意不做的功能：

- 没有浏览器扩展。
- 没有自动抓取 ChatGPT/Claude 历史。
- 没有 Obsidian 插件界面。
- 没有 `reject` 命令。
- 没有 `reindex` 命令。
- 没有内置 Git 同步。
- 没有问答检索 `ask`。

这些适合放到 v2：

- `llm-wiki reject --ids 1`
- `llm-wiki reindex`
- `llm-wiki ask`
- Obsidian command palette 插件
- 浏览器选中文本一键 ingest
- 每周知识整理报告

## 22. 最短日常口诀

```text
复制好内容
llm-wiki ingest
粘贴
END
llm-wiki review
llm-wiki commit --ids 1
去 Obsidian 看 AI Knowledge
```
