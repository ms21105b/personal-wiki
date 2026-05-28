from __future__ import annotations

from pathlib import Path

from llm_wiki.config import write_config
from llm_wiki.doctor import run_doctor


def test_doctor_reports_missing_api_key_and_vault_status(tmp_path: Path) -> None:
    config_dir = tmp_path / "config"
    existing = tmp_path / "Existing Vault"
    missing = tmp_path / "Missing Vault"
    existing.mkdir()
    write_config(
        config_dir,
        api_key="${ENV:LLM_WIKI_TEST_MISSING_KEY}",
        model="deepseek-chat",
        base_url="https://api.deepseek.com",
        vaults=[existing, missing],
        default_vault=existing,
    )

    result = run_doctor(config_dir)

    assert result["api_key"] is False
    assert result["model"] == "deepseek-chat"
    assert result["vaults"][str(existing)] is True
    assert result["vaults"][str(missing)] is False
    assert result["dependencies"]["typer"] is True
