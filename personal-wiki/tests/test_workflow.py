from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from datetime import datetime

import yaml
import pytest

from llm_wiki import extractor as extractor_module
from llm_wiki.models import CapturePack, ExtractedNote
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
