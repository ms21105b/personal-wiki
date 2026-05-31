# LLM-Wiki V4: Karpathy-Style Project Wiki Design

## Summary

V4 adopts the approved "方案 B": add a Karpathy-style project wiki structure while preserving compatibility with the existing V1/V2/V3 CLI and data. The goal is to move LLM-Wiki from an atomic-card generator toward a personal wiki compiler.

V3 solved safe long input and introduced Capture Packs, but daily review showed that the resulting Vault still feels too fragmented:

- `Atomic/` and `Topics/` dominate the reading surface.
- `index.md` behaves like a link dump instead of a useful home page.
- Short knowledge updates still tend to become small standalone notes.
- Topic pages are mostly generated navigation lists, not readable knowledge maps.
- Chinese titles may degrade into unreadable fallback slugs when `pypinyin` is unavailable.

V4 changes the default mental model:

```text
Long conversation -> raw source -> query note -> concept/comparison/synthesis proposals
Short update -> target lookup -> pending merge action -> append to existing wiki page
```

The formal reading surface becomes `wiki/`, while application state and pending items move under `.llm-wiki/`.

## Goals

- Make long ChatGPT, Claude, DeepSeek, Doubao, and Kimi conversations become readable query notes, not scattered cards.
- Keep complete raw sources immutable and traceable.
- Make short inputs merge into existing pages by default.
- Promote stable knowledge into `concepts/`, cross-source understanding into `synthesis/`, and side-by-side distinctions into `comparisons/`.
- Generate a useful `overview.md` as the primary entry page.
- Keep V1/V2/V3 commands usable for automation and regression safety.
- Provide a dry-run-first migration path from the existing V3 `Atomic/Packs/Topics/Sources` structure.

## Non-Goals

- No browser extension.
- No Obsidian plugin.
- No automatic capture of full chat history from browsers.
- No RAG `ask` command.
- No Git integration.
- No complex TUI or full text editor inside the CLI.
- No destructive migration of existing notes.

## Target Vault Structure

V4 keeps the current root folder name `AI Knowledge/` for continuity, but changes the internal layout:

```text
AI Knowledge/
├── purpose.md
├── schema.md
├── raw/
│   ├── sources/
│   └── assets/
├── wiki/
│   ├── index.md
│   ├── overview.md
│   ├── log.md
│   ├── entities/
│   ├── concepts/
│   ├── sources/
│   ├── queries/
│   ├── synthesis/
│   └── comparisons/
├── .llm-wiki/
│   ├── inbox/
│   │   ├── queries/
│   │   ├── concepts/
│   │   ├── synthesis/
│   │   ├── comparisons/
│   │   ├── entities/
│   │   ├── sources/
│   │   └── actions/
│   ├── history/
│   └── config.json
└── legacy/
    ├── Atomic/
    ├── Packs/
    ├── Topics/
    └── Sources/
```

`legacy/` is created only by migration. A fresh V4 Vault does not need it.

## Page Types

### `purpose.md`

Human-readable project definition. It should describe:

- Why this wiki exists.
- What questions it is trying to answer.
- What belongs in the wiki.
- What should not be captured.
- The preferred level of detail.

The extractor reads this file as part of the Vault-local rules context.

### `schema.md`

Human-readable wiki operating rules. It should define:

- Page types and folder ownership.
- Naming rules.
- When to create versus append.
- Tag limits.
- Source citation requirements.
- Review and commit expectations.
- Rules for not over-splitting content.

The extractor reads this file with `AGENTS.md`.

### Raw Source

Location: `AI Knowledge/raw/sources/YYYY-MM-DD-NNN.md`

Raw sources preserve the complete selected input. They are immutable after commit except for frontmatter state changes during migration or repair.

Required metadata:

```yaml
type: raw-source
source_platform: chatgpt
source_model: gpt-4o
created: "2026-05-31"
updated: "2026-05-31"
review_state: approved
```

### Query Note

Location: `AI Knowledge/wiki/queries/{slug}.md`

A query note is the default output for long `/edit` and `/file` input. It represents one captured conversation or one imported file, similar to V3 Capture Pack but with clearer wiki semantics.

Required sections:

