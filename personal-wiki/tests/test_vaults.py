from __future__ import annotations

from pathlib import Path

from llm_wiki.vaults import discover_all_vaults, discover_vaults


def test_discover_vaults_returns_parent_dirs_containing_obsidian_config(tmp_path: Path) -> None:
    alpha = tmp_path / "Alpha Vault"
    beta = tmp_path / "nested" / "Beta Vault"
    (alpha / ".obsidian").mkdir(parents=True)
    (beta / ".obsidian").mkdir(parents=True)
    (tmp_path / "Not Vault").mkdir()

    found = discover_vaults([tmp_path], max_depth=3)

    assert found == [alpha, beta]


def test_discover_all_vaults_combines_roots_and_spotlight(tmp_path: Path, monkeypatch) -> None:
    root_vault = tmp_path / "Root Vault"
    spotlight_vault = tmp_path / "Spotlight Vault"
    (root_vault / ".obsidian").mkdir(parents=True)
    (spotlight_vault / ".obsidian").mkdir(parents=True)
    monkeypatch.setattr("llm_wiki.vaults.default_vault_roots", lambda: [tmp_path])
    monkeypatch.setattr("llm_wiki.vaults._spotlight_vaults", lambda: [spotlight_vault])

    found = discover_all_vaults(max_depth=2)

    assert found == [root_vault, spotlight_vault]
