from __future__ import annotations

from datetime import datetime
from pathlib import Path
import json

from typer.testing import CliRunner

from llm_wiki.cli import app


runner = CliRunner()


def test_cli_help_lists_v1_commands() -> None:
    result = runner.invoke(app, ["--help"])

    assert result.exit_code == 0
    assert "ingest" in result.output
    assert "review" in result.output
    assert "commit" in result.output
    assert "config" in result.output
    assert "vaults" in result.output
    assert "doctor" in result.output


def test_cli_no_args_enters_interactive_shell(monkeypatch) -> None:
    calls: list[bool] = []

    def fake_shell() -> None:
        calls.append(True)
        print("interactive shell started")

    monkeypatch.setattr("llm_wiki.cli.run_interactive_shell", fake_shell)

    result = runner.invoke(app, [])

    assert result.exit_code == 0
    assert calls == [True]
    assert "interactive shell started" in result.output


def test_cli_doctor_reports_readiness_without_printing_secret(tmp_path: Path) -> None:
    vault = tmp_path / "Vault"
    vault.mkdir()
    config_dir = tmp_path / "config"
    result = runner.invoke(
        app,
        [
            "config",
            "--api-key",
            "${ENV:LLM_WIKI_TEST_KEY}",
            "--model",
            "deepseek-chat",
            "--base-url",
            "https://api.deepseek.com",
            "--vault",
            str(vault),
        ],
        env={"LLM_WIKI_CONFIG_DIR": str(config_dir)},
    )
    assert result.exit_code == 0

    doctor = runner.invoke(app, ["doctor"], env={"LLM_WIKI_CONFIG_DIR": str(config_dir)})

    assert doctor.exit_code == 0
    assert "API key: missing" in doctor.output
    assert "deepseek-chat" in doctor.output
    assert str(vault) in doctor.output
    assert "LLM_WIKI_TEST_KEY" not in doctor.output


def test_cli_config_can_use_provider_preset(tmp_path: Path) -> None:
    vault = tmp_path / "Vault"
    vault.mkdir()
    config_dir = tmp_path / "config"

    result = runner.invoke(
        app,
        ["config", "--preset", "deepseek", "--vault", str(vault)],
        env={"LLM_WIKI_CONFIG_DIR": str(config_dir)},
    )
    doctor = runner.invoke(app, ["doctor"], env={"LLM_WIKI_CONFIG_DIR": str(config_dir)})

    assert result.exit_code == 0
    assert doctor.exit_code == 0
    assert "deepseek-chat" in doctor.output
    assert "https://api.deepseek.com/v1" in doctor.output


def test_cli_init_v4_creates_karpathy_tree(tmp_path: Path) -> None:
    vault = tmp_path / "Vault"
    vault.mkdir()

    result = runner.invoke(
        app,
        ["init-v4", "--vault", str(vault)],
        env={"LLM_WIKI_CONFIG_DIR": str(tmp_path / "config")},
    )

    assert result.exit_code == 0
    assert "V5 wiki initialized" in result.output
    assert (vault / "AI Knowledge" / "purpose.md").exists()
    assert (vault / "AI Knowledge" / "schema.md").exists()
    assert (vault / "AI Knowledge" / "wiki" / "overview.md").exists()


def test_cli_health_reports_v5_wiki_issues(tmp_path: Path) -> None:
    vault = tmp_path / "Vault"
    unreadable = vault / "AI Knowledge" / "wiki" / "concepts" / "u5de5-u5177.md"
    unreadable.parent.mkdir(parents=True)
    unreadable.write_text("---\ntitle: 工具\ntype: concept\nreview_state: approved\n---\n\n# 工具\n")

    result = runner.invoke(
        app,
        ["health", "--vault", str(vault), "--json"],
        env={"LLM_WIKI_CONFIG_DIR": str(tmp_path / "config")},
    )

    assert result.exit_code == 0
    payload = json.loads(result.output)
    assert payload["unreadable_slugs"] == ["AI Knowledge/wiki/concepts/u5de5-u5177.md"]


def test_cli_rebuild_slugs_defaults_to_dry_run(tmp_path: Path) -> None:
    vault = tmp_path / "Vault"
    unreadable = vault / "AI Knowledge" / "wiki" / "concepts" / "u5de5-u5177.md"
    unreadable.parent.mkdir(parents=True)
    unreadable.write_text("---\ntitle: 工具\ntype: concept\nreview_state: approved\n---\n\n# 工具\n")

    result = runner.invoke(
        app,
        ["rebuild", "--vault", str(vault), "--slugs", "--json"],
        env={"LLM_WIKI_CONFIG_DIR": str(tmp_path / "config")},
    )

    assert result.exit_code == 0
    payload = json.loads(result.output)
    assert payload["dry_run"] is True
    assert payload["renames"][0]["to"].endswith("工具.md")
    assert unreadable.exists()


