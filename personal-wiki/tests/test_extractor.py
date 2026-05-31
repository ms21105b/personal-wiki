from __future__ import annotations

import pytest

from llm_wiki.config import LlmConfig
from llm_wiki.extractor import OpenAIExtractor, parse_capture_pack, parse_extracted_notes, parse_v4_capture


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


def test_parse_extracted_notes_normalizes_deepseek_loose_field_types() -> None:
    notes = parse_extracted_notes(
        """[
  {
    "title": "MCP 模型上下文协议",
    "core_conclusion": "MCP enables agents to connect external resources.",
    "scenarios": "Connecting files, databases, GitHub, browsers, and knowledge bases.",
    "mechanism": "It provides a standardized protocol interface.",
    "caveats": "Requires both agent and tool support.",
    "related_topics": "Skill, CLI, Agent protocols",
    "source_excerpt": "MCP 是 Model Context Protocol。",
    "tags": "agent/protocol, tool/integration",
    "confidence": 0.95
  }
]"""
    )

    assert notes[0].related_topics == ["Skill", "CLI", "Agent protocols"]
    assert notes[0].tags == ["agent/protocol", "tool/integration"]
    assert notes[0].confidence == "high"


def test_parse_capture_pack_normalizes_loose_atomic_text_fields() -> None:
    pack, atomics = parse_capture_pack(
        """{
  "pack": {
    "title": "LLM生成参数控制",
    "one_sentence": "生成参数控制模型输出。",
    "structured_summary": ["Temperature控制随机性。"],
    "reusable_points": ["Stop Sequence防止伪造Observation。"],
    "do_not_split": "这些参数常组合使用，拆分过细会失去上下文。",
    "follow_up_questions": ["如何选择Temperature和Top P？"],
    "topics": ["LLM/API使用"],
    "tags": ["LLM/API", "generation/parameters"],
    "source_excerpt": "P27 和 P28 讲的是控制模型如何说话。"
  },
  "atomics": [
    {
      "title": "Temperature与Top P控制随机性",
      "core_conclusion": "二者共同控制输出随机性与可靠性。",
      "scenarios": [
        "Temperature=0用于数学题、代码生成。",
        "Temperature=1~1.5用于创意写作。"
      ],
      "mechanism": ["Temperature重塑softmax概率分布。", "Top P裁剪候选token集。"],
      "caveats": ["OpenAI建议只调整Temperature或Top P之一。"],
      "related_topics": ["Softmax函数", "Nucleus Sampling"],
      "source_excerpt": "Temperature ↓ → 更保守。",
      "tags": ["LLM/generation", "sampling/methods"],
      "confidence": "high"
    }
  ]
}"""
    )

    assert pack.do_not_split == ["这些参数常组合使用，拆分过细会失去上下文。"]
    assert atomics[0].scenarios == "Temperature=0用于数学题、代码生成。\nTemperature=1~1.5用于创意写作。"
    assert atomics[0].mechanism == "Temperature重塑softmax概率分布。\nTop P裁剪候选token集。"
    assert atomics[0].caveats == "OpenAI建议只调整Temperature或Top P之一。"


def test_parse_v4_long_output_accepts_query_and_proposals() -> None:
    query, proposals = parse_v4_capture(
        """{
  "query": {
    "title": "Agent Tool Design",
    "one_sentence": "Tools should be narrow and readable.",
    "summary": ["Tool descriptions shape agent reliability."],
    "key_takeaways": ["Keep each tool focused."],
    "follow_up_questions": ["How should tool errors be phrased?"],
    "topics": "Agent 工具, Tool Design",
    "tags": "agent/tooling, ai/agent",
    "source_excerpt": "Tools should be narrow and readable."
  },
  "proposals": [
    {
      "type": "concept_update",
      "target_title": "Agent Tool Design",
      "action": "append",
      "confidence": 0.91,
      "summary": "Append this update to the existing concept page.",
      "rationale": "The update clarifies tool design practice.",
      "source_excerpt": "Tools should be narrow"
    }
  ]
}"""
    )

    assert query.title == "Agent Tool Design"
    assert query.topics == ["Agent 工具", "Tool Design"]
    assert query.tags == ["agent/tooling", "ai/agent"]
    assert proposals[0].target_title == "Agent Tool Design"
    assert proposals[0].confidence == "high"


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
