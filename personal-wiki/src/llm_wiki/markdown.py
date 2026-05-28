from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml


def dump_markdown(metadata: dict[str, Any], body: str) -> str:
    frontmatter = yaml.safe_dump(
        metadata,
        allow_unicode=True,
        sort_keys=False,
        default_flow_style=False,
    ).strip()
    return f"---\n{frontmatter}\n---\n\n{body.rstrip()}\n"


def read_markdown(path: Path) -> tuple[dict[str, Any], str]:
    text = path.read_text()
    if not text.startswith("---\n"):
        return {}, text
    try:
        _, rest = text.split("---\n", 1)
        raw_meta, body = rest.split("---\n", 1)
    except ValueError:
        return {}, text
    metadata = yaml.safe_load(raw_meta) or {}
    return metadata, body.lstrip("\n")


def write_markdown(path: Path, metadata: dict[str, Any], body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dump_markdown(metadata, body))


def replace_frontmatter(path: Path, updates: dict[str, Any]) -> None:
    metadata, body = read_markdown(path)
    metadata.update(updates)
    write_markdown(path, metadata, body)
