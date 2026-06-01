from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from datetime import datetime

import yaml
import pytest

from llm_wiki import extractor as extractor_module
from llm_wiki.models import CapturePack, ExtractedNote, QueryNote, WikiProposal
from llm_wiki.workflow import LlmWikiApp
from llm_wiki.markdown import read_markdown, write_markdown


class FakeExtractor:
    def extract(self, raw_text: str, rules: str) -> list[ExtractedNote]:
        assert "One atomic note" in rules
        return [
            ExtractedNote(
                title="LLM Wiki 方法",
                core_conclusion="LLM wiki keeps raw sources separate from compiled notes.",
                scenarios="整理高价值模型对话。",
                mechanism="先保存完整来源，再生成原子卡片并链接主题。",
                caveats="旧笔记更新必须先审核。",
                related_topics=["LLM Wiki"],
                source_excerpt="raw sources separate from compiled notes",
                tags=["ai/llm", "knowledge/wiki"],
                confidence="high",
            )
        ]


class FakePackExtractor(FakeExtractor):
    def extract_capture(self, raw_text: str, rules: str) -> tuple[CapturePack, list[ExtractedNote]]:
        return (
            CapturePack(
                title="大模型幻觉机制",
                one_sentence="大模型幻觉来自预测下一个 token 与事实检索之间的错位。",
                structured_summary=[
                    "模型根据上下文预测最可能的下一个 token。",
                    "缺少外部验证时容易生成看似合理但错误的内容。",
                ],
                reusable_points=["大模型幻觉的根本原因", "外部验证降低幻觉"],
                do_not_split=["临时例子和重复解释保留在 Pack 中。"],
                follow_up_questions=["RAG 是否能完全解决幻觉？"],
                topics=["大模型可靠性"],
                tags=["ai/llm"],
                source_excerpt="大模型产生幻觉的根本原因是预测而非事实检索。",
            ),
            [
                ExtractedNote(
                    title="大模型幻觉的根本原因",
                    core_conclusion="幻觉来自预测机制和事实检索之间的错位。",
                    scenarios="判断模型回答是否需要外部验证。",
                    mechanism="模型根据上下文预测 token，而不是天然检索事实。",
                    caveats="并非所有错误都来自同一原因。",
                    related_topics=["大模型可靠性"],
                    source_excerpt="预测最可能的下一个 token",
                    tags=["ai/llm"],
                    confidence="high",
                ),
                ExtractedNote(
                    title="外部验证降低幻觉",
                    core_conclusion="搜索、文件读取和测试能降低幻觉风险。",
                    scenarios="处理最新事实、API、政策或代码行为。",
                    mechanism="通过外部证据校验模型输出。",
                    caveats="工具结果本身也要检查。",
                    related_topics=["大模型可靠性"],
                    source_excerpt="缺少外部验证",
                    tags=["ai/verification"],
                    confidence="high",
                ),
                ExtractedNote(
                    title="第三条应被截断",
                    core_conclusion="V3 最多保留 3 个 Atomic。",
                    scenarios="测试上限。",
                    mechanism="截断。",
                    caveats="无。",
                    related_topics=["大模型可靠性"],
                    source_excerpt="最多 3 个",
                    tags=["ai/llm"],
                    confidence="medium",
                ),
                ExtractedNote(
                    title="第四条不应写入",
                    core_conclusion="超过上限的 atomic 不写入。",
                    scenarios="测试上限。",
                    mechanism="截断。",
                    caveats="无。",
                    related_topics=["大模型可靠性"],
                    source_excerpt="超过上限",
                    tags=["ai/llm"],
                    confidence="medium",
                ),
            ],
        )


class FakeV4Extractor(FakeExtractor):
    def extract_v4_capture(self, raw_text: str, rules: str) -> tuple[QueryNote, list[WikiProposal]]:
        assert "Schema" in rules
        return (
            QueryNote(
                title="Agent Tool Design Session",
                one_sentence="Agent tools should be narrow, readable, and easy to recover from.",
                summary=["The conversation explains tool design as a reliability skill."],
                key_takeaways=["Use focused tool contracts.", "Make errors readable."],
                follow_up_questions=["How should tool descriptions be evaluated?"],
                topics=["Agent 工具设计"],
                tags=["agent/tooling", "ai/agent"],
                source_excerpt="Tools should be narrow and readable.",
            ),
            [
                WikiProposal(
                    type="concept_update",
                    target_title="Agent Tool Design",
                    action="append",
                    confidence="high",
                    summary="Tool contracts should stay narrow and error messages readable.",
                    definition="Focused tool contracts make agent behavior easier to inspect.",
                    scenarios="Designing agent tool APIs.",
                    mechanism="Keep responsibilities narrow and errors readable.",
                    boundaries="Do not hide unrelated behavior inside one tool.",
                    rationale="This updates an existing concept.",
                    source_excerpt="narrow and readable",
                )
            ],
        )


