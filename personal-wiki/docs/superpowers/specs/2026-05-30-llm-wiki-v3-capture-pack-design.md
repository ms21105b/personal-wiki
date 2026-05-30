# LLM-Wiki V3: Safe Long Input and Low-Fragmentation Merge Design

## Summary

V3 focuses on two practical problems found during daily use:

- Full ChatGPT conversations often contain Markdown headings, tables, code blocks, and shell-looking text, so pasting them directly into a terminal is fragile.
- Short knowledge updates currently become too many small notes, with tags sometimes louder than the note body.

V3 keeps v1/v2 CLI compatibility, but adds a safer shell-first workflow:

```text
Long conversation -> /edit or /file -> Source + Capture Pack + up to 3 Atomic notes
Short update -> /i -> pending merge action -> commit appends to existing note
```

## Key Changes

- Safe input:
  - `/edit` creates a temporary Markdown file, opens it in an editor, then ingests the saved content.
  - `/file PATH` ingests an existing Markdown or text file.
  - `/i` remains the quick short-input path and still supports `/done` and `/cancel`.
  - `/clip` is deferred because clipboard permissions and accidental reads need more design.

- Capture Pack:
  - Adds `AI Knowledge/_Inbox/Packs/` and `AI Knowledge/Packs/`.
  - Long content defaults to one pending Capture Pack, one Source, and at most three Atomic notes.
  - Packs are committed as formal knowledge records, not discarded intermediate files.
  - Topics become lightweight navigation maps linking related Packs and Atomic notes.

- Short update merge:
  - Short input looks for one high-confidence approved Atomic note.
  - If exactly one match reaches the configured similarity threshold, ingest writes a pending merge action instead of a new note.
  - Commit appends the update to the target note under `## 补充与更新`, with a source link.
  - Low-confidence or ambiguous matches fall back to normal pending notes.

## Implementation Notes

- New data models:
  - `CapturePack`: title, one-sentence conclusion, structured summary, reusable points, do-not-split notes, follow-up questions, topics, tags, and source excerpt.
  - `MergeAction`: target note, confidence, append summary, source excerpt, and source link.
  - `IngestResult` now includes Pack paths and merge-action paths while preserving existing note fields.

- Workflow behavior:
  - `ingest(capture_pack=True)` writes Pack + capped Atomic notes.
  - `ingest(merge_short=True)` may write a pending merge action instead of a new Atomic note.
  - `review` lists Packs, merge actions, and Atomic notes as pending items with one ID sequence.
  - `commit` handles Packs, Atomic notes, and merge actions in one path.

- Compatibility:
  - Existing `llm-wiki ingest/review/commit` commands remain atomic-first.
  - Existing `--json`, `--input-file`, `--from-json`, and `--dry-run` behavior remains available.

## Test Plan

- Long input:
  - Markdown tables survive into Source records.
  - Capture Pack is written to `_Inbox/Packs/`.
  - Atomic output is capped at three notes.
  - Commit moves Pack, Atomic notes, and Source into formal directories.

- Short merge:
  - A unique high-confidence approved note produces a pending merge action.
  - Commit appends under `## 补充与更新`.
  - Existing note body is not rewritten.
  - Source link is included in the appended item.

- Shell:
  - `/file PATH` reads file content and ingests as Capture Pack.
  - `/edit` reads saved temporary Markdown content and ingests as Capture Pack.
  - `/i`, `/r`, `/ra`, `/c`, `/ca`, `/q` aliases work alongside long commands.

- Regression:
  - Full test suite: `/opt/anaconda3/bin/python3 -m pytest -q`.

## Assumptions

- V3 does not add an Obsidian plugin, browser capture, RAG ask, Git integration, clipboard ingest, or full readline autocompletion.
- `/edit` is the recommended path for full ChatGPT conversations.
- Automatic merging happens only on commit, never immediately after ingest.
- Merge actions append a new section item; they do not rewrite the existing note body or add tags by default.
- When matching is ambiguous, the agent prefers pending review over forced merging.
