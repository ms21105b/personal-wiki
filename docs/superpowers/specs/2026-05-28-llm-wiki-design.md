# LLM-Wiki 知识整理 Agent v1 — Design Spec

## Overview

A single-user Python CLI that ingests LLM chat transcripts (ChatGPT, DeepSeek, Kimi, Claude, etc.) and maintains a structured, linkable, traceable Markdown wiki inside an Obsidian Vault. Methodology follows Karpathy's llm-wiki pattern: raw sources preserved, LLM compiles and maintains wiki, rules in `AGENTS.md`, health checks and index regeneration.

## Scope (v1)

**In scope:**
- `ingest` — paste conversation fragment, extract atomic notes, detect duplicates via local embeddings, write to Vault with `review_state: pending`
- `review` — list pending notes and merge candidates (similarity > 0.85)
- `commit` — approve pending notes, update topic pages and indexes
- `config` — interactive setup of API key, model, vault list

**Deferred to v2:**
- `health` — orphan detection, duplicate scan, missing source check
- `ask` — RAG Q&A against wiki, with answer-to-note backfill

**Non-goals (explicitly excluded):**
- Browser extension or Obsidian plugin (CLI only)
- Multi-user or auth
- Automatic full-chat-history scraping (user pastes what they want)
- Git integration for version control
- Interactive TUI menus (review is a single command, not a picker UI)

## Architecture

```
User (terminal)
  │
  ▼
┌──────────────────────────────────────┐
│            llm-wiki CLI              │
│  (Click/Typer, rich for formatting)  │
│                                      │
│  ingest ──→ review ──→ commit        │
│    │           │           │         │
│    ▼           ▼           ▼         │
│  ┌──────┐  ┌──────┐  ┌──────────┐   │
│  │ LLM  │  │Chroma│  │ Markdown │   │
│  │extract│  │search│  │  writer  │   │
│  └──────┘  └──────┘  └──────────┘   │
└──────────────────────────────────────┘
         │              │
         ▼              ▼
   OpenAI-compat    {Vault}/AI Knowledge/
   API (extract     Atomic/ Topics/ Sources/
   + associate)     index.md 整理日志.md
```

### Key Design Decisions

1. **Vault-native staging** — no separate `outbox/` directory; pending vs. approved is tracked via frontmatter `review_state`. Obsidian sees everything, but users filter via review command or `.base` views.
2. **Same model, two calls** — extraction and topic association use the same configured LLM in two sequential calls. Dedup uses local embeddings, not the LLM.
3. **Merge candidates, not auto-merge** — similarity >= 0.85 produces a link suggestion. Existing notes are never silently overwritten.
4. **Degrade gracefully** — if the embedding index is corrupt, skip dedup and still write notes. Never lose data.

## CLI Interface

```
llm-wiki ingest [--vault PATH] [--dry-run]
    Paste conversation fragment (multi-line, ends with "END" on its own line).
    LLM extracts atomic notes → embedding dedup → writes to Vault (pending).

llm-wiki review [--vault PATH]
    Lists pending notes with temporary numeric IDs, title, summary.
    Merge candidates shown as: "[[新笔记]] ↔ [[已有笔记]] (similarity: 0.92)"

llm-wiki commit [--vault PATH] [--ids 1,2,3] [--all] [--resolve-merges]
    Flips review_state to approved, regenerates topic pages and index.
    --ids: numeric IDs from review output.
    --resolve-merges: for confirmed merge candidates, updates the EXISTING note's
      "相关链接" and "适用场景" sections to link to the new note. Does NOT delete or
      overwrite either note.

llm-wiki config
    Interactive: API key, model, vault list, default vault.
```

## LLM Integration

### Provider

OpenAI-compatible API. Configured in `~/.llm-wiki/config.toml`:

```toml
[llm]
provider = "openai"
api_key = "${ENV:OPENAI_API_KEY}"
model = "gpt-4o-mini"
base_url = ""
```

`${ENV:VAR}` syntax resolves from environment at load time.

### Extraction Prompt (embedded in code)

System: "You are a knowledge base maintainer. Follow AGENTS.md rules."
Input: raw conversation fragment
Output: strict JSON array of objects:
  - title, core_conclusion, scenarios, mechanism, caveats, related_topics (list), source_excerpt

Rules baked into the prompt:
- One atomic note per concept
- If conversation covers multiple independent topics, split into separate cards
- Never fabricate content not present in the source

### Association Prompt

Input: new note summaries + existing topic page list
Output: which topics to update, whether to create new topic pages

## Embedding & Dedup

- **Model**: `shibing624/text2vec-base-chinese` via `sentence-transformers`
- **Store**: `chromadb` persistent, `~/.llm-wiki/embeddings/{vault_name}/`
- **Per vault**: one index per vault, switched automatically
- **Threshold**: similarity >= 0.85 → merge candidate
- **Index lifecycle**: pending notes are indexed (to prevent intra-batch dupes); committed notes stay indexed; orphans from deleted notes cleaned by v2 health command
- **Fallback**: if chroma is corrupt or model missing, log warning, skip dedup, write notes anyway