def test_ingest_writes_pending_source_and_atomic_note_to_inbox(tmp_path: Path) -> None:
    vault = tmp_path / "Vault"
    vault.mkdir()
    app = LlmWikiApp(config_dir=tmp_path / "config", extractor=FakeExtractor())
    today = datetime.now().strftime("%Y-%m-%d")

    result = app.ingest(
        vault=vault,
        raw_text="ChatGPT explained that raw sources should stay separate from compiled wiki notes.",
        platform="chatgpt",
        model="gpt-4o",
    )

    assert result.written is True
    source = vault / "AI Knowledge" / "_Inbox" / "Sources" / f"{today}-001.md"
    note = vault / "AI Knowledge" / "_Inbox" / "Atomic" / "llm-wiki-fang-fa.md"
    assert source.exists()
    assert note.exists()
    assert "ChatGPT explained" in source.read_text()
    source_meta, _ = read_markdown(source)
    assert source_meta["source_platform"] == "chatgpt"
    assert source_meta["source_model"] == "gpt-4o"
    assert source_meta["updated"] == today
    note_text = note.read_text()
    assert "review_state: pending" in note_text
    note_meta, _ = read_markdown(note)
    assert note_meta["source_note"] == f"[[_Inbox/Sources/{today}-001]]"
    assert "[[Topics/LLM Wiki]]" in note_text
    assert "raw sources separate from compiled notes" in note_text
    base = yaml.safe_load((vault / "AI Knowledge" / "AI 知识整理.base").read_text())
    assert base["views"][0]["name"] == "Pending"


def test_init_v4_creates_karpathy_tree_and_is_idempotent(tmp_path: Path) -> None:
    vault = tmp_path / "Vault"
    vault.mkdir()
    app = LlmWikiApp(config_dir=tmp_path / "config", extractor=FakeExtractor())

    app.init_v4(vault=vault)
    (vault / "AI Knowledge" / "purpose.md").write_text("# Custom Purpose\n")
    app.init_v4(vault=vault)

    root = vault / "AI Knowledge"
    assert (root / "purpose.md").read_text() == "# Custom Purpose\n"
    assert (root / "schema.md").exists()
    assert (root / "raw" / "sources").is_dir()
    assert (root / "raw" / "assets").is_dir()
    assert (root / "wiki" / "overview.md").exists()
    assert (root / "wiki" / "index.md").exists()
    assert (root / "wiki" / "log.md").exists()
    assert (root / "wiki" / "concepts").is_dir()
    assert (root / ".llm-wiki" / "inbox" / "actions").is_dir()
    assert (root / ".llm-wiki" / "history").is_dir()


def test_v4_ingest_writes_query_source_and_action(tmp_path: Path) -> None:
    vault = tmp_path / "Vault"
    vault.mkdir()
    app = LlmWikiApp(config_dir=tmp_path / "config", extractor=FakeV4Extractor())
    app.init_v4(vault=vault)

    result = app.ingest_v4(
        vault=vault,
        raw_text="## ChatGPT\n\n| topic | point |\n| --- | --- |\n| tools | narrow |",
        platform="chatgpt",
        model="gpt-4o",
    )

    assert result.written is True
    assert result.source_path is not None
    assert result.query_paths
    assert result.action_paths
    assert result.source_path.parent == vault / "AI Knowledge" / ".llm-wiki" / "inbox" / "sources"
    assert result.query_paths[0].parent == vault / "AI Knowledge" / ".llm-wiki" / "inbox" / "queries"
    assert result.action_paths[0].parent == vault / "AI Knowledge" / ".llm-wiki" / "inbox" / "actions"
    assert "| tools | narrow |" in result.source_path.read_text()
    query_meta, query_body = read_markdown(result.query_paths[0])
    assert query_meta["type"] == "query-note"
    assert query_meta["review_state"] == "pending"
    assert "Agent tools should be narrow" in query_body
    action_meta, action_body = read_markdown(result.action_paths[0])
    assert action_meta["type"] == "wiki-action"
    assert action_meta["target_type"] == "concept"
    assert action_meta["action"] == "append"
    assert "Tool contracts should stay narrow" in action_body


