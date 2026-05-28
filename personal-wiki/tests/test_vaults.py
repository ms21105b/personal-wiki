from __future__ import annotations

from pathlib import Path

from llm_wiki.vaults import discover_vaults


def test_discover_vaults_returns_parent_dirs_containing_obsidian_config(tmp_path: Path) -> None:
    alpha = tmp_path / "Alpha Vault"
    beta = tmp_path / "nested" / "Beta Vault"
    (alpha / ".obsidian").mkdir(parents=True)
    (beta / ".obsidian").mkdir(parents=True)
    (tmp_path / "Not Vault").mkdir()

    found = discover_vaults([tmp_path], max_depth=3)

    assert found == [alpha, beta]