def test_cli_vaults_lists_discovered_vault_paths(tmp_path: Path) -> None:
    vault = tmp_path / "Research Vault"
    (vault / ".obsidian").mkdir(parents=True)

    result = runner.invoke(app, ["vaults", "--root", str(tmp_path), "--max-depth", "1"])

    assert result.exit_code == 0
    assert str(vault) in result.output


def test_cli_ingest_reports_missing_vault_before_live_llm_call(tmp_path: Path) -> None:
    result = runner.invoke(
        app,
        [
            "ingest",
            "--vault",
            str(tmp_path / "Missing Vault"),
            "--platform",
            "chatgpt",
            "--model",
            "gpt-4o",
        ],
        input="Useful fragment\nEND\n",
    )

    assert result.exit_code == 1
    assert "Vault path does not exist" in result.output


def test_cli_ingest_from_json_writes_pending_note_without_live_llm(tmp_path: Path) -> None:
    vault = tmp_path / "Vault"
    vault.mkdir()
    fixture = tmp_path / "notes.json"
    fixture.write_text(
        json.dumps(
            [
                {
                    "title": "LLM Wiki",
                    "core_conclusion": "A wiki keeps selected LLM insights reusable.",
                    "scenarios": "整理 ChatGPT 和 Claude 对话中的高价值输出。",
                    "mechanism": "保存完整来源，再生成原子笔记。",
                    "caveats": "旧笔记更新需要审核。",
                    "related_topics": ["LLM Wiki"],
                    "source_excerpt": "selected LLM insights reusable",
                    "tags": ["ai/llm"],
                    "confidence": "high",
                }
            ]
        )
    )

    result = runner.invoke(
        app,
        [
            "ingest",
            "--vault",
            str(vault),
            "--platform",
            "chatgpt",
            "--model",
            "gpt-4o",
            "--from-json",
            str(fixture),
            "--json",
        ],
        input="Original pasted fragment\nEND\n",
        env={"LLM_WIKI_CONFIG_DIR": str(tmp_path / "config")},
    )

    assert result.exit_code == 0
    ingest_payload = json.loads(result.output)
    assert ingest_payload["written"] is True
    today = datetime.now().strftime("%Y-%m-%d")
    assert ingest_payload["source_path"].endswith(f"AI Knowledge/_Inbox/Sources/{today}-001.md")
    assert ingest_payload["note_paths"][0].endswith("AI Knowledge/_Inbox/Atomic/llm-wiki.md")
    assert (vault / "AI Knowledge" / "_Inbox" / "Atomic" / "llm-wiki.md").exists()

    review = runner.invoke(
        app,
        ["review", "--vault", str(vault), "--json"],
        env={"LLM_WIKI_CONFIG_DIR": str(tmp_path / "config")},
    )

    assert review.exit_code == 0
    payload = json.loads(review.output)
    assert payload[0]["id"] == 1
    assert payload[0]["title"] == "LLM Wiki"
    assert payload[0]["tags"] == ["ai/llm"]

    commit = runner.invoke(
        app,
        ["commit", "--vault", str(vault), "--ids", "1", "--json"],
        env={"LLM_WIKI_CONFIG_DIR": str(tmp_path / "config")},
    )

    assert commit.exit_code == 0
    commit_payload = json.loads(commit.output)
    assert commit_payload["committed"] == 1
    assert commit_payload["note_paths"][0].endswith("AI Knowledge/Atomic/llm-wiki.md")


def test_cli_v4_ingest_review_commit_from_json(tmp_path: Path) -> None:
    vault = tmp_path / "Vault"
    vault.mkdir()
    fixture = tmp_path / "v4.json"
    fixture.write_text(
        json.dumps(
            {
                "query": {
                    "title": "Agent Tool Design Session",
                    "one_sentence": "Tool design affects agent reliability.",
                    "summary": ["Narrow tools are easier to use."],
                    "key_takeaways": ["Keep tool responsibilities focused."],
                    "follow_up_questions": ["How should errors be designed?"],
                    "topics": ["Agent 工具设计"],
                    "tags": ["agent/tooling"],
                    "source_excerpt": "Tool design affects agent reliability.",
                },
                "proposals": [
                    {
                        "type": "concept_update",
                        "target_title": "Agent Tool Design",
                        "action": "create",
                        "confidence": "high",
                        "summary": "Tool design affects agent reliability.",
                        "definition": "Tool design means shaping tool contracts so agents can call them reliably.",
                        "scenarios": "Building agent systems that use external tools.",
                        "mechanism": "Keep responsibilities focused and make failures readable.",
                        "boundaries": "It does not remove the need to test tool behavior.",
                        "rationale": "No existing page in this fixture.",
                        "source_excerpt": "Tool design affects agent reliability.",
                    }
                ],
            }
        )
    )
    raw = tmp_path / "chat.md"
    raw.write_text("# Chat\n\nTool design affects agent reliability.")
    env = {"LLM_WIKI_CONFIG_DIR": str(tmp_path / "config")}

    init = runner.invoke(app, ["init-v4", "--vault", str(vault)], env=env)
    ingest = runner.invoke(
        app,
        [
            "ingest",
            "--vault",
            str(vault),
            "--platform",
            "chatgpt",
            "--model",
            "gpt-4o",
            "--input-file",
            str(raw),
            "--from-json",
            str(fixture),
            "--v4",
            "--json",
        ],
        env=env,
    )
    review = runner.invoke(app, ["review", "--vault", str(vault), "--v4", "--json"], env=env)
    commit = runner.invoke(app, ["commit", "--vault", str(vault), "--v4", "--all", "--json"], env=env)

    assert init.exit_code == 0
    assert ingest.exit_code == 0
    ingest_payload = json.loads(ingest.output)
    assert ingest_payload["query_paths"]
    assert ingest_payload["action_paths"]
    assert review.exit_code == 0
    assert [item["kind"] for item in json.loads(review.output)] == ["query-note", "wiki-action"]
    assert commit.exit_code == 0
    assert json.loads(commit.output)["committed"] == 2
    assert (vault / "AI Knowledge" / "wiki" / "queries" / "agent-tool-design-session.md").exists()


