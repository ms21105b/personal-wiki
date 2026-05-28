from __future__ import annotations

import json
from typing import Protocol
from urllib import parse
from urllib import request

from pydantic import TypeAdapter, ValidationError

from llm_wiki.config import LlmConfig
from llm_wiki.models import ExtractedNote


class Extractor(Protocol):
    def extract(self, raw_text: str, rules: str) -> list[ExtractedNote]:
        ...


class OpenAIExtractor:
    def __init__(self, config: LlmConfig):
        self.config = config

    def extract(self, raw_text: str, rules: str) -> list[ExtractedNote]:
        if not self.config.api_key:
            raise RuntimeError("API key not set. Run `llm-wiki config` or set OPENAI_API_KEY.")
        payload = _chat_payload(self.config.model, raw_text, rules)
        if _openai_sdk_available():
            content = self._extract_with_sdk(payload)
        else:
            content = self._extract_with_http(payload)
        return parse_extracted_notes(content)

    def _extract_with_sdk(self, payload: dict) -> str:
        from openai import OpenAI

        client_kwargs = {"api_key": self.config.api_key}
        if self.config.base_url:
            client_kwargs["base_url"] = self.config.base_url
        client = OpenAI(**client_kwargs)
        response = client.chat.completions.create(**payload)
        return response.choices[0].message.content or ""

    def _extract_with_http(self, payload: dict) -> str:
        endpoint = _chat_completions_url(self.config.base_url)
        response = _post_openai_compatible(endpoint, self.config.api_key, payload)
        return response["choices"][0]["message"].get("content", "")


def _chat_payload(model: str, raw_text: str, rules: str) -> dict:
    return {
        "model": model,
        "messages": [
            {
                "role": "system",
                "content": (
                    "You are a knowledge base maintainer. Follow these AGENTS.md "
                    f"rules:\n{rules}\nReturn strict JSON only."
                ),
            },
            {
                "role": "user",
                "content": (
                    "Extract one atomic note per concept from this conversation fragment. "
                    "Return a JSON array with objects containing title, core_conclusion, "
                    "scenarios, mechanism, caveats, related_topics, source_excerpt, "
                    "tags, and confidence.\n\n"
                    f"{raw_text}"
                ),
            },
        ],
        "temperature": 0.2,
    }


def _openai_sdk_available() -> bool:
    try:
        import openai  # noqa: F401
    except Exception:
        return False
    return True


def _chat_completions_url(base_url: str) -> str:
    normalized = (base_url or "https://api.openai.com/v1").rstrip("/")
    if normalized.endswith("/chat/completions"):
        return normalized
    return f"{normalized}/chat/completions"


def _post_openai_compatible(url: str, api_key: str, payload: dict) -> dict:
    data = json.dumps(payload).encode("utf-8")
    req = request.Request(
        url,
        data=data,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with _urlopen(req, timeout=60) as response:
            return json.loads(response.read().decode("utf-8"))
    except Exception as exc:
        raise RuntimeError(
            "OpenAI-compatible HTTP request failed. Check API key, base URL, model, and network access."
        ) from exc


def _urlopen(req: request.Request, timeout: int):
    if _is_loopback(req.full_url):
        opener = request.build_opener(request.ProxyHandler({}))
        return opener.open(req, timeout=timeout)
    return request.urlopen(req, timeout=timeout)


def _is_loopback(url: str) -> bool:
    host = parse.urlparse(url).hostname
    return host in {"localhost", "127.0.0.1", "::1"}


class JsonFileExtractor:
    def __init__(self, path: str):
        self.path = path

    def extract(self, raw_text: str, rules: str) -> list[ExtractedNote]:
        with open(self.path) as handle:
            return parse_extracted_notes(handle.read())


def parse_extracted_notes(content: str) -> list[ExtractedNote]:
    try:
        data = json.loads(_strip_code_fence(content))
        return TypeAdapter(list[ExtractedNote]).validate_python(data)
    except (json.JSONDecodeError, ValidationError) as exc:
        raise RuntimeError(f"LLM returned invalid JSON: {content}") from exc


def _strip_code_fence(content: str) -> str:
    stripped = content.strip()
    if stripped.startswith("```"):
        lines = stripped.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].startswith("```"):
            lines = lines[:-1]
        return "\n".join(lines).strip()
    return stripped
