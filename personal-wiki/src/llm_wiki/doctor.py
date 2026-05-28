from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

from llm_wiki.config import load_config


REQUIRED_DEPENDENCIES = ["typer", "rich", "pydantic", "yaml"]
OPTIONAL_DEPENDENCIES = ["openai", "sentence_transformers", "chromadb", "pypinyin"]


def run_doctor(config_dir: Path) -> dict[str, Any]:
    config = load_config(config_dir)
    dependencies = {
        name: importlib.util.find_spec(name) is not None
        for name in REQUIRED_DEPENDENCIES + OPTIONAL_DEPENDENCIES
    }
    return {
        "config_dir": str(config_dir.expanduser()),
        "api_key": bool(config.llm.api_key),
        "model": config.llm.model,
        "base_url": config.llm.base_url,
        "default_vault": str(config.default_vault) if config.default_vault else "",
        "vaults": {str(vault): vault.expanduser().exists() and vault.expanduser().is_dir() for vault in config.vaults},
        "dependencies": dependencies,
    }
