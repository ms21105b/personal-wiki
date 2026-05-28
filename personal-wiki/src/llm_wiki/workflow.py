from __future__ import annotations

import shutil
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

from llm_wiki.config import default_config_dir, ensure_global_rules, load_config, load_rules
from llm_wiki.dedupe import DedupeEngine
from llm_wiki.extractor import Extractor, OpenAIExtractor
from llm_wiki.markdown import read_markdown, replace_frontmatter, write_markdown
from llm_wiki.models import CommitResult, ExtractedNote, IngestResult, PendingNote
from llm_wiki.slug import unique_slug


class LlmWikiApp:
    def __init__(self, config_dir: Path | None = None, extractor: Extractor | None = None):
        self.config_dir = config_dir or default_config_dir()
        self.config = load_config(self.config_dir)
        self.extractor = extractor or OpenAIExtractor(self.config.llm)

    def ingest(
        self,
        *,
        vault: Path | None,
        raw_text: str,
        platform: str,
        model: str,
        dry_run: bool = False,
    ) -> IngestResult:
        vault_path = self._resolve_vault(vault)
        if len(raw_text.strip()) < 1:
            raise ValueError("Input is empty.")

        rules = load_rules(self.config_dir, vault_path)
        notes = self.extractor.extract(raw_text, rules)
        if dry_run:
            return IngestResult(written=False, notes=notes)

        self._ensure_tree(vault_path)
        ensure_global_rules(self.config_dir)
        source_id = self._next_source_id(vault_path)
        source_path = vault_path / "AI Knowledge" / "_Inbox" / "Sources" / f"{source_id}.md"
        source_meta = {
            "type": "source",
            "date": self._today(),
            "platform": platform,
            "model": model,
            "source_platform": platform,
            "source_model": model,
            "updated": self._today(),
            "review_state": "pending",
        }
        source_body = f"# 来源 {source_id}\n\n## 原始片段\n{_quote_block(raw_text)}"
        write_markdown(source_path, source_meta, source_body)

        existing_slugs = self._existing_slugs(vault_path)
        note_paths: list[Path] = []
        for note in notes:
            slug = unique_slug(note.title, existing_slugs)
            existing_slugs.add(slug)
            candidates = self._merge_candidates(vault_path, note)
            note_path = vault_path / "AI Knowledge" / "_Inbox" / "Atomic" / f"{slug}.md"
            metadata = {
                "title": note.title,
                "type": "atomic-note",
                "source_platform": platform,
                "source_model": model,
                "source_note": f"[[_Inbox/Sources/{source_id}]]",
                "created": self._today(),
                "updated": self._today(),
                "review_state": "pending",
                "confidence": note.confidence,
                "tags": note.tags,
                "related": [f"[[Topics/{topic}]]" for topic in note.related_topics],
                "merge_candidates": candidates,
            }
            write_markdown(note_path, metadata, self._atomic_body(note))
            note_paths.append(note_path)
        self._write_base(vault_path)
        return IngestResult(written=True, notes=notes, source_path=source_path, note_paths=note_paths)

    def review(self, *, vault: Path | None) -> list[PendingNote]:
        vault_path = self._resolve_vault(vault)
        inbox = vault_path / "AI Knowledge" / "_Inbox" / "Atomic"
        if not inbox.exists():
            return []
        pending: list[PendingNote] = []
        paths = sorted(inbox.glob("*.md"), key=self._pending_sort_key)
        for index, path in enumerate(paths, start=1):
            metadata, body = read_markdown(path)
            if metadata.get("review_state") != "pending":
                continue
            pending.append(
                PendingNote(
                    id=index,
                    path=path,
                    title=str(metadata.get("title", path.stem)),
                    summary=_section_excerpt(body, "核心结论"),
                    tags=list(metadata.get("tags", [])),
                    related=list(metadata.get("related", [])),
                    merge_candidates=list(metadata.get("merge_candidates", [])),
                )
            )
        return pending

    def commit(
        self,
        *,
        vault: Path | None,
        ids: list[int] | None = None,
        all_notes: bool = False,
        resolve_merges: bool = False,
    ) -> CommitResult:
        vault_path = self._resolve_vault(vault)
        pending = self.review(vault=vault_path)
        selected_ids = {item.id for item in pending} if all_notes else set(ids or [])
        if selected_ids:
            valid_ids = {item.id for item in pending}
            invalid_ids = sorted(selected_ids - valid_ids)
            if invalid_ids:
                joined = ", ".join(str(item) for item in invalid_ids)
                raise ValueError(f"Invalid pending note id(s): {joined}")
        if not selected_ids:
            return CommitResult(committed=0)

        committed_paths: list[Path] = []
        committed_meta: list[dict[str, Any]] = []
        source_paths: set[Path] = set()
        for item in pending:
            if item.id not in selected_ids:
                continue
            metadata, _ = read_markdown(item.path)
            final_path = vault_path / "AI Knowledge" / "Atomic" / item.path.name
            if final_path.exists():
                item.path.unlink(missing_ok=True)
                continue
            source_link = metadata.get("source_note")
            source = _source_path_from_link(vault_path, source_link)
            source_id = _source_id_from_link(source_link)
            updates: dict[str, Any] = {"review_state": "approved", "updated": self._today()}
            if source_id:
                updates["source_note"] = f"[[Sources/{source_id}]]"
            replace_frontmatter(item.path, updates)
            final_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(item.path), str(final_path))
            metadata, _ = read_markdown(final_path)
            committed_meta.append(metadata)
            committed_paths.append(final_path)
            if source is not None:
                source_paths.add(source)
            if resolve_merges:
                self._resolve_merge_links(vault_path, metadata, final_path)

        for source_path in source_paths:
            self._commit_source(source_path, vault_path)

        if committed_paths:
            self._regenerate_topics(vault_path)
            self._regenerate_index(vault_path)
            self._write_base(vault_path)
            self._append_log(vault_path, committed_meta, len(committed_paths))
        return CommitResult(committed=len(committed_paths), note_paths=committed_paths)

    def _resolve_vault(self, vault: Path | None) -> Path:
        candidate = vault or self.config.default_vault
        if candidate is None:
            raise ValueError("Vault path is required. Run `llm-wiki config` or pass --vault.")
        vault_path = candidate.expanduser().resolve()
        if not vault_path.exists():
            raise ValueError(f"Vault path does not exist: {vault_path}")
        if not vault_path.is_dir():
            raise ValueError(f"Vault path is not a directory: {vault_path}")
        return vault_path

    def _ensure_tree(self, vault: Path) -> None:
        for rel in [
            "_Inbox/Atomic",
            "_Inbox/Sources",
            "Atomic",
            "Sources",
            "Topics",
        ]:
            (vault / "AI Knowledge" / rel).mkdir(parents=True, exist_ok=True)

    def _today(self) -> str:
        return datetime.now().strftime("%Y-%m-%d")

    def _now_minutes(self) -> str:
        return datetime.now().strftime("%Y-%m-%d %H:%M")

    def _next_source_id(self, vault: Path) -> str:
        today = self._today()
        existing: list[int] = []
        for root in ["_Inbox/Sources", "Sources"]:
            for path in (vault / "AI Knowledge" / root).glob(f"{today}-*.md"):
                try:
                    existing.append(int(path.stem.rsplit("-", 1)[1]))
                except (IndexError, ValueError):
                    continue
        return f"{today}-{(max(existing) if existing else 0) + 1:03d}"

    def _existing_slugs(self, vault: Path) -> set[str]:
        slugs: set[str] = set()
        for root in ["_Inbox/Atomic", "Atomic"]:
            folder = vault / "AI Knowledge" / root
            if folder.exists():
                slugs.update(path.stem for path in folder.glob("*.md"))
        return slugs

    def _merge_candidates(self, vault: Path, note: ExtractedNote) -> list[dict[str, object]]:
        engine = DedupeEngine(
            self.config.similarity_threshold,
            store_dir=self.config_dir / "embeddings" / _safe_store_name(vault),
        )
        candidates = engine.find_candidates(note, self._atomic_files(vault))
        for candidate in candidates:
            candidate["path"] = _vault_relative(vault, Path(str(candidate["path"])))
        return candidates

    def _atomic_files(self, vault: Path) -> list[Path]:
        files: list[Path] = []
        for root in ["Atomic", "_Inbox/Atomic"]:
            folder = vault / "AI Knowledge" / root
            if folder.exists():
                files.extend(sorted(folder.glob("*.md")))
        return files

    def _pending_sort_key(self, path: Path) -> tuple[str, str]:
        metadata, _ = read_markdown(path)
        return str(metadata.get("source_note", "")), path.name

    def _atomic_body(self, note: ExtractedNote) -> str:
        links = "\n".join(f"- [[Topics/{topic}]]" for topic in note.related_topics) or "- "
        return f"""# {note.title}

## 核心结论
{note.core_conclusion}

## 适用场景
{note.scenarios}

## 方法或机制
{note.mechanism}

## 注意事项
{note.caveats}

## 相关链接
{links}

## 来源摘录
> {note.source_excerpt[:150]}
"""

    def _commit_source(self, source_path: Path, vault: Path) -> None:
        if not source_path.exists():
            return
        final = vault / "AI Knowledge" / "Sources" / source_path.name
        if final.exists():
            source_path.unlink(missing_ok=True)
            return
        replace_frontmatter(source_path, {"review_state": "approved"})
        final.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(source_path), str(final))

    def _regenerate_topics(self, vault: Path) -> None:
        topic_map: dict[str, list[Path]] = {}
        for path in sorted((vault / "AI Knowledge" / "Atomic").glob("*.md")):
            metadata, _ = read_markdown(path)
            for related in metadata.get("related", []):
                topic = _topic_from_link(str(related))
                if topic:
                    topic_map.setdefault(topic, []).append(path)
        topics_dir = vault / "AI Knowledge" / "Topics"
        topics_dir.mkdir(parents=True, exist_ok=True)
        for topic, note_paths in topic_map.items():
            body = [
                f"# {topic}",
                "",
                "## 概述",
                "由 LLM-Wiki 根据已批准原子卡片自动维护。",
                "",
                "## 相关卡片",
            ]
            body.extend(f"- [[../Atomic/{path.stem}]]" for path in note_paths)
            write_markdown(
                topics_dir / f"{topic}.md",
                {"type": "topic", "updated": self._today()},
                "\n".join(body),
            )

    def _regenerate_index(self, vault: Path) -> None:
        by_topic: dict[str, list[str]] = {}
        by_tag: dict[str, list[str]] = {}
        for path in sorted((vault / "AI Knowledge" / "Atomic").glob("*.md")):
            metadata, _ = read_markdown(path)
            title = str(metadata.get("title", path.stem))
            link = f"[[Atomic/{path.stem}|{title}]]"
            for related in metadata.get("related", []):
                topic = _topic_from_link(str(related)) or "Uncategorized"
                by_topic.setdefault(topic, []).append(link)
            for tag in metadata.get("tags", []):
                by_tag.setdefault(str(tag), []).append(link)

        lines = ["# AI Knowledge Index", "", "## By Topic"]
        for topic, links in sorted(by_topic.items()):
            lines.append(f"### {topic}")
            lines.extend(f"- {link}" for link in links)
            lines.append("")
        lines.append("## By Tag")
        for tag, links in sorted(by_tag.items()):
            lines.append(f"### #{tag}")
            lines.extend(f"- {link}" for link in links)
            lines.append("")
        (vault / "AI Knowledge").mkdir(parents=True, exist_ok=True)
        (vault / "AI Knowledge" / "index.md").write_text("\n".join(lines).rstrip() + "\n")

    def _write_base(self, vault: Path) -> None:
        data = {
            "filters": 'file.inFolder("AI Knowledge")',
            "views": [
                {
                    "type": "table",
                    "name": "Pending",
                    "filters": {"and": ['review_state == "pending"']},
                    "order": ["file.name", "review_state", "source_model", "updated"],
                },
                {
                    "type": "table",
                    "name": "By Source Model",
                    "groupBy": {"property": "source_model", "direction": "ASC"},
                    "order": ["file.name", "source_model", "review_state", "updated"],
                },
                {
                    "type": "table",
                    "name": "Recently Updated",
                    "order": ["file.name", "updated", "review_state", "source_model"],
                },
            ],
        }
        path = vault / "AI Knowledge" / "AI 知识整理.base"
        path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False))

    def _append_log(self, vault: Path, metadata: list[dict[str, Any]], count: int) -> None:
        platform = str(metadata[0].get("source_platform", "")) if metadata else ""
        model = str(metadata[0].get("source_model", "")) if metadata else ""
        path = vault / "AI Knowledge" / "整理日志.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            path.write_text("# 整理日志\n\n")
        with path.open("a") as handle:
            handle.write(f"- {self._now_minutes()} | {platform} | {model} | {count} committed\n")

    def _resolve_merge_links(self, vault: Path, metadata: dict[str, Any], final_path: Path) -> None:
        for candidate in metadata.get("merge_candidates", []):
            candidate_path = vault / str(candidate.get("path", ""))
            if not candidate_path.exists():
                continue
            candidate_meta, body = read_markdown(candidate_path)
            link = f"[[../Atomic/{final_path.stem}]]"
            if link not in body:
                body = _append_list_item_to_section(body, "相关链接", link)
                write_markdown(candidate_path, candidate_meta, body)