def test_v4_review_lists_pending_query_and_actions(tmp_path: Path) -> None:
    vault = tmp_path / "Vault"
    vault.mkdir()
    app = LlmWikiApp(config_dir=tmp_path / "config", extractor=FakeV4Extractor())
    app.init_v4(vault=vault)
    app.ingest_v4(vault=vault, raw_text="Agent tools", platform="chatgpt", model="gpt-4o")

    pending = app.review_v4(vault=vault)

    assert [item.kind for item in pending] == ["query-note", "wiki-action"]
    assert pending[0].title == "Agent Tool Design Session"
    assert pending[1].title == "Append concept: Agent Tool Design"


def test_v4_commit_moves_query_source_and_appends_concept(tmp_path: Path) -> None:
    vault = tmp_path / "Vault"
    vault.mkdir()
    app = LlmWikiApp(config_dir=tmp_path / "config", extractor=FakeV4Extractor())
    app.init_v4(vault=vault)
    concept = vault / "AI Knowledge" / "wiki" / "concepts" / "agent-tool-design.md"
    write_markdown(
        concept,
        {
            "title": "Agent Tool Design",
            "type": "concept",
            "review_state": "approved",
            "updated": "2026-05-30",
            "tags": ["agent/tooling"],
        },
        """# Agent Tool Design

## 核心定义
旧定义。

## 补充与更新
""",
    )
    app.ingest_v4(vault=vault, raw_text="Agent tools should be focused.", platform="chatgpt", model="gpt-4o")

    result = app.commit_v4(vault=vault, all_notes=True)

    assert result.committed == 2
    assert (vault / "AI Knowledge" / "wiki" / "queries" / "agent-tool-design-session.md").exists()
    assert not any((vault / "AI Knowledge" / ".llm-wiki" / "inbox" / "queries").glob("*.md"))
    assert not any((vault / "AI Knowledge" / ".llm-wiki" / "inbox" / "actions").glob("*.md"))
    assert any((vault / "AI Knowledge" / "raw" / "sources").glob("*.md"))
    assert any((vault / "AI Knowledge" / "wiki" / "sources").glob("*.md"))
    _, concept_body = read_markdown(concept)
    assert "Tool contracts should stay narrow" in concept_body
    assert "wiki/sources/" in concept_body
    assert "Agent Tool Design Session" in (vault / "AI Knowledge" / "wiki" / "overview.md").read_text()
    assert "Agent Tool Design" in (vault / "AI Knowledge" / "wiki" / "index.md").read_text()
    assert "v4 commit" in (vault / "AI Knowledge" / "wiki" / "log.md").read_text()


def test_v5_create_action_builds_structured_page_and_source_backlinks(tmp_path: Path) -> None:
    vault = tmp_path / "Vault"
    vault.mkdir()

    class StructuredV5Extractor(FakeExtractor):
        def extract_v4_capture(self, raw_text: str, rules: str) -> tuple[QueryNote, list[WikiProposal]]:
            return (
                QueryNote(
                    title="Agent Evaluation Workflow",
                    one_sentence="Agent evaluation should layer unit, behavior, e2e, and regression checks.",
                    summary=["Evaluation works best when tests are layered."],
                    key_takeaways=["Regression cases should come from real failures."],
                    follow_up_questions=["How should LLM-as-Judge be calibrated?"],
                    topics=["Agent Evaluation"],
                    tags=["agent/evaluation"],
                    source_excerpt="unit, behavior, e2e, and regression checks",
                ),
                [
                    WikiProposal(
                        type="concept_update",
                        target_title="Agent Evaluation Pyramid",
                        action="create",
                        confidence="high",
                        summary="A layered testing model for agent systems.",
                        definition="Agent evaluation pyramid means testing tools, behavior, full workflows, and regressions in separate layers.",
                        scenarios="Designing reliable AI agent products before release.",
                        mechanism="Start with deterministic tool tests, then mock behavior tests, then e2e judge checks, then regression suites.",
                        boundaries="It does not replace product judgment or human review for ambiguous tasks.",
                        rationale="The source introduces a reusable testing model.",
                        source_excerpt="unit, behavior, e2e, and regression checks",
                    )
                ],
            )

    app = LlmWikiApp(config_dir=tmp_path / "config", extractor=StructuredV5Extractor())
    app.init_v4(vault=vault)
    app.ingest_v4(vault=vault, raw_text="Agent testing pyramid.", platform="chatgpt", model="gpt-4o")

    result = app.commit_v4(vault=vault, all_notes=True)

    assert result.committed == 2
    concept = vault / "AI Knowledge" / "wiki" / "concepts" / "agent-evaluation-pyramid.md"
    meta, body = read_markdown(concept)
    assert meta["type"] == "concept"
    assert meta["quality_warnings"] == []
    assert "Agent evaluation pyramid means" in body
    assert "Designing reliable AI agent products" in body
    assert "deterministic tool tests" in body
    assert "does not replace product judgment" in body
    source_summary = next((vault / "AI Knowledge" / "wiki" / "sources").glob("*.md"))
    source_body = source_summary.read_text()
    assert "[[wiki/queries/agent-evaluation-workflow|Agent Evaluation Workflow]]" in source_body
    assert "[[wiki/concepts/agent-evaluation-pyramid|Agent Evaluation Pyramid]]" in source_body


