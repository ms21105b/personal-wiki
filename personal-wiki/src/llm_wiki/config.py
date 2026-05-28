from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover
    tomllib = None


DEFAULT_RULES = """\
One atomic note per concept.
Use a declarative title no longer than 20 Chinese characters or 80 English characters.
Use the fixed six-section body structure.
Tags must be domain/subdomain style, 1-3 per card.
Merge by linking, not replacing; only supersede on explicit user instruction.
Source excerpts must preserve original wording and stay within 150 characters.
"""


@dataclass(frozen=True)
class LlmConfig:
    api_key: str = "${ENV:OPENAI_API_KEY}"
    model: str = "gpt-4o-mini"
    base_url: str = ""


@dataclass(frozen=True)
class AppConfig:
    llm: LlmConfig
    vaults: list[Path]
    default_vault: Path | None
    similarity_threshold: float = 0.85


def load_config(config_dir: Path) -> AppConfig:
    path = config_dir / "config.toml"
    if not path.exists() or tomllib is None:
        return AppConfig(
            llm=LlmConfig(api_key=_resolve_env("${ENV:OPENAI_API_KEY}")),
            vaults=[],
            default_vault=None,
        )
    data = tomllib.loads(path.read_text())
    llm_data = data.get("llm", {})
    vault_data = data.get("vaults", {})
    dedup_data = data.get("dedup", {})
    vaults = [Path(item).expanduser() for item in vault_data.get("list", [])]
    default = vault_data.get("default")
    return AppConfig(
        llm=LlmConfig(
            api_key=_resolve_env(llm_data.get("api_key", "${ENV:OPENAI_API_KEY}")),
            model=llm_data.get("model", "gpt-4o-mini"),
            base_url=llm_data.get("base_url", ""),
        ),
        vaults=vaults,
        default_vault=Path(default).expanduser() if default else None,
        similarity_threshold=float(dedup_data.get("similarity_threshold", 0.85)),
    )


def default_config_dir() -> Path:
    configured = os.environ.get("LLM_WIKI_CONFIG_DIR")
    if configured:
        return Path(configured).expanduser()
    return Path.home() / ".llm-wiki"


def _resolve_env(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    if value.startswith("${ENV:") and value.endswith("}"):
        return os.environ.get(value[6:-1], "")
    return value


def write_config(
    config_dir: Path,
    *,
    api_key: str,
    model: str,
    base_url: str,
    vaults: list[Path],
    default_vault: Path | None,
) -> Path:
    config_dir.mkdir(parents=True, exist_ok=True)
    default_value = str(default_vault or (vaults[0] if vaults else ""))
    vault_lines = ",\n".join(f'  "{vault}"' for vault in vaults)
    text = f"""\
[llm]
provider = "openai"
api_key = "{api_key}"
model = "{model}"
base_url = "{base_url}"

[embedding]
model = "shibing624/text2vec-base-chinese"

[vaults]
default = "{default_value}"
list = [
{vault_lines}
]

[dedup]
similarity_threshold = 0.85
"""
    path = config_dir / "config.toml"
    path.write_text(text)
    return path


def load_rules(config_dir: Path, vault: Path) -> str:
    global_rules = config_dir / "AGENTS.md"
    vault_rules = vault / "AI Knowledge" / "AGENTS.md"
    parts = [DEFAULT_RULES]
    if global_rules.exists():
        parts.append(global_rules.read_text())
    if vault_rules.exists():
        parts.append(vault_rules.read_text())
    return "\n\n".join(parts)


def ensure_global_rules(config_dir: Path) -> Path:
    config_dir.mkdir(parents=True, exist_ok=True)
    path = config_dir / "AGENTS.md"
    if not path.exists():
        path.write_text(DEFAULT_RULES)
    return path