- `## 一句话结论`
- `## 整理摘要`
- `## 可复用要点`
- `## 产生的更新建议`
- `## 后续问题`
- `## 来源`

### Concept Page

Location: `AI Knowledge/wiki/concepts/{slug}.md`

Concept pages hold stable reusable knowledge, such as a method, theory, technique, or durable term. Short inputs should usually append to an existing concept page instead of creating a new one.

Required sections for new pages:

- `## 核心定义`
- `## 适用场景`
- `## 方法或机制`
- `## 边界与误区`
- `## 相关来源`
- `## 补充与更新`

### Comparison Page

Location: `AI Knowledge/wiki/comparisons/{slug}.md`

Comparison pages hold explicit side-by-side distinctions, such as `zero-shot-vs-few-shot` or `react-vs-plan-execute-vs-reflexion`.

Required sections:

- `## 结论`
- `## 对比表`
- `## 如何选择`
- `## 边界情况`
- `## 相关来源`
- `## 补充与更新`

### Synthesis Page

Location: `AI Knowledge/wiki/synthesis/{slug}.md`

Synthesis pages hold cross-source personal understanding. They should not be created for one thin snippet unless the snippet clearly updates an existing synthesis.

Required sections:

- `## 综合判断`
- `## 支撑证据`
- `## 可迁移框架`
- `## 反例或限制`
- `## 相关来源`
- `## 补充与更新`

### Entity Page

Location: `AI Knowledge/wiki/entities/{slug}.md`

Entity pages are for people, organizations, products, models, and tools.

Required sections:

- `## 简介`
- `## 相关事实`
- `## 与本 wiki 的关系`
- `## 相关来源`
- `## 补充与更新`

### Wiki Source Summary

Location: `AI Knowledge/wiki/sources/{slug}.md`

This is not the full raw source. It summarizes what a source contributed and links to the immutable raw source.

Required sections:

- `## 来源摘要`
- `## 贡献的知识`
- `## 链接到的页面`
- `## Raw Source`

## Ingest Behavior

### Long Input

Commands:

```text
/edit
/file PATH
llm-wiki ingest --input-file PATH --v4
```

Default behavior:

1. Save complete input to `.llm-wiki/inbox/sources/`.
2. Ask the LLM for one `QueryNote`.
3. Ask the LLM for update proposals targeting concepts, comparisons, synthesis, or entities.
4. Save the query note under `.llm-wiki/inbox/queries/`.
5. Save proposals under `.llm-wiki/inbox/actions/`.
6. Do not write to formal `wiki/` until commit.

Long input must preserve Markdown tables, code blocks, headings, and shell-looking text inside the raw source.

### Short Input

Commands:

```text
/i
llm-wiki ingest --short --v4
```

Default behavior:

1. Extract a short update intent.
2. Search approved pages in `wiki/concepts/`, `wiki/comparisons/`, `wiki/synthesis/`, and `wiki/entities/`.
3. If one high-confidence target exists, write a pending merge action.
4. If confidence is low or ambiguous, write a pending concept or query candidate.
5. Do not add tags by default when appending to an existing page.

## LLM Output Contracts

### Long Input Contract

The extractor should request strict JSON:

```json
{
  "query": {
    "title": "string",
    "one_sentence": "string",
    "summary": ["string"],
    "key_takeaways": ["string"],
    "follow_up_questions": ["string"],
    "topics": ["string"],
    "tags": ["string"],
    "source_excerpt": "string"
  },
  "proposals": [
    {
      "type": "concept_update | comparison_update | synthesis_update | entity_update",
      "target_title": "string",
      "action": "create | append",
      "confidence": "high | medium | low",
      "summary": "string",
      "rationale": "string",
      "source_excerpt": "string"
    }
  ]
}
```

Hard limits:

- One query note per long input.
- At most five proposals.
- At most three tags on the query.
- No proposal may contain more than one target page.

### Short Input Contract

The extractor should request strict JSON:

```json
{
  "intent": "merge | create | skip",
  "target_type": "concept | comparison | synthesis | entity",
  "target_title": "string",
  "confidence": "high | medium | low",
  "append_summary": "string",
  "source_excerpt": "string",
  "reason": "string"
}
```

## Commit Behavior