def test_v5_commit_blocks_high_risk_meta_instruction_action(tmp_path: Path) -> None:
    vault = tmp_path / "Vault"
    vault.mkdir()

    class BadV5Extractor(FakeExtractor):
        def extract_v4_capture(self, raw_text: str, rules: str) -> tuple[QueryNote, list[WikiProposal]]:
            return (
                QueryNote(
                    title="Bad Agent Page",
                    one_sentence="This fixture includes a bad proposal.",
                    summary=["Bad proposal."],
                    key_takeaways=[],
                    follow_up_questions=[],
                    topics=["Agent"],
                    tags=["agent"],
                    source_excerpt="Create a new concept page",
                ),
                [
                    WikiProposal(
                        type="concept_update",
                        target_title="Bad Agent Page",
                        action="create",
                        confidence="high",
                        summary="Create a new concept page describing the agent testing pyramid.",
                        definition="Create a new concept page describing the agent testing pyramid.",
                        scenarios="",
                        mechanism="",
                        boundaries="",
                        rationale="Bad fixture.",
                        source_excerpt="Create a new concept page",
                    )
                ],
            )

    app = LlmWikiApp(config_dir=tmp_path / "config", extractor=BadV5Extractor())
    app.init_v4(vault=vault)
    app.ingest_v4(vault=vault, raw_text="Bad action.", platform="chatgpt", model="gpt-4o")
    pending = app.review_v4(vault=vault)

    assert "meta-instruction" in pending[1].quality_warnings
    with pytest.raises(ValueError, match="quality warnings"):
        app.commit_v4(vault=vault, all_notes=True)
    assert not (vault / "AI Knowledge" / "wiki" / "concepts" / "bad-agent-page.md").exists()


def test_v5_rebuild_omits_empty_bullets_and_reports_unreadable_slugs(tmp_path: Path) -> None:
    vault = tmp_path / "Vault"
    vault.mkdir()
    app = LlmWikiApp(config_dir=tmp_path / "config", extractor=FakeExtractor())
    app.init_v4(vault=vault)
    unreadable = vault / "AI Knowledge" / "wiki" / "concepts" / "u5de5-u5177.md"
    write_markdown(
        unreadable,
        {
            "title": "工具",
            "type": "concept",
            "review_state": "approved",
            "updated": "2026-05-31",
        },
        "# 工具\n\n## 核心定义\n工具。\n",
    )

    app.rebuild_v4(vault=vault)
    health = app.health_v4(vault=vault)
    plan = app.rebuild_slugs_v4(vault=vault, dry_run=True, apply=False)

    overview = (vault / "AI Knowledge" / "wiki" / "overview.md").read_text()
    assert "\n- \n" not in overview
    assert health["unreadable_slugs"] == ["AI Knowledge/wiki/concepts/u5de5-u5177.md"]
    assert plan["dry_run"] is True
    assert plan["renames"][0]["from"].endswith("u5de5-u5177.md")
    assert plan["renames"][0]["to"].endswith("工具.md")


