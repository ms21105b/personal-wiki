from __future__ import annotations

import re
import unicodedata

try:
    from pypinyin import lazy_pinyin
except Exception:  # pragma: no cover - optional dependency fallback
    lazy_pinyin = None


FALLBACK_PINYIN = {
    "方": "fang",
    "法": "fa",
    "知": "zhi",
    "识": "shi",
    "库": "ku",
    "模": "mo",
    "型": "xing",
    "整": "zheng",
    "理": "li",
    "提": "ti",
    "示": "shi",
    "词": "ci",
}


def slugify(title: str) -> str:
    if lazy_pinyin is None and _has_unknown_chinese(title):
        return _slugify_preserve_chinese(title)

    parts: list[str] = []
    buffer: list[str] = []

    def flush_buffer() -> None:
        if buffer:
            parts.append("".join(buffer).lower())
            buffer.clear()

    for char in title:
        if char.isascii() and char.isalnum():
            buffer.append(char)
            continue
        flush_buffer()
        if "\u4e00" <= char <= "\u9fff":
            parts.extend(_pinyin_tokens(char))
        elif char in {"-", "_", " ", "/"}:
            continue
        else:
            normalized = unicodedata.normalize("NFKD", char).encode("ascii", "ignore").decode()
            if normalized:
                parts.append(normalized.lower())

    flush_buffer()
    slug = "-".join(part for part in parts if part)
    slug = re.sub(r"[^a-z0-9\u4e00-\u9fff-]+", "-", slug)
    slug = re.sub(r"-+", "-", slug).strip("-")
    return slug or "note"


def _has_unknown_chinese(title: str) -> bool:
    return any("\u4e00" <= char <= "\u9fff" and char not in FALLBACK_PINYIN for char in title)


def _slugify_preserve_chinese(title: str) -> str:
    slug = title.strip().lower()
    slug = re.sub(r"[\s/_-]+", "-", slug)
    slug = re.sub(r"[^a-z0-9\u4e00-\u9fff-]+", "", slug)
    slug = re.sub(r"-+", "-", slug).strip("-")
    return slug or "note"


def _pinyin_tokens(char: str) -> list[str]:
    if lazy_pinyin is not None:
        return lazy_pinyin(char)
    return [FALLBACK_PINYIN.get(char, char)]


def unique_slug(title: str, existing: set[str]) -> str:
    base = slugify(title)
    candidate = base
    suffix = 2
    while candidate in existing:
        candidate = f"{base}-{suffix}"
        suffix += 1
    return candidate
