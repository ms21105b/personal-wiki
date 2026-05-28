from __future__ import annotations

import pytest

from llm_wiki.config import LlmConfig
from llm_wiki.extractor import OpenAIExtractor, parse_extracted_notes


def test_parse_extracted_notes_accepts_json_code_fence() -> None:
    notes = parse_extracted_notes(
        """```json
[
  {
    "title": "LLM Wiki",
    "core_conclusion": "Keep raw sources traceable.",
    "scenarios": "Knowledge capture.",
    "mechanism": "Compile notes from selected chat fragments.",
    "caveats": "Do not fabricate content.",
    "related_topics": ["LLM Wiki"],
    "source_excerpt": "raw sources traceable",
    "tags": ["ai/llm"],
    "confidence": "high"
  }
]
```"""
    )

    assert len(notes) == 1
    assert notes[0].title == "LLM Wiki"


def test_openai_extractor_rejects_missing_api_key_before_network_call() -> None:
    extractor = OpenAIExtractor(LlmConfig(api_key="", model="gpt-4o-mini", base_url=""))

    with pytest.raises(RuntimeError, match="API key not set"):
        extractor.extract("fragment", "rules")


def test_openai_extractor_can_use_http_fallback(monkeypatch) -> None:
    captured = {}

    def fake_http_request(url: str, api_key: str, payload: dict) -> dict:
        captured["url"] = url
        captured["api_key"] = api_key
        captured["payload"] = payload
        return {
            "choices": [
                {
                    "message": {
                        "content": """[
  {
    "title": "HTTP Fallback",
    "core_conclusion": "The extractor can call OpenAI-compatible HTTP directly.",
    "scenarios": "Live extraction without the optional OpenAI SDK.",
    "mechanism": "POST to /chat/completions.",
    "caveats": "Requires API key and provider endpoint.",
    "related_topics": ["Provider Config"],
    "source_excerpt": "OpenAI-compatible HTTP",
    "tags": ["ai/llm"],
    "confidence": "high"
  }
]"""
                    }
                }
            ]
        }

    monkeypatch.setattr("llm_wiki.extractor._openai_sdk_available", lambda: False)
    monkeypatch.setattr("llm_wiki.extractor._post_openai_compatible", fake_http_request)
    extractor = OpenAIExtractor(
        LlmConfig(api_key="secret", model="deepseek-chat", base_url="https://api.example.com/v1")
    )

    notes = extractor.extract("fragment", "rules")

    assert notes[0].title == "HTTP Fallback"
    assert captured["url"] == "https://api.example.com/v1/chat/completions"
    assert captured["api_key"] == "secret"
    assert captured["payload"]["model"] == "deepseek-chat"
