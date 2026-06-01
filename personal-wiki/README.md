# LLM-Wiki Agent

A local single-user CLI for compiling selected LLM conversations into a readable, source-traceable Obsidian wiki.

The current recommended workflow is V5:

```text
llm-wiki -> /edit or /file -> r review -> c commit -> read wiki/overview.md
```

V5 keeps the V4 project-wiki structure, but improves review clarity, page quality, source backlinks, and slug health checks. Older `ingest/review/commit` behavior remains available for compatibility, but daily use should stay on the V5/V4 path.

## Install

```bash
cd "/Users/mars/Documents/New project/personal-wiki"
python3 -m pip install -e .
llm-wiki --help
```

Optional extras:

```bash
python3 -m pip install -e '.[openai]'
python3 -m pip install -e '.[embeddings]'
python3 -m pip install -e '.[quality]'
python3 -m pip install -e '.[all]'
```

## Configure

Create or update the local config:

```bash
llm-wiki config \
  --preset deepseek \
  --model deepseek-v4-flash \
  --vault "/Users/mars/Documents/Obsidian Vault"
```

Check readiness without modifying a vault:

```bash
llm-wiki doctor
```

## Initialize a V5 Wiki

The V5 workflow writes into the existing V4 tree:

```bash
llm-wiki init-v4 --vault "/Users/mars/Documents/Obsidian Vault"
```

Main structure:

```text
AI Knowledge/
├── purpose.md
├── schema.md
├── raw/sources/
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
└── .llm-wiki/inbox/
```

## Daily Shell

Start the lightweight shell:

```bash
llm-wiki
```

On startup, the shell lists configured vaults plus Obsidian vaults discovered on this Mac. In an interactive terminal, use `↑` / `↓`, or type a number, then press `Enter` to choose a vault. Non-interactive sessions still support number or path input.

Useful commands:

```text
/edit        Open a temporary Markdown file for long ChatGPT/Claude/DeepSeek conversations
/file PATH   Import an existing .md or .txt file
/i           Short update; prefer append to an existing page
r            Review this session's pending query/actions
ra           Review all pending items in the current vault
c            Commit this session's pending items
ca           Commit all pending items
doctor       Check config and dependencies
vault        Switch vault
q            Quit
```

Long conversations become a `query` plus update actions. Short updates try to append to an existing approved wiki page. All commits keep a link to `wiki/sources/` and `raw/sources/`.

## Automation

Long input from file:

```bash
llm-wiki ingest --v4 \
  --vault "/Users/mars/Documents/Obsidian Vault" \
  --input-file selected-chat.md \
  --platform chatgpt \
  --model gpt-4o
```

Short update:

```bash
llm-wiki ingest --v4 --short \
  --vault "/Users/mars/Documents/Obsidian Vault" \
  --input-file short-update.md \
  --platform chatgpt \
  --model gpt-4o
```

Review and commit:

```bash
llm-wiki review --v4 --vault "/Users/mars/Documents/Obsidian Vault"
llm-wiki commit --v4 --vault "/Users/mars/Documents/Obsidian Vault" --all
```

Machine-readable output is available with `--json`.

## V5 Quality Tools

Rebuild overview, index, Base, and source summaries:

```bash
llm-wiki rebuild --vault "/Users/mars/Documents/Obsidian Vault"
```

Check wiki health:

```bash
llm-wiki health --vault "/Users/mars/Documents/Obsidian Vault"
llm-wiki health --vault "/Users/mars/Documents/Obsidian Vault" --json
```

Health reports unreadable `uXXXX` slugs, empty wiki sections, pages missing source links, and source summaries without backlinks.

Plan unreadable slug repair:

```bash
llm-wiki rebuild --vault "/Users/mars/Documents/Obsidian Vault" --slugs --json
```

Apply slug repair after reviewing the dry-run:

```bash
llm-wiki rebuild --vault "/Users/mars/Documents/Obsidian Vault" --slugs --apply
```

## Safety Rules

- Raw sources keep the complete selected input, including Markdown tables and code fences.
- Formal wiki pages link back to both `wiki/sources/` and `raw/sources/`.
- `append` actions only add to `## 补充与更新`; they do not rewrite old body text.
- High-risk quality warnings block commit by default.
- Slug repair defaults to dry-run.

## Development

Run tests:

```bash
/opt/anaconda3/bin/python3 -m pytest -q
```