`commit` applies selected pending items. It must be conservative:

- Query notes move from `.llm-wiki/inbox/queries/` to `wiki/queries/`.
- Raw sources move from `.llm-wiki/inbox/sources/` to `raw/sources/`.
- Source summaries are created or updated in `wiki/sources/`.
- Create proposals create new pages in the correct `wiki/` folder.
- Append proposals add a dated bullet under `## 补充与更新`.
- Append proposals include a link to the source summary and raw source.
- Existing main sections are not rewritten silently.
- `overview.md`, `index.md`, `log.md`, and the Base file are regenerated after successful commit.

When a target file is missing during commit, the action fails visibly and remains pending.

## Review Behavior

`review` should show pending items with their kind:

- `query`
- `source-summary`
- `concept-create`
- `concept-append`
- `comparison-create`
- `comparison-append`
- `synthesis-create`
- `synthesis-append`
- `entity-create`
- `entity-append`

The shell aliases remain:

```text
/r   review session
/ra  review all
/c   commit session
/ca  commit all
```

The output should emphasize the target page and action, not tags.

## CLI Changes

Existing commands remain:

```text
llm-wiki
llm-wiki config
llm-wiki vaults
llm-wiki doctor
llm-wiki ingest
llm-wiki review
llm-wiki commit
```

New V4 commands:

```text
llm-wiki init-v4 [--vault PATH]
llm-wiki migrate-v4 [--vault PATH] [--dry-run] [--apply]
llm-wiki rebuild [--vault PATH]
```

New flags:

```text
llm-wiki ingest --v4
llm-wiki ingest --short --v4
llm-wiki review --type query|concept|comparison|synthesis|entity|action
```

Interactive shell changes:

- `/edit` uses V4 long-input behavior by default when the Vault is initialized for V4.
- `/file PATH` uses V4 long-input behavior by default when the Vault is initialized for V4.
- `/i` uses V4 short-input merge behavior by default when the Vault is initialized for V4.
- Legacy V3 behavior remains available through explicit CLI flags during the compatibility period.

## Migration Strategy

Migration must be dry-run-first.

### Mapping

```text
AI Knowledge/Packs/       -> AI Knowledge/wiki/queries/
AI Knowledge/Atomic/      -> AI Knowledge/wiki/concepts/
AI Knowledge/Sources/     -> AI Knowledge/raw/sources/ and AI Knowledge/wiki/sources/
AI Knowledge/Topics/      -> used to rebuild overview/index; then copied to legacy/
AI Knowledge/index.md     -> AI Knowledge/legacy/index.md
AI Knowledge/整理日志.md   -> AI Knowledge/wiki/log.md
AI Knowledge/AI 知识整理.base -> regenerated
```

### `migrate-v4 --dry-run`

The dry run prints:

- How many Packs, Atomic notes, Sources, and Topics were found.
- Proposed destination for each moved file.
- Potential slug collisions.
- Pages that need manual review.
- Whether the Vault already appears partially migrated.

It writes nothing.

### `migrate-v4 --apply`

Apply mode:

- Creates the V4 tree if missing.
- Copies or moves legacy files according to a conservative mode selected by config. V4 first implementation should copy by default.
- Rewrites internal links where safe.
- Generates `purpose.md` and `schema.md` only if they do not already exist.
- Rebuilds `wiki/overview.md`, `wiki/index.md`, `wiki/log.md`, and Base.
- Writes migration history to `.llm-wiki/history/`.

No source content is deleted.

## Slug and Naming Rules

V4 must fix unreadable fallback slugs.

Rules:

- If `pypinyin` is available, Chinese titles use pinyin slugs.
- If `pypinyin` is not available, preserve readable Chinese filenames instead of `u4e0a` fallback chains.
- Slugs are unique inside their page-type folder.
- English titles use lowercase dash-separated slugs.
- Comparison titles use `a-vs-b` style when possible.
- The visible H1 remains the human title.

## Overview and Index Generation

### `wiki/overview.md`

This is the primary reading entry. It should include:

- Current wiki purpose summary.
- Core knowledge areas.
- Recently added query notes.
- Recently updated concepts, comparisons, and synthesis pages.
- Recommended reading paths.
- Open questions.