def test_v5_slug_apply_renames_file_and_rewrites_links(tmp_path: Path) -> None:
    vault = tmp_path / "Vault"
    vault.mkdir()
    app = LlmWikiApp(config_dir=tmp_path / "config", extractor=FakeExtractor())
    app.init_v4(vault=vault)
    unreadable = vault / "AI Knowledge" / "wiki" / "concepts" / "u5de5-u5177.md"
    write_markdown(unreadable, {"title": "工具", "type": "concept", "review_state": "approved"}, "# 工具\n")
    query = vault / "AI Knowledge" / "wiki" / "queries" / "tool-query.md"
    write_markdown(
        query,
        {"title": "Tool Query", "type": "query-note", "review_state": "approved"},
        "# Tool Query\n\n- [[wiki/concepts/u5de5-u5177|工具]]\n",
    )

    result = app.rebuild_slugs_v4(vault=vault, dry_run=False, apply=True)

    renamed = vault / "AI Knowledge" / "wiki" / "concepts" / "工具.md"
    assert result["dry_run"] is False
    assert renamed.exists()
    assert not unreadable.exists()
    assert "[[wiki/concepts/工具|工具]]" in query.read_text()


def test_v4_short_ingest_creates_append_action_for_unique_concept(tmp_path: Path) -> None:
    vault = tmp_path / "Vault"
    vault.mkdir()
    app = LlmWikiApp(config_dir=tmp_path / "config", extractor=FakeExtractor())
    app.init_v4(vault=vault)
    concept = vault / "AI Knowledge" / "wiki" / "concepts" / "llm-wiki-fang-fa.md"
    write_markdown(
        concept,
        {
            "title": "LLM Wiki 方法",
            "type": "concept",
            "review_state": "approved",
            "updated": "2026-05-30",
        },
        "# LLM Wiki 方法\n\n## 核心定义\n旧定义。\n\n## 补充与更新\n",
    )

    result = app.ingest_v4_short(
        vault=vault,
        raw_text="补充：LLM Wiki 要保留 raw source。",
        platform="chatgpt",
        model="gpt-4o",
    )

    assert result.query_paths == []
    assert len(result.action_paths) == 1
    action_meta, action_body = read_markdown(result.action_paths[0])
    assert action_meta["type"] == "wiki-action"
    assert action_meta["target_title"] == "LLM Wiki 方法"
    assert action_meta["target_path"] == "AI Knowledge/wiki/concepts/llm-wiki-fang-fa.md"
    assert "LLM wiki keeps raw sources separate" in action_body


def test_migrate_v4_dry_run_writes_nothing(tmp_path: Path) -> None:
    vault = tmp_path / "Vault"
    root = vault / "AI Knowledge"
    (root / "Packs").mkdir(parents=True)
    (root / "Atomic").mkdir()
    (root / "Sources").mkdir()
    (root / "Topics").mkdir()
    (root / "Packs" / "pack.md").write_text("# Pack\n")
    (root / "Atomic" / "concept.md").write_text("# Concept\n")
    (root / "Sources" / "2026-05-31-001.md").write_text("# Source\n")
    (root / "Topics" / "Topic.md").write_text("# Topic\n")
    app = LlmWikiApp(config_dir=tmp_path / "config", extractor=FakeExtractor())

    result = app.migrate_v4(vault=vault, dry_run=True, apply=False)

    assert result["dry_run"] is True
    assert result["counts"]["packs"] == 1
    assert result["counts"]["atomic"] == 1
    assert result["counts"]["sources"] == 1
    assert result["counts"]["topics"] == 1
    assert not (root / "wiki").exists()
    assert not (root / "legacy").exists()


def test_migrate_v4_apply_copies_legacy_files_without_deleting_sources(tmp_path: Path) -> None:
    vault = tmp_path / "Vault"
    root = vault / "AI Knowledge"
    (root / "Packs").mkdir(parents=True)
    (root / "Atomic").mkdir()
    (root / "Sources").mkdir()
    (root / "Topics").mkdir()
    write_markdown(root / "Packs" / "pack.md", {"title": "Pack", "type": "capture-pack"}, "# Pack\n")
    write_markdown(root / "Atomic" / "concept.md", {"title": "Concept", "type": "atomic-note"}, "# Concept\n")
    write_markdown(root / "Sources" / "2026-05-31-001.md", {"type": "source"}, "# Source\n")
    (root / "Topics" / "Topic.md").write_text("# Topic\n")
    app = LlmWikiApp(config_dir=tmp_path / "config", extractor=FakeExtractor())

    result = app.migrate_v4(vault=vault, dry_run=False, apply=True)

    assert result["dry_run"] is False
    assert (root / "wiki" / "queries" / "pack.md").exists()
    assert (root / "wiki" / "concepts" / "concept.md").exists()
    assert (root / "raw" / "sources" / "2026-05-31-001.md").exists()
    assert (root / "wiki" / "sources" / "2026-05-31-001.md").exists()
    assert (root / "legacy" / "Topics" / "Topic.md").exists()
    assert (root / "Packs" / "pack.md").exists()
    assert (root / "Sources" / "2026-05-31-001.md").exists()
    assert "Pack" in (root / "wiki" / "index.md").read_text()