def test_cli_migrate_v4_dry_run_reports_counts_without_writing(tmp_path: Path) -> None:
    vault = tmp_path / "Vault"
    root = vault / "AI Knowledge"
    (root / "Packs").mkdir(parents=True)
    (root / "Packs" / "pack.md").write_text("# Pack\n")

    result = runner.invoke(
        app,
        ["migrate-v4", "--vault", str(vault), "--dry-run", "--json"],
        env={"LLM_WIKI_CONFIG_DIR": str(tmp_path / "config")},
    )

    assert result.exit_code == 0
    payload = json.loads(result.output)
    assert payload["counts"]["packs"] == 1
    assert not (root / "wiki").exists()


def test_cli_review_table_includes_recommended_tags_and_topics(tmp_path: Path) -> None:
    vault = tmp_path / "Vault"
    vault.mkdir()
    fixture = tmp_path / "notes.json"
    fixture.write_text(
        json.dumps(
            [
                {
                    "title": "Topic Review",
                    "core_conclusion": "Review should expose topic and tag suggestions.",
                    "scenarios": "人工审核 pending note。",
                    "mechanism": "从 extracted note 的 related_topics 和 tags 渲染表格列。",
                    "caveats": "表格只是建议，不自动提交。",
                    "related_topics": ["LLM Wiki"],
                    "source_excerpt": "topic and tag suggestions",
                    "tags": ["ai/llm", "knowledge/wiki"],
                    "confidence": "high",
                }
            ]
        )
    )
    env = {"LLM_WIKI_CONFIG_DIR": str(tmp_path / "config")}

    ingest = runner.invoke(
        app,
        [
            "ingest",
            "--vault",
            str(vault),
            "--platform",
            "chatgpt",
            "--model",
            "gpt-4o",
            "--from-json",
            str(fixture),
        ],
        input="Original pasted fragment\nEND\n",
        env=env,
    )
    assert ingest.exit_code == 0

    review = runner.invoke(app, ["review", "--vault", str(vault)], env=env)

    assert review.exit_code == 0
    assert "ai/llm" in review.output
    assert "knowledge/wiki" in review.output
    assert "Topics/LLM Wiki" in review.output


def test_cli_ingest_can_read_raw_fragment_from_file(tmp_path: Path) -> None:
    vault = tmp_path / "Vault"
    vault.mkdir()
    raw = tmp_path / "fragment.md"
    raw.write_text("Saved selected Claude fragment.")
    fixture = tmp_path / "notes.json"
    fixture.write_text(
        json.dumps(
            [
                {
                    "title": "File Ingest",
                    "core_conclusion": "Saved fragments can be ingested without pasting.",
                    "scenarios": "Scripted or repeated knowledge capture.",
                    "mechanism": "Read raw text from a local file.",
                    "caveats": "The source record must preserve the file content.",
                    "related_topics": ["Automation"],
                    "source_excerpt": "Saved selected Claude fragment.",
                    "tags": ["ai/workflow"],
                    "confidence": "high",
                }
            ]
        )
    )

    result = runner.invoke(
        app,
        [
            "ingest",
            "--vault",
            str(vault),
            "--platform",
            "claude",
            "--model",
            "claude-sonnet",
            "--input-file",
            str(raw),
            "--from-json",
            str(fixture),
        ],
        env={"LLM_WIKI_CONFIG_DIR": str(tmp_path / "config")},
    )

    assert result.exit_code == 0
    source = next((vault / "AI Knowledge" / "_Inbox" / "Sources").glob("*.md"))
    assert "Saved selected Claude fragment." in source.read_text()


def test_cli_commit_reports_invalid_review_id(tmp_path: Path) -> None:
    vault = tmp_path / "Vault"
    vault.mkdir()

    result = runner.invoke(
        app,
        ["commit", "--vault", str(vault), "--ids", "9"],
        env={"LLM_WIKI_CONFIG_DIR": str(tmp_path / "config")},
    )

    assert result.exit_code == 1
    assert "Invalid pending note id(s): 9" in result.output