It must not list every tag or every page.

### `wiki/index.md`

This is the full directory. It should group pages by type:

- Queries
- Concepts
- Comparisons
- Synthesis
- Entities
- Sources

It may be long because it is a directory, not the home page.

## Base File

The Base file should be regenerated for V4 with views:

- Pending Actions
- Recent Queries
- Concepts
- Comparisons
- Synthesis
- Sources
- Recently Updated

Filters should use `type`, `review_state`, `updated`, `source_model`, and `target_type` where available.

## Compatibility

V1/V2/V3 script interfaces remain supported during V4:

- `llm-wiki ingest ...`
- `llm-wiki review ...`
- `llm-wiki commit ...`
- `--json`
- `--input-file`
- `--from-json`
- `--dry-run`

Compatibility rule:

- Existing commands without `--v4` may keep V3 atomic behavior for scripted workflows.
- Interactive shell should prefer V4 behavior once the Vault has `AI Knowledge/schema.md` and `AI Knowledge/wiki/`.

## Error Handling

- If LLM JSON is invalid, save the raw input backup and do not write partial formal wiki files.
- If a pending action references a missing target page, show the failure and leave the action pending.
- If migration detects collisions, dry run reports them and apply mode skips those files unless a safe unique name can be generated.
- If raw source move/copy fails, commit aborts before modifying wiki pages.
- If overview rebuild fails, committed files remain but the error is reported and `rebuild` can be rerun.

## Testing Plan

### Initialization

- `init-v4` creates `purpose.md`, `schema.md`, `raw/`, `wiki/`, and `.llm-wiki/`.
- Running `init-v4` twice is idempotent.
- Existing `purpose.md` and `schema.md` are not overwritten.

### Long Input

- `/file` with Markdown headings, tables, and code blocks preserves full raw source.
- V4 long ingest creates one pending query note.
- V4 long ingest creates no default Atomic note.
- Proposals are capped at five.
- Commit moves query and raw source into formal V4 directories.

### Short Input

- A short update with a unique high-confidence concept target creates a pending append action.
- Commit appends under `## 补充与更新`.
- Tags are not added during append by default.
- Low-confidence short input creates a pending candidate instead of forced merge.

### Rebuild

- `rebuild` generates readable `wiki/overview.md`.
- `rebuild` generates complete `wiki/index.md`.
- Base YAML parses successfully.

### Migration

- `migrate-v4 --dry-run` writes no files.
- `migrate-v4 --apply` copies V3 Packs to `wiki/queries/`.
- `migrate-v4 --apply` copies V3 Atomic notes to `wiki/concepts/`.
- `migrate-v4 --apply` copies V3 Sources to `raw/sources/` and creates source summaries.
- Legacy files are not deleted.
- Re-running migration is idempotent.

### Regression

- Existing V1/V2/V3 tests continue to pass.
- `--json`, `--input-file`, `--from-json`, and `--dry-run` remain stable.
- Full test suite: `/opt/anaconda3/bin/python3 -m pytest -q`.

## Implementation Order

1. Add V4 models: `QueryNote`, `WikiProposal`, `WikiAction`, `WikiSourceSummary`.
2. Add V4 path helpers and tree initialization.
3. Add `init-v4`.
4. Add V4 extractor payload and parser.
5. Add V4 long ingest for `/edit`, `/file`, and `ingest --v4`.
6. Add V4 short ingest for `/i` and `ingest --short --v4`.
7. Add V4 review and commit action handling.
8. Add `rebuild`.
9. Add `migrate-v4 --dry-run` and `--apply`.
10. Update shell help, README, and usage guide.
11. Add tests for initialization, ingest, commit, rebuild, migration, and regressions.

## Acceptance Criteria

V4 is complete when:

- A fresh Vault can be initialized into the V4 structure.
- An existing V3 Vault can be dry-run migrated with no writes.
- An existing V3 Vault can be applied into V4 without deleting source data.
- Long input creates a query-first pending workflow.
- Short input defaults to append-first behavior.
- `overview.md` is readable as a home page.
- `index.md` is complete as a directory.
- Chinese filenames are readable.
- Existing CLI automation still works.
- Full tests pass.