def test_capture_pack_ingest_writes_pack_and_caps_atomics(tmp_path: Path) -> None:
    vault = tmp_path / "Vault"
    vault.mkdir()
    app = LlmWikiApp(config_dir=tmp_path / "config", extractor=FakePackExtractor())
    today = datetime.now().strftime("%Y-%m-%d")

    result = app.ingest(
        vault=vault,
        raw_text="| 原因 | 说明 |\n| --- | --- |\n| 幻觉 | 预测而非检索 |",
        platform="chatgpt",
        model="gpt-4o",
        capture_pack=True,
    )

    assert result.written is True
    assert len(result.pack_paths) == 1
    assert len(result.note_paths) == 3
    source = vault / "AI Knowledge" / "_Inbox" / "Sources" / f"{today}-001.md"
    pack = result.pack_paths[0]
    assert pack.exists()
    assert "大模型幻觉来自预测下一个 token" in pack.read_text()
    assert "| 幻觉 | 预测而非检索 |" in source.read_text()
    pack_meta, _ = read_markdown(pack)
    assert pack_meta["type"] == "capture-pack"
    assert pack_meta["review_state"] == "pending"
    assert pack_meta["source_note"] == f"[[_Inbox/Sources/{today}-001]]"
    assert pack_meta["atomic_count"] == 3
    assert not any(path.name.startswith("u7b2c-u56db") for path in (vault / "AI Knowledge" / "_Inbox" / "Atomic").glob("*.md"))


def test_commit_moves_pack_atomic_and_source_and_updates_topic_map(tmp_path: Path) -> None:
    vault = tmp_path / "Vault"
    vault.mkdir()
    app = LlmWikiApp(config_dir=tmp_path / "config", extractor=FakePackExtractor())
    today = datetime.now().strftime("%Y-%m-%d")
    app.ingest(
        vault=vault,
        raw_text="大模型幻觉机制完整对话。",
        platform="chatgpt",
        model="gpt-4o",
        capture_pack=True,
    )

    result = app.commit(vault=vault, all_notes=True)

    assert result.committed == 4
    final_pack = next((vault / "AI Knowledge" / "Packs").glob("*.md"))
    final_source = vault / "AI Knowledge" / "Sources" / f"{today}-001.md"
    assert final_pack.exists()
    assert final_source.exists()
    assert not any((vault / "AI Knowledge" / "_Inbox" / "Packs").glob("*.md"))
    pack_meta, _ = read_markdown(final_pack)
    assert pack_meta["review_state"] == "approved"
    assert pack_meta["source_note"] == f"[[Sources/{today}-001]]"
    topic = vault / "AI Knowledge" / "Topics" / "大模型可靠性.md"
    topic_text = topic.read_text()
    assert f"[[../Packs/{final_pack.stem}]]" in topic_text
    assert "[[../Atomic/" in topic_text


def test_short_ingest_creates_merge_action_and_commit_appends_existing_note(tmp_path: Path) -> None:
    vault = tmp_path / "Vault"
    vault.mkdir()
    existing = vault / "AI Knowledge" / "Atomic" / "llm-wiki-fang-fa.md"
    write_markdown(
        existing,
        {
            "title": "LLM Wiki 方法",
            "type": "atomic-note",
            "review_state": "approved",
            "tags": ["ai/llm"],
            "related": ["[[Topics/LLM Wiki]]"],
        },
        "# LLM Wiki 方法\n\n## 核心结论\n旧内容。\n",
    )
    app = LlmWikiApp(config_dir=tmp_path / "config", extractor=FakeExtractor())

    result = app.ingest(
        vault=vault,
        raw_text="补充：raw source 必须完整保留，方便追溯。",
        platform="chatgpt",
        model="gpt-4o",
        merge_short=True,
    )

    assert result.note_paths == []
    assert len(result.merge_action_paths) == 1
    pending = app.review(vault=vault)
    assert pending[0].kind == "merge-action"
    assert pending[0].title == "Merge into LLM Wiki 方法"

    commit = app.commit(vault=vault, ids=[1])

    assert commit.committed == 1
    _, body = read_markdown(existing)
    assert "## 补充与更新" in body
    assert "raw sources separate from compiled notes" in body
    assert "[[Sources/" in body


