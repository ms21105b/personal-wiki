from __future__ import annotations

from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, field_validator


class ExtractedNote(BaseModel):
    title: str
    core_conclusion: str
    scenarios: str
    mechanism: str
    caveats: str
    related_topics: list[str] = Field(default_factory=list)
    source_excerpt: str
    tags: list[str] = Field(default_factory=lambda: ["ai/llm"])
    confidence: str = "medium"

    @field_validator("related_topics", "tags", mode="before")
    @classmethod
    def normalize_string_list(cls, value: Any) -> list[str] | Any:
        if isinstance(value, str):
            return [item.strip() for item in value.replace("，", ",").split(",") if item.strip()]
        return value

    @field_validator("core_conclusion", "scenarios", "mechanism", "caveats", "source_excerpt", mode="before")
    @classmethod
    def normalize_text_field(cls, value: Any) -> str | Any:
        if isinstance(value, list):
            return "\n".join(str(item).strip() for item in value if str(item).strip())
        return value

    @field_validator("confidence", mode="before")
    @classmethod
    def normalize_confidence(cls, value: Any) -> str:
        if isinstance(value, (int, float)):
            if value >= 0.8:
                return "high"
            if value >= 0.5:
                return "medium"
            return "low"
        if isinstance(value, str):
            normalized = value.strip().lower()
            if normalized in {"high", "medium", "low"}:
                return normalized
        return "medium"


class CapturePack(BaseModel):
    title: str
    one_sentence: str
    structured_summary: list[str] = Field(default_factory=list)
    reusable_points: list[str] = Field(default_factory=list)
    do_not_split: list[str] = Field(default_factory=list)
    follow_up_questions: list[str] = Field(default_factory=list)
    topics: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=lambda: ["ai/llm"])
    source_excerpt: str

    @field_validator(
        "structured_summary",
        "reusable_points",
        "do_not_split",
        "follow_up_questions",
        mode="before",
    )
    @classmethod
    def normalize_text_list(cls, value: Any) -> list[str] | Any:
        if isinstance(value, str):
            return [value.strip()] if value.strip() else []
        return value

    @field_validator(
        "topics",
        "tags",
        mode="before",
    )
    @classmethod
    def normalize_string_list(cls, value: Any) -> list[str] | Any:
        if isinstance(value, str):
            return [item.strip() for item in value.replace("，", ",").split(",") if item.strip()]
        return value


class MergeAction(BaseModel):
    target_path: Path
    target_title: str
    confidence: str = "medium"
    append_summary: str
    source_excerpt: str
    source_note: str

    model_config = {"arbitrary_types_allowed": True}


class QueryNote(BaseModel):
    title: str
    one_sentence: str
    summary: list[str] = Field(default_factory=list)
    key_takeaways: list[str] = Field(default_factory=list)
    follow_up_questions: list[str] = Field(default_factory=list)
    topics: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=lambda: ["ai/llm"])
    source_excerpt: str

    @field_validator("summary", "key_takeaways", "follow_up_questions", mode="before")
    @classmethod
    def normalize_text_list(cls, value: Any) -> list[str] | Any:
        if isinstance(value, str):
            return [value.strip()] if value.strip() else []
        return value

    @field_validator("topics", "tags", mode="before")
    @classmethod
    def normalize_string_list(cls, value: Any) -> list[str] | Any:
        if isinstance(value, str):
            return [item.strip() for item in value.replace("，", ",").split(",") if item.strip()]
        return value


class WikiProposal(BaseModel):
    type: str
    target_title: str
    action: str
    confidence: str = "medium"
    summary: str
    definition: str = ""
    scenarios: str = ""
    mechanism: str = ""
    boundaries: str = ""
    rationale: str = ""
    source_excerpt: str

    @field_validator("definition", "scenarios", "mechanism", "boundaries", mode="before")
    @classmethod
    def normalize_optional_text_field(cls, value: Any) -> str | Any:
        if isinstance(value, list):
            return "\n".join(str(item).strip() for item in value if str(item).strip())
        return value

    @field_validator("confidence", mode="before")
    @classmethod
    def normalize_confidence(cls, value: Any) -> str:
        return ExtractedNote.normalize_confidence(value)


class V4IngestResult(BaseModel):
    written: bool
    query: QueryNote | None = None
    proposals: list[WikiProposal] = Field(default_factory=list)
    source_path: Path | None = None
    query_paths: list[Path] = Field(default_factory=list)
    action_paths: list[Path] = Field(default_factory=list)

    model_config = {"arbitrary_types_allowed": True}


class IngestResult(BaseModel):
    written: bool
    notes: list[ExtractedNote]
    source_path: Path | None = None
    note_paths: list[Path] = Field(default_factory=list)
    packs: list[CapturePack] = Field(default_factory=list)
    pack_paths: list[Path] = Field(default_factory=list)
    merge_actions: list[MergeAction] = Field(default_factory=list)
    merge_action_paths: list[Path] = Field(default_factory=list)

    model_config = {"arbitrary_types_allowed": True}


class PendingNote(BaseModel):
    id: int
    path: Path
    title: str
    summary: str
    kind: str = "atomic-note"
    tags: list[str] = Field(default_factory=list)
    related: list[str] = Field(default_factory=list)
    merge_candidates: list[dict[str, object]] = Field(default_factory=list)
    source_note: str = ""
    action: str = ""
    confidence: str = ""
    source_excerpt: str = ""
    quality_warnings: list[str] = Field(default_factory=list)

    model_config = {"arbitrary_types_allowed": True}


class CommitResult(BaseModel):
    committed: int
    note_paths: list[Path] = Field(default_factory=list)

    model_config = {"arbitrary_types_allowed": True}