## File Schema

### Atomic Note (`{vault}/AI Knowledge/Atomic/{slug}.md`)

```yaml
---
title: "LLM 的 temperature 参数调节实践"
type: atomic-note
source_platform: "chatgpt"
source_model: "gpt-4o"
source_note: "[[Sources/2026-05-28-001]]"
created: 2026-05-28
updated: 2026-05-28
review_state: pending
confidence: medium
tags:
  - ai/llm
related:
  - "[[Topics/LLM 参数调节]]"
merge_candidates: []
---

# 标题

## 核心结论

## 适用场景

## 方法或机制

## 注意事项

## 相关链接

## 来源摘录
> 关键摘录（≤150 字）
```

### Source Record (`{vault}/AI Knowledge/Sources/YYYY-MM-DD-NNN.md`)

```markdown
---
type: source
date: 2026-05-28
platform: chatgpt
model: gpt-4o
---

# 来源 2026-05-28-001

## 原始片段
> 用户粘贴的原文关键部分，不做 LLM 摘要。
```

### Topic Page (`{vault}/AI Knowledge/Topics/{topic}.md`)

```markdown
---
type: topic
updated: 2026-05-28
---

# 主题名

## 概述
一句话概括。

## 相关卡片
- [[../Atomic/card-slug]]
```

### Index (`{vault}/AI Knowledge/index.md`)

Regenerated on every commit. Two-way index: by topic and by tag.

### Change Log (`{vault}/AI Knowledge/整理日志.md`)

Appended on each ingest: `- YYYY-MM-DD HH:MM | platform | model | N new cards | M topics updated`

### Bases View (`{vault}/AI Knowledge/AI 知识整理.base`)

Obsidian-compatible YAML view definition with filters for `review_state`, `source_model`, `updated`.

## Slug Generation

- English titles → kebab-case
- Chinese titles → pinyin initials (via `pypinyin`)
- Collision → append `-2`, `-3`, etc.

## AGENTS.md (LLM Behavior Rules)

Stored at `~/.llm-wiki/AGENTS.md`, appended to extraction prompt:

- One atomic note per concept, declarative title ≤ 20 chars
- Fixed 6-section body structure
- Tags: `domain/subdomain`, 1-3 per card
- Merge by linking (not replacing); only supersede on explicit user instruction
- Source excerpts must preserve original wording, ≤ 150 chars

## Configuration

`~/.llm-wiki/config.toml`, generated by `llm-wiki config`:

```toml
[llm]
provider = "openai"
api_key = "${ENV:OPENAI_API_KEY}"
model = "gpt-4o-mini"
base_url = ""

[embedding]
model = "shibing624/text2vec-base-chinese"

[vaults]
default = "/Users/mars/Documents/Obsidian Vault"
list = [
  "/Users/mars/Documents/Obsidian Vault",
]

[dedup]
similarity_threshold = 0.85
```

## Error Handling

| Scenario | Behavior |
|----------|----------|
| API key not set | Fail early, suggest `llm-wiki config` |
| API call fails | Print error, save backup to `/tmp/llm-wiki-backup.txt` |
| Vault path missing | Error + suggest config check |
| First run (no `AI Knowledge/`) | Auto-create full directory tree |
| Embedding model first download | Print progress, don't block |
| Chroma index corrupt | Warn, skip dedup, write notes anyway |
| Input < 50 chars | Warn "content may be too short", ask to continue |
| LLM returns non-JSON | Print raw output + error, don't write to Vault |
| Filename collision | Append `-2`, `-3` suffix |

## Idempotence

- Re-ingesting same conversation → embedding dedup flags it as merge candidate
- Re-committing approved notes → no-op
- Index regeneration → consistent output each time

## Dependencies

- `click` or `typer` — CLI framework
- `rich` — terminal formatting
- `openai` — LLM API
- `sentence-transformers` — embedding model
- `chromadb` — vector store
- `pypinyin` — Chinese slug generation
- `tomli` / `tomli-w` — TOML config (stdlib `tomllib` on 3.11+)
- `pyyaml` — frontmatter parsing (or `python-frontmatter`)

## Test Plan

1. **Single-topic fragment** → 1 atomic note + 1 source + log updated
2. **Multi-topic fragment** → N atomic notes, all linked to correct topics
3. **Different vault** → all output to specified vault only
4. **Similar existing note** → merge candidate flagged, not auto-merged
5. **Dry run** → terminal output only, no files written
6. **API failure** → backup file created, graceful exit
7. **First run** → full directory tree auto-created
8. **Obsidian Bases** → valid YAML, viewable by `review_state`, `source_model`, `updated`
