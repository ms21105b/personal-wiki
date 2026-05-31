# LLM-Wiki V4 Karpathy Structure Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement the V4 Karpathy-style wiki workflow described in `docs/superpowers/specs/2026-05-31-llm-wiki-v4-karpathy-structure-design.md`.

**Architecture:** Add focused V4 models and workflow methods while keeping the existing V1/V2/V3 paths intact. V4 stores pending state under `AI Knowledge/.llm-wiki/inbox/`, formal reading pages under `AI Knowledge/wiki/`, and immutable raw sources under `AI Knowledge/raw/sources/`.

**Tech Stack:** Python, Typer, Rich, Pydantic, PyYAML, existing Markdown/frontmatter helpers, pytest.

---

### Task 1: V4 Models and Fixture Extractor

**Files:**
- Modify: `src/llm_wiki/models.py`
- Modify: `src/llm_wiki/extractor.py`
- Test: `tests/test_extractor.py`

- [ ] **Step 1: Write failing tests**

Add tests that parse this JSON shape:

```python
def test_parse_v4_long_output_accepts_query_and_proposals():
    content = '{"query":{"title":"Agent Tool Design","one_sentence":"Tools should be narrow and readable.","summary":["A"],"key_takeaways":["B"],"follow_up_questions":["C"],"topics":["Agent 工具"],"tags":["agent/tooling"],"source_excerpt":"Tools should be narrow"},"proposals":[{"type":"concept_update","target_title":"Agent Tool Design","action":"append","confidence":"high","summary":"Append this","rationale":"Existing concept","source_excerpt":"Tools should be narrow"}]}'
    query, proposals = parse_v4_capture(content)
    assert query.title == "Agent Tool Design"
    assert proposals[0].target_title == "Agent Tool Design"
```

- [ ] **Step 2: Run test to verify it fails**

Run:

```bash
/opt/anaconda3/bin/python3 -m pytest tests/test_extractor.py::test_parse_v4_long_output_accepts_query_and_proposals -q
```

Expected: fail because `parse_v4_capture` does not exist.

- [ ] **Step 3: Implement models and parser**

Add `QueryNote`, `WikiProposal`, and parser helpers in the existing style:

```python
class QueryNote(BaseModel):
    title: str
    one_sentence: str
    summary: list[str] = Field(default_factory=list)
    key_takeaways: list[str] = Field(default_factory=list)
    follow_up_questions: list[str] = Field(default_factory=list)
    topics: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=lambda: ["ai/llm"])
    source_excerpt: str


class WikiProposal(BaseModel):
    type: str
    target_title: str
    action: str
    confidence: str = "medium"
    summary: str
    rationale: str = ""
    source_excerpt: str
```

- [ ] **Step 4: Verify parser tests pass**

Run:

```bash
/opt/anaconda3/bin/python3 -m pytest tests/test_extractor.py -q
```

Expected: all extractor tests pass.

### Task 2: V4 Tree Initialization

**Files:**
- Modify: `src/llm_wiki/workflow.py`
- Modify: `src/llm_wiki/cli.py`
- Test: `tests/test_workflow.py`
- Test: `tests/test_cli.py`

- [ ] **Step 1: Write failing tests**

Add tests for:

```python
def test_init_v4_creates_karpathy_tree(tmp_path):
    app = LlmWikiApp(config_dir=tmp_path / "config")
    vault = tmp_path / "Vault"
    vault.mkdir()
    app.init_v4(vault=vault)
    assert (vault / "AI Knowledge" / "purpose.md").exists()
    assert (vault / "AI Knowledge" / "schema.md").exists()
    assert (vault / "AI Knowledge" / "wiki" / "overview.md").exists()
    assert (vault / "AI Knowledge" / ".llm-wiki" / "inbox" / "actions").is_dir()
```

- [ ] **Step 2: Run test to verify it fails**

Run:

```bash
/opt/anaconda3/bin/python3 -m pytest tests/test_workflow.py::test_init_v4_creates_karpathy_tree -q
```

Expected: fail because `init_v4` does not exist.

- [ ] **Step 3: Implement `init_v4` and `llm-wiki init-v4`**

Create directories and only write default `purpose.md` and `schema.md` if missing.

- [ ] **Step 4: Verify initialization tests pass**

Run:

```bash
/opt/anaconda3/bin/python3 -m pytest tests/test_workflow.py tests/test_cli.py -q
```

Expected: tests pass.

### Task 3: V4 Long Ingest and Review

