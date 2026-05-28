from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel, Field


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


class IngestResult(BaseModel):
    written: bool
    notes: list[ExtractedNote]
    source_path: Path | None = None
    note_paths: list[Path] = Field(default_factory=list)

    model_config = {"arbitrary_types_allowed": True}


class PendingNote(BaseModel):
    id: int
    path: Path
    title: str
    summary: str
    tags: list[str] = Field(default_factory=list)
    related: list[str] = Field(default_factory=list)
    merge_candidates: list[dict[str, object]] = Field(default_factory=list)

    model_config = {"arbitrary_types_allowed": True}


class CommitResult(BaseModel):
    committed: int
    note_paths: list[Path] = Field(default_factory=list)

    model_config = {"arbitrary_types_allowed": True}
