from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ProviderPreset:
    name: str
    base_url: str
    model: str
    api_key_env: str


PROVIDER_PRESETS = {
    "openai": ProviderPreset(
        name="openai",
        base_url="https://api.openai.com/v1",
        model="gpt-4o-mini",
        api_key_env="OPENAI_API_KEY",
    ),
    "deepseek": ProviderPreset(
        name="deepseek",
        base_url="https://api.deepseek.com/v1",
        model="deepseek-chat",
        api_key_env="DEEPSEEK_API_KEY",
    ),
    "kimi": ProviderPreset(
        name="kimi",
        base_url="https://api.moonshot.cn/v1",
        model="moonshot-v1-8k",
        api_key_env="MOONSHOT_API_KEY",
    ),
    "doubao": ProviderPreset(
        name="doubao",
        base_url="https://ark.cn-beijing.volces.com/api/v3",
        model="doubao-seed-1-6-250615",
        api_key_env="ARK_API_KEY",
    ),
}


def get_provider_preset(name: str | None) -> ProviderPreset | None:
    if not name:
        return None
    return PROVIDER_PRESETS.get(name.lower())