def _quote_block(text: str) -> str:
    return "\n".join(f"> {line}" if line else ">" for line in text.splitlines()) + "\n"


def _section_excerpt(body: str, heading: str) -> str:
    marker = f"## {heading}"
    if marker not in body:
        return ""
    tail = body.split(marker, 1)[1].strip()
    next_section = tail.split("\n## ", 1)[0].strip()
    return next_section.splitlines()[0] if next_section else ""


def _append_list_item_to_section(body: str, heading: str, item: str) -> str:
    marker = f"## {heading}"
    line = f"- {item}"
    if marker not in body:
        return body.rstrip() + f"\n\n{marker}\n{line}\n"

    before, tail = body.split(marker, 1)
    if "\n## " in tail:
        section, after = tail.split("\n## ", 1)
        next_heading = "\n## " + after
    else:
        section = tail
        next_heading = ""
    section = section.rstrip()
    if line not in section:
        section = f"{section}\n{line}" if section else f"\n{line}"
    return f"{before}{marker}{section}\n{next_heading}".rstrip() + "\n"


def _vault_relative(vault: Path, path: Path) -> str:
    try:
        return str(path.relative_to(vault))
    except ValueError:
        return str(path)


def _topic_from_link(link: str) -> str | None:
    if "[[Topics/" not in link:
        return None
    return link.split("[[Topics/", 1)[1].split("]]", 1)[0]


def _source_path_from_link(vault: Path, link: object) -> Path | None:
    source_id = _source_id_from_link(link)
    if source_id is None:
        return None
    if isinstance(link, str) and "[[_Inbox/Sources/" in link:
        return vault / "AI Knowledge" / "_Inbox" / "Sources" / f"{source_id}.md"
    return vault / "AI Knowledge" / "Sources" / f"{source_id}.md"


def _source_id_from_link(link: object) -> str | None:
    if not isinstance(link, str):
        return None
    for prefix in ("[[_Inbox/Sources/", "[[Sources/"):
        if prefix in link:
            return link.split(prefix, 1)[1].split("]]", 1)[0]
    return None


def _safe_store_name(vault: Path) -> str:
    return "".join(char if char.isalnum() else "-" for char in str(vault.resolve())).strip("-")