def test_dry_run_does_not_write_files(tmp_path: Path) -> None:
    vault = tmp_path / "Vault"
    vault.mkdir()
    app = LlmWikiApp(config_dir=tmp_path / "config", extractor=FakeExtractor())

    result = app.ingest(
        vault=vault,
        raw_text="A useful LLM wiki fragment.",
        platform="kimi",
        model="moonshot-v1",
        dry_run=True,
    )

    assert result.written is False
    assert len(result.notes) == 1
    assert not (vault / "AI Knowledge").exists()


def test_ingest_can_extract_through_openai_compatible_http_fallback(
    tmp_path: Path, monkeypatch
) -> None:
    vault = tmp_path / "Vault"
    vault.mkdir()
    config_dir = tmp_path / "config"
    captured: dict[str, object] = {}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            body = self.rfile.read(int(self.headers["Content-Length"]))
            captured["path"] = self.path
            captured["authorization"] = self.headers.get("Authorization")
            captured["payload"] = json.loads(body.decode("utf-8"))
            response = {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                [
                                    {
                                        "title": "HTTP Fallback 抽取",
                                        "core_conclusion": "OpenAI-compatible HTTP fallback can compile pasted fragments.",
                                        "scenarios": "本机没有 openai SDK 或需要兼容第三方模型端点。",
                                        "mechanism": "向 /chat/completions 发送标准消息并解析 JSON content。",
                                        "caveats": "真实 provider 仍需要有效 API key 和网络。",
                                        "related_topics": ["LLM Wiki"],
                                        "source_excerpt": "compile pasted fragments",
                                        "tags": ["ai/llm", "tooling/cli"],
                                        "confidence": "medium",
                                    }
                                ]
                            )
                        }
                    }
                ]
            }
            payload = json.dumps(response).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, format: str, *args: object) -> None:
            return

    try:
        server = HTTPServer(("127.0.0.1", 0), Handler)
    except PermissionError as exc:
        pytest.skip(f"loopback bind is not permitted in this sandbox: {exc}")
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    config_dir.mkdir()
    (config_dir / "config.toml").write_text(
        f"""\
[llm]
api_key = "test-key"
model = "local-compatible-model"
base_url = "http://127.0.0.1:{server.server_port}/v1"

[vaults]
default = "{vault}"
list = ["{vault}"]
"""
    )
    monkeypatch.setattr(extractor_module, "_openai_sdk_available", lambda: False)

    try:
        app = LlmWikiApp(config_dir=config_dir)
        result = app.ingest(
            vault=None,
            raw_text="Please compile pasted fragments through a local compatible endpoint.",
            platform="chatgpt",
            model="local-compatible-model",
        )
    finally:
        server.shutdown()
        thread.join(timeout=5)

    assert result.written is True
    assert captured["path"] == "/v1/chat/completions"
    assert captured["authorization"] == "Bearer test-key"
    payload = captured["payload"]
    assert isinstance(payload, dict)
    assert payload["model"] == "local-compatible-model"
    assert "local compatible endpoint" in payload["messages"][1]["content"]
    note = result.note_paths[0]
    assert note.parent == vault / "AI Knowledge" / "_Inbox" / "Atomic"
    assert note.exists()
    note_meta, _ = read_markdown(note)
    assert note_meta["source_model"] == "local-compatible-model"


def test_review_lists_pending_notes_and_merge_candidates(tmp_path: Path) -> None:
    vault = tmp_path / "Vault"
    vault.mkdir()
    app = LlmWikiApp(config_dir=tmp_path / "config", extractor=FakeExtractor())
    app.ingest(
        vault=vault,
        raw_text="First fragment about LLM wiki.",
        platform="deepseek",
        model="deepseek-chat",
    )
    app.ingest(
        vault=vault,
        raw_text="Second fragment about LLM wiki.",
        platform="deepseek",
        model="deepseek-chat",
    )

    pending = app.review(vault=vault)

    assert [item.id for item in pending] == [1, 2]
    assert pending[1].merge_candidates
    assert pending[1].merge_candidates[0]["title"] == "LLM Wiki 方法"


