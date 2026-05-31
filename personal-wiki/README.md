# LLM-Wiki Agent

A local single-user CLI for turning selected LLM chat fragments into a structured Obsidian wiki.

The v1 workflow is:

1. `llm-wiki config`
2. `llm-wiki ingest --vault "/path/to/Vault"`
3. `llm-wiki review --vault "/path/to/Vault"`
4. `llm-wiki commit --vault "/path/to/Vault" --ids 1`

The V4 workflow adds a Karpathy-style project wiki layer:

```bash
llm-wiki init-v4 --vault "/path/to/Vault"
llm-wiki ingest --v4 --vault "/path/to/Vault" --input-file selected-chat.md
llm-wiki review --v4 --vault "/path/to/Vault"
llm-wiki commit --v4 --vault "/path/to/Vault" --all
```

V4 writes the main reading surface under:

```text
AI Knowledge/
├── purpose.md
├── schema.md
├── raw/sources/
├── wiki/queries/
├── wiki/concepts/
├── wiki/comparisons/
├── wiki/synthesis/
├── wiki/entities/
├── wiki/sources/
└── .llm-wiki/inbox/
```

Use V4 for daily long conversations and short updates. V1/V2/V3 commands remain available for automation and compatibility.

The Vault path must already exist. On first use inside an existing Vault, the agent creates the `AI Knowledge/` tree.

List candidate Vaults:

```bash
llm-wiki vaults
```

Scan a specific folder:

```bash
llm-wiki vaults --root ~/Documents --max-depth 4
```

`ingest` supports two raw-fragment inputs:

- Paste mode: run `llm-wiki ingest ...`, paste the selected chat fragment, then type `END` on its own line.
- File mode: run `llm-wiki ingest --input-file selected-fragment.md ...` for saved snippets or scripted capture.

## Install

For local development from this repository:

```bash
python3 -m pip install -e .
```

Optional extras:

```bash
python3 -m pip install -e '.[openai]'      # Use the OpenAI SDK instead of HTTP fallback
python3 -m pip install -e '.[embeddings]' # Enable local sentence-transformers + Chroma dedupe
python3 -m pip install -e '.[quality]'    # Enable pypinyin slugs for Chinese titles
python3 -m pip install -e '.[all]'        # Install all optional enhancements
```

For an isolated wheel smoke test:

```bash
python3 -m pip wheel --no-build-isolation --no-deps -w /tmp/llm-wiki-dist .
python3 -m pip install /tmp/llm-wiki-dist/llm_wiki_agent-*.whl
```

After installation, run:

```bash
llm-wiki --help
```

Check live-readiness without modifying any Vault:

```bash
llm-wiki doctor
```

`doctor` reports whether the API key is available, which model/base URL are configured, whether configured Vault paths exist, and whether required/optional Python dependencies are importable. It never prints the API key value.

The live extractor prefers the `openai` SDK when installed. If the SDK is missing, it falls back to a standard-library OpenAI-compatible HTTP request against `{base_url}/chat/completions`, so API readiness mostly depends on the configured API key, model, base URL, and network access. Loopback endpoints such as `localhost`, `127.0.0.1`, and `::1` bypass system proxies so local model gateways can be tested directly.

## What It Writes

`ingest` writes pending content only under:

- `AI Knowledge/_Inbox/Atomic/`
- `AI Knowledge/_Inbox/Sources/`

It also creates or refreshes `AI Knowledge/AI 知识整理.base` immediately, so pending notes and sources can be inspected in Obsidian by `review_state`, `source_model`, and `updated`.

`commit` moves approved notes into:

- `AI Knowledge/Atomic/`
- `AI Knowledge/Sources/`

It also regenerates:

- `AI Knowledge/Topics/`
- `AI Knowledge/index.md`
- `AI Knowledge/整理日志.md`
- `AI Knowledge/AI 知识整理.base`

When `commit --resolve-merges` is used, merge candidates are resolved conservatively: the existing note's `相关链接` section receives a link to the newly approved note. The agent does not delete, overwrite, or rewrite the existing note's main content.