**Files:**
- Modify: `src/llm_wiki/workflow.py`
- Modify: `src/llm_wiki/extractor.py`
- Modify: `src/llm_wiki/cli.py`
- Test: `tests/test_workflow.py`

- [ ] **Step 1: Write failing tests**

Test that V4 long ingest writes pending query, source, and actions:

```python
def test_v4_ingest_writes_query_source_and_action(tmp_path):
    extractor = JsonFileExtractor(str(tmp_path / "v4.json"))
    app = LlmWikiApp(config_dir=tmp_path / "config", extractor=extractor)
    vault = tmp_path / "Vault"
    vault.mkdir()
    app.init_v4(vault=vault)
    result = app.ingest_v4(vault=vault, raw_text="raw markdown", platform="chatgpt", model="gpt-4o")
    assert result.query_paths
    assert result.action_paths
    assert result.source_path
```

- [ ] **Step 2: Run test to verify it fails**

Run:

```bash
/opt/anaconda3/bin/python3 -m pytest tests/test_workflow.py::test_v4_ingest_writes_query_source_and_action -q
```

Expected: fail because `ingest_v4` does not exist.

- [ ] **Step 3: Implement `ingest_v4`**

Write pending files under:

```text
AI Knowledge/.llm-wiki/inbox/sources/
AI Knowledge/.llm-wiki/inbox/queries/
AI Knowledge/.llm-wiki/inbox/actions/
```

- [ ] **Step 4: Verify tests pass**

Run:

```bash
/opt/anaconda3/bin/python3 -m pytest tests/test_workflow.py -q
```

Expected: workflow tests pass.

### Task 4: V4 Commit and Rebuild

**Files:**
- Modify: `src/llm_wiki/workflow.py`
- Modify: `src/llm_wiki/cli.py`
- Test: `tests/test_workflow.py`

- [ ] **Step 1: Write failing tests**

Add tests that commit moves query/source and creates or appends concept pages.

- [ ] **Step 2: Run test to verify it fails**

Run:

```bash
/opt/anaconda3/bin/python3 -m pytest tests/test_workflow.py::test_v4_commit_moves_query_and_source -q
```

Expected: fail because `commit_v4` does not exist.

- [ ] **Step 3: Implement `commit_v4` and `rebuild_v4`**

Commit selected pending items, then regenerate:

```text
AI Knowledge/wiki/overview.md
AI Knowledge/wiki/index.md
AI Knowledge/wiki/log.md
AI Knowledge/AI 知识整理.base
```

- [ ] **Step 4: Verify tests pass**

Run:

```bash
/opt/anaconda3/bin/python3 -m pytest tests/test_workflow.py -q
```

Expected: workflow tests pass.

### Task 5: V4 Migration

**Files:**
- Modify: `src/llm_wiki/workflow.py`
- Modify: `src/llm_wiki/cli.py`
- Test: `tests/test_workflow.py`

- [ ] **Step 1: Write failing tests**

Add dry-run and apply migration tests for V3 `Packs`, `Atomic`, `Sources`, and `Topics`.

- [ ] **Step 2: Run test to verify it fails**

Run:

```bash
/opt/anaconda3/bin/python3 -m pytest tests/test_workflow.py::test_migrate_v4_dry_run_writes_nothing -q
```

Expected: fail because migration does not exist.

- [ ] **Step 3: Implement migration**

Dry run returns a plan. Apply copies legacy files into V4 destinations and preserves originals.

- [ ] **Step 4: Verify migration tests pass**

Run:

```bash
/opt/anaconda3/bin/python3 -m pytest tests/test_workflow.py -q
```

Expected: workflow tests pass.

### Task 6: Shell Integration and Regression

**Files:**
- Modify: `src/llm_wiki/shell.py`
- Modify: `README.md`
- Modify: `docs/LLM-Wiki-Agent-使用说明.md`
- Test: `tests/test_shell.py`
- Test: full suite

- [ ] **Step 1: Write failing shell tests**

Add tests that V4-initialized Vaults route `/file`, `/edit`, and `/i` to V4 behavior.

- [ ] **Step 2: Run test to verify it fails**

Run:

```bash
/opt/anaconda3/bin/python3 -m pytest tests/test_shell.py -q
```

Expected: fail before shell integration.

- [ ] **Step 3: Implement shell routing and docs**

If `AI Knowledge/schema.md` and `AI Knowledge/wiki/` exist, use V4 behavior.

- [ ] **Step 4: Final verification**

Run:

```bash
/opt/anaconda3/bin/python3 -m pytest -q
git diff --check
```

Expected: tests pass and diff check has no output.
