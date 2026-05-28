from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Callable

from llm_wiki.markdown import read_markdown
from llm_wiki.models import ExtractedNote


class DedupeEngine:
    def __init__(self, threshold: float, store_dir: Path | None = None):
        self.threshold = threshold
        self.mode = "lightweight"
        self.store_dir = store_dir
        self._embedder: Callable[[str], list[float]] | None = None
        self._collection: Any | None = None
        if os.environ.get("LLM_WIKI_ENABLE_EMBEDDINGS") == "1":
            self._embedder = self._load_embedder()
            self._collection = self._load_collection()
            if self._embedder is not None and self._collection is not None:
                self.mode = "chromadb"

    def find_candidates(self, note: ExtractedNote, paths: list[Path]) -> list[dict[str, object]]:
        if self._embedder is None or self._collection is None:
            return self._find_lightweight(note, paths)
        try:
            return self._find_embedding(note, paths)
        except Exception:
            self.mode = "lightweight"
            return self._find_lightweight(note, paths)

    def _find_lightweight(self, note: ExtractedNote, paths: list[Path]) -> list[dict[str, object]]:
        candidates: list[dict[str, object]] = []
        for path in paths:
            metadata, body = read_markdown(path)
            similarity = light_similarity(note.title, str(metadata.get("title", path.stem)))
            if similarity >= self.threshold:
                candidates.append(_candidate(path, metadata, body, similarity))
        return candidates

    def _find_embedding(self, note: ExtractedNote, paths: list[Path]) -> list[dict[str, object]]:
        assert self._embedder is not None
        assert self._collection is not None
        path_by_id: dict[str, Path] = {}
        ids: list[str] = []
        embeddings: list[list[float]] = []
        documents: list[str] = []
        metadatas: list[dict[str, str]] = []
        for path in paths:
            metadata, body = read_markdown(path)
            doc_id = str(path.resolve())
            path_by_id[doc_id] = path
            ids.append(doc_id)
            text = _embedding_text(str(metadata.get("title", path.stem)), _section_excerpt(body, "核心结论"))
            embeddings.append(self._embedder(text))
            documents.append(text)
            metadatas.append({"title": str(metadata.get("title", path.stem))})
        if ids:
            self._collection.upsert(
                ids=ids,
                embeddings=embeddings,
                documents=documents,
                metadatas=metadatas,
            )
        candidates: list[dict[str, object]] = []
        query_vector = self._embedder(_embedding_text(note.title, note.core_conclusion))
        results = self._collection.query(query_embeddings=[query_vector], n_results=max(1, len(paths)))
        result_ids = results.get("ids", [[]])[0]
        result_distances = results.get("distances", [[]])[0]
        for doc_id, distance in zip(result_ids, result_distances):
            path = path_by_id.get(doc_id)
            if path is None:
                continue
            metadata, body = read_markdown(path)
            similarity = _distance_to_similarity(float(distance))
            if similarity >= self.threshold:
                candidates.append(_candidate(path, metadata, body, similarity))
        return candidates

    def _load_embedder(self) -> Callable[[str], list[float]] | None:
        try:
            from sentence_transformers import SentenceTransformer
        except Exception:
            return None
        try:
            model = SentenceTransformer("shibing624/text2vec-base-chinese", local_files_only=True)
        except Exception:
            return None

        def embed(text: str) -> list[float]:
            vector = model.encode(text, normalize_embeddings=True)
            return [float(value) for value in vector]

        return embed

    def _load_collection(self) -> Any | None:
        if self.store_dir is None:
            return None
        try:
            import chromadb
        except Exception:
            return None
        try:
            self.store_dir.mkdir(parents=True, exist_ok=True)
            client = chromadb.PersistentClient(path=str(self.store_dir))
            return client.get_or_create_collection("llm_wiki_notes")
        except Exception:
            return None


def light_similarity(left: str, right: str) -> float:
    if left.strip().casefold() == right.strip().casefold():
        return 1.0
    left_tokens = set(left.lower().replace("-", " ").split())
    right_tokens = set(right.lower().replace("-", " ").split())
    if not left_tokens or not right_tokens:
        return 0.0
    return len(left_tokens & right_tokens) / len(left_tokens | right_tokens)


def cosine_similarity(left: list[float], right: list[float]) -> float:
    if not left or not right or len(left) != len(right):
        return 0.0
    return sum(a * b for a, b in zip(left, right))


def _distance_to_similarity(distance: float) -> float:
    if distance < 0:
        return 0.0
    if distance <= 2:
        return max(0.0, 1.0 - distance / 2.0)
    return 1.0 / (1.0 + distance)


def _candidate(path: Path, metadata: dict[str, object], body: str, similarity: float) -> dict[str, object]:
    return {
        "title": str(metadata.get("title", path.stem)),
        "path": str(path),
        "similarity": round(similarity, 2),
        "summary": _section_excerpt(body, "核心结论"),
    }


def _embedding_text(title: str, summary: str) -> str:
    return f"{title}\n{summary}".strip()


def _section_excerpt(body: str, heading: str) -> str:
    marker = f"## {heading}"
    if marker not in body:
        return ""
    tail = body.split(marker, 1)[1].strip()
    next_section = tail.split("\n## ", 1)[0].strip()
    return next_section.splitlines()[0] if next_section else ""
