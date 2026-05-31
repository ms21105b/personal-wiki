from __future__ import annotations

from pathlib import Path

from llm_wiki.config import ensure_global_rules, load_config, load_rules, write_config
from llm_wiki.dedupe import DedupeEngine
from llm_wiki.markdown import write_markdown
from llm_wiki.models import ExtractedNote
from llm_wiki.providers import get_provider_preset
from llm_wiki.slug import slugify


def test_write_and_load_config_resolves_environment_api_key(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("LLM_WIKI_KEY", "secret-value")
    vault = tmp_path / "Vault"

    write_config(
        tmp_path / "config",
        api_key="${ENV:LLM_WIKI_KEY}",
        model="deepseek-chat",
        base_url="https://api.deepseek.com",
        vaults=[vault],
        default_vault=vault,
    )

    loaded = load_config(tmp_path / "config")

    assert loaded.llm.api_key == "secret-value"
    assert loaded.llm.model == "deepseek-chat"
    assert loaded.llm.base_url == "https://api.deepseek.com"
    assert loaded.default_vault == vault
    assert loaded.vaults == [vault]


def test_missing_config_resolves_default_openai_env_key(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "openai-secret")

    loaded = load_config(tmp_path / "missing-config")

    assert loaded.llm.api_key == "openai-secret"
    assert loaded.llm.model == "gpt-4o-mini"


def test_provider_presets_include_common_openai_compatible_services() -> None:
    deepseek = get_provider_preset("deepseek")
    kimi = get_provider_preset("kimi")
    doubao = get_provider_preset("doubao")

    assert deepseek is not None
    assert deepseek.base_url == "https://api.deepseek.com/v1"
    assert deepseek.api_key_env == "DEEPSEEK_API_KEY"
    assert kimi is not None
    assert kimi.base_url == "https://api.moonshot.cn/v1"
    assert doubao is not None
    assert doubao.base_url == "https://ark.cn-beijing.volces.com/api/v3"


def test_rules_combine_builtin_global_and_vault_local(tmp_path: Path) -> None:
    config_dir = tmp_path / "config"
    vault = tmp_path / "Vault"
    ensure_global_rules(config_dir)
    (config_dir / "AGENTS.md").write_text("Global rule.")
    (vault / "AI Knowledge").mkdir(parents=True)
    (vault / "AI Knowledge" / "AGENTS.md").write_text("Vault rule.")

    rules = load_rules(config_dir, vault)

    assert "One atomic note per concept" in rules
    assert "Global rule." in rules
    assert "Vault rule." in rules


def test_dedupe_falls_back_when_embeddings_are_requested_but_unavailable(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("LLM_WIKI_ENABLE_EMBEDDINGS", "1")
    existing = tmp_path / "existing.md"
    write_markdown(
        existing,
        {"title": "LLM Wiki 方法"},
        "# LLM Wiki 方法\n\n## 核心结论\nExisting summary.\n",
    )
    note = ExtractedNote(
        title="LLM Wiki 方法",
        core_conclusion="New summary.",
        scenarios="Scenario.",
        mechanism="Mechanism.",
        caveats="Caveat.",
        source_excerpt="excerpt",
    )

    candidates = DedupeEngine(threshold=0.85, store_dir=tmp_path / "chroma").find_candidates(
        note, [existing]
    )

    assert candidates[0]["title"] == "LLM Wiki 方法"
    assert candidates[0]["similarity"] == 1.0


def test_slugify_keeps_chinese_readable_when_pypinyin_is_unavailable(monkeypatch) -> None:
    monkeypatch.setattr("llm_wiki.slug.lazy_pinyin", None)

    slug = slugify("上下文窗口管理策略")

    assert "u4e0a" not in slug
    assert slug == "上下文窗口管理策略"