def test_commit_moves_pending_notes_and_updates_obsidian_files(tmp_path: Path) -> None:
    vault = tmp_path / "Vault"
    vault.mkdir()
    app = LlmWikiApp(config_dir=tmp_path / "config", extractor=FakeExtractor())
    today = datetime.now().strftime("%Y-%m-%d")
    app.ingest(
        vault=vault,
        raw_text="Fragment about LLM wiki.",
        platform="claude",
        model="claude-sonnet",
    )

    result = app.commit(vault=vault, ids=[1])

    assert result.committed == 1
    final_note = vault / "AI Knowledge" / "Atomic" / "llm-wiki-fang-fa.md"
    final_source = vault / "AI Knowledge" / "Sources" / f"{today}-001.md"
    assert final_note.exists()
    assert final_source.exists()
    assert not (vault / "AI Knowledge" / "_Inbox" / "Atomic" / "llm-wiki-fang-fa.md").exists()
    assert "review_state: approved" in final_note.read_text()
    final_note_meta, _ = read_markdown(final_note)
    assert final_note_meta["source_note"] == f"[[Sources/{today}-001]]"
    assert "- [[../Atomic/llm-wiki-fang-fa]]" in (
        vault / "AI Knowledge" / "Topics" / "LLM Wiki.md"
    ).read_text()
    assert "LLM Wiki" in (vault / "AI Knowledge" / "index.md").read_text()
    assert "claude | claude-sonnet | 1 committed" in (
        vault / "AI Knowledge" / "整理日志.md"
    ).read_text()
    base = yaml.safe_load((vault / "AI Knowledge" / "AI 知识整理.base").read_text())
    assert base["views"][0]["name"] == "Pending"

    second = app.commit(vault=vault, all_notes=True)
    assert second.committed == 0


def test_commit_rejects_invalid_review_id(tmp_path: Path) -> None:
    vault = tmp_path / "Vault"
    vault.mkdir()
    app = LlmWikiApp(config_dir=tmp_path / "config", extractor=FakeExtractor())
    app.ingest(
        vault=vault,
        raw_text="Fragment about LLM wiki.",
        platform="claude",
        model="claude-sonnet",
    )

    try:
        app.commit(vault=vault, ids=[2])
    except ValueError as exc:
        assert "Invalid pending note id(s): 2" in str(exc)
    else:
        raise AssertionError("Expected invalid review id to be rejected")


def test_ingest_rejects_missing_vault_path(tmp_path: Path) -> None:
    app = LlmWikiApp(config_dir=tmp_path / "config", extractor=FakeExtractor())

    try:
        app.ingest(
            vault=tmp_path / "Missing Vault",
            raw_text="Fragment about LLM wiki.",
            platform="chatgpt",
            model="gpt-4o",
        )
    except ValueError as exc:
        assert "Vault path does not exist" in str(exc)
    else:
        raise AssertionError("Expected missing vault path to be rejected")


def test_commit_resolve_merges_updates_existing_related_links_without_duplicate_section(
    tmp_path: Path,
) -> None:
    vault = tmp_path / "Vault"
    vault.mkdir()
    existing = vault / "AI Knowledge" / "Atomic" / "llm-wiki-fang-fa.md"
    write_markdown(
        existing,
        {
            "title": "LLM Wiki 方法",
            "type": "atomic-note",
            "review_state": "approved",
            "tags": ["ai/llm"],
            "related": ["[[Topics/LLM Wiki]]"],
        },
        """# LLM Wiki 方法

## 核心结论
Existing conclusion.

## 适用场景
Existing scenario.

## 相关链接
- [[Topics/LLM Wiki]]
""",
    )
    app = LlmWikiApp(config_dir=tmp_path / "config", extractor=FakeExtractor())
    app.ingest(
        vault=vault,
        raw_text="New fragment about LLM wiki.",
        platform="chatgpt",
        model="gpt-4o",
    )

    result = app.commit(vault=vault, ids=[1], resolve_merges=True)

    assert result.committed == 1
    updated = existing.read_text()
    assert updated.count("## 相关链接") == 1
    assert "- [[../Atomic/llm-wiki-fang-fa-2]]" in updated
