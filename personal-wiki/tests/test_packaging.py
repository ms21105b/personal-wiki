from __future__ import annotations

import tomllib
from pathlib import Path


def test_default_dependencies_stay_lightweight() -> None:
    data = tomllib.loads(Path("pyproject.toml").read_text())

    dependencies = data["project"]["dependencies"]

    assert "typer>=0.9" in dependencies
    assert "rich>=13" in dependencies
    assert "pydantic>=2" in dependencies
    assert "pyyaml>=6" in dependencies
    assert all(not item.startswith("openai") for item in dependencies)
    assert all(not item.startswith("sentence-transformers") for item in dependencies)
    assert all(not item.startswith("chromadb") for item in dependencies)


def test_optional_extras_cover_provider_and_embedding_dependencies() -> None:
    data = tomllib.loads(Path("pyproject.toml").read_text())

    optional = data["project"]["optional-dependencies"]

    assert "openai>=1" in optional["openai"]
    assert "sentence-transformers>=2" in optional["embeddings"]
    assert "chromadb>=0.5" in optional["embeddings"]
    assert "pypinyin>=0.50" in optional["quality"]