`commit --ids` uses the temporary numeric IDs shown by `review`. If an ID is stale or does not exist in the current pending list, the command fails instead of silently committing nothing.

For automation, use:

```bash
llm-wiki ingest --vault "/path/to/Vault" --input-file selected-fragment.md --json
llm-wiki review --vault "/path/to/Vault" --json
llm-wiki commit --vault "/path/to/Vault" --ids 1 --json
```

For V4 automation, use:

```bash
llm-wiki ingest --v4 --vault "/path/to/Vault" --input-file selected-chat.md --json
llm-wiki ingest --v4 --short --vault "/path/to/Vault" --input-file short-update.md --json
llm-wiki review --v4 --vault "/path/to/Vault" --json
llm-wiki commit --v4 --vault "/path/to/Vault" --ids 1,2 --json
llm-wiki rebuild --vault "/path/to/Vault"
```

To migrate an existing V3 tree without deleting source data:

```bash
llm-wiki migrate-v4 --vault "/path/to/Vault" --dry-run
llm-wiki migrate-v4 --vault "/path/to/Vault" --apply
```

`ingest --json` emits the source path, pending note paths, and extracted notes. `review --json` emits pending notes, tags, related links, and merge candidates. `commit --json` emits the committed count and final note paths.

## Rules

The agent combines built-in rules, global rules from `~/.llm-wiki/AGENTS.md`, and optional Vault-local rules from:

```text
{vault}/AI Knowledge/AGENTS.md
```

Source records preserve the full pasted fragment. Atomic notes keep only a short source excerpt.

During review, pending atomic notes link to their pending source record with `source_note: [[_Inbox/Sources/...]]`. On `commit`, the source record moves to `AI Knowledge/Sources/` and the approved atomic note is rewritten to `source_note: [[Sources/...]]`.

## Configuration

Without a config file, live extraction reads `OPENAI_API_KEY` from the environment and uses `gpt-4o-mini`. For OpenAI-compatible providers such as DeepSeek or Kimi, run:

```bash
llm-wiki config \
  --api-key '${ENV:YOUR_API_KEY_ENV_VAR}' \
  --model 'provider-model-name' \
  --base-url 'https://provider-compatible-endpoint/v1' \
  --vault '/path/to/Vault'
```

Common presets:

```bash
llm-wiki config --preset openai --vault '/path/to/Vault'
llm-wiki config --preset deepseek --vault '/path/to/Vault'
llm-wiki config --preset kimi --vault '/path/to/Vault'
llm-wiki config --preset doubao --vault '/path/to/Vault'
```

Presets fill `base_url`, default `model`, and API key environment variable. You can still override any of them with `--api-key`, `--model`, or `--base-url`.

Set `LLM_WIKI_CONFIG_DIR=/path/to/config-dir` to keep config, rules, and embedding state outside the default `~/.llm-wiki` directory. This is useful for tests and local dry runs.

## Local Fixture Runs

Use `--from-json` to exercise the full Obsidian write/review/commit workflow without calling a live LLM:

```bash
llm-wiki ingest \
  --vault "/path/to/Vault" \
  --platform chatgpt \
  --model gpt-4o \
  --input-file selected-fragment.md \
  --from-json examples/extracted-notes.json
```

The JSON file must be the same strict array shape returned by the live extractor: `title`, `core_conclusion`, `scenarios`, `mechanism`, `caveats`, `related_topics`, `source_excerpt`, `tags`, and `confidence`.

## Deduplication

Deduplication always has a safe fallback. By default the agent uses lightweight title/keyword similarity so `ingest` never depends on model downloads.

To opt into the local embedding path, install the `embeddings` extra and run with:

```bash
LLM_WIKI_ENABLE_EMBEDDINGS=1 llm-wiki ingest --vault "/path/to/Vault"
```

When enabled, the agent tries `sentence-transformers` with `shibing624/text2vec-base-chinese` and a persistent Chroma store under `~/.llm-wiki/embeddings/`. If the local model or Chroma store is unavailable, it falls back to lightweight dedupe and still writes pending notes.

## Development

Run tests:

```bash
PYTHONPATH=src python3 -m pytest -q
```
