from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from datetime import datetime

import yaml
import pytest

from llm_wiki import extractor as extractor_module
from llm_wiki.models import ExtractedNote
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
