from __future__ import annotations

import json
import re
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

from llm_wiki.config import default_config_dir, ensure_global_rules, load_config, load_rules
from llm_wiki.dedupe import DedupeEngine
from llm_wiki.extractor import Extractor, OpenAIExtractor
from llm_wiki.markdown import read_markdown, replace_frontmatter, write_markdown
from llm_wiki.models import (
    CapturePack,
    CommitResult,
    ExtractedNote,
    IngestResult,
    MergeAction,
    PendingNote,
    QueryNote,
    V4IngestResult,
    WikiProposal,
)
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
        capture_pack: bool = False,
        merge_short: bool = False,
    ) -> IngestResult:
        vault_path = self._resolve_vault(vault)
        if len(raw_text.strip()) < 1:
            raise ValueError("Input is empty.")

        rules = load_rules(self.config_dir, vault_path)
        packs: list[CapturePack] = []
        if capture_pack:
            pack, notes = self._extract_capture(raw_text, rules)
            packs = [pack]
            notes = [self._limit_note_tags(note) for note in notes[:3]]
        else:
            notes = self.extractor.extract(raw_text, rules)
        if dry_run:
            return IngestResult(written=False, notes=notes, packs=packs)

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

        if merge_short and not capture_pack:
            action = self._merge_action(vault_path, notes, source_id)
            if action is not None:
                action_path = self._write_merge_action(vault_path, source_id, action)
                self._write_base(vault_path)
                return IngestResult(
                    written=True,
                    notes=notes,
                    source_path=source_path,
                    merge_actions=[action],
                    merge_action_paths=[action_path],
                )

        pack_paths: list[Path] = []
        for pack in packs:
            pack_paths.append(self._write_pack(vault_path, source_id, platform, model, pack, len(notes)))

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
        return IngestResult(
            written=True,
            notes=notes,
            packs=packs,
            source_path=source_path,
            note_paths=note_paths,
            pack_paths=pack_paths,
        )

    def review(self, *, vault: Path | None) -> list[PendingNote]:
        vault_path = self._resolve_vault(vault)
        pending: list[PendingNote] = []
        paths = [
            *sorted((vault_path / "AI Knowledge" / "_Inbox" / "Packs").glob("*.md"), key=self._pending_sort_key),
            *sorted((vault_path / "AI Knowledge" / "_Inbox" / "Merges").glob("*.md"), key=self._pending_sort_key),
            *sorted((vault_path / "AI Knowledge" / "_Inbox" / "Atomic").glob("*.md"), key=self._pending_sort_key),
        ]
        for index, path in enumerate(paths, start=1):
            metadata, body = read_markdown(path)
            if metadata.get("review_state") != "pending":
                continue
            kind = str(metadata.get("type", "atomic-note"))
            if kind == "capture-pack":
                title = str(metadata.get("title", path.stem))
                summary = _section_excerpt(body, "一句话结论")
                tags = list(metadata.get("tags", []))
                related = [f"[[Topics/{topic}]]" for topic in metadata.get("topics", [])]
            elif kind == "merge-action":
                title = f"Merge into {metadata.get('target_title', path.stem)}"
                summary = _section_excerpt(body, "追加内容")
                tags = []
                related = [str(metadata.get("target_note", ""))]
            else:
                title = str(metadata.get("title", path.stem))
                summary = _section_excerpt(body, "核心结论")
                tags = list(metadata.get("tags", []))
                related = list(metadata.get("related", []))
            pending.append(
                PendingNote(
                    id=index,
                    path=path,
                    title=title,
                    summary=summary,
                    kind=kind,
                    tags=tags,
                    related=related,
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
            kind = str(metadata.get("type", "atomic-note"))
            if kind == "capture-pack":
                source = _source_path_from_link(vault_path, metadata.get("source_note"))
                final_path = self._commit_pack(item.path, vault_path, metadata)
                if final_path is not None:
                    metadata, _ = read_markdown(final_path)
                    committed_meta.append(metadata)
                    committed_paths.append(final_path)
                    if source is not None:
                        source_paths.add(source)
                continue
            if kind == "merge-action":
                target = self._apply_merge_action(item.path, vault_path, metadata)
                if target is not None:
                    committed_meta.append(metadata)
                    committed_paths.append(target)
                    source = _source_path_from_link(vault_path, metadata.get("source_note"))
                    if source is not None:
                        source_paths.add(source)
                continue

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
            "_Inbox/Packs",
            "_Inbox/Merges",
            "_Inbox/Sources",
            "Atomic",
            "Packs",
            "Sources",
            "Topics",
        ]:
            (vault / "AI Knowledge" / rel).mkdir(parents=True, exist_ok=True)

    def init_v4(self, *, vault: Path | None) -> Path:
        vault_path = self._resolve_vault(vault)
        root = vault_path / "AI Knowledge"
        for rel in [
            "raw/sources",
            "raw/assets",
            "wiki/entities",
            "wiki/concepts",
            "wiki/sources",
            "wiki/queries",
            "wiki/synthesis",
            "wiki/comparisons",
            ".llm-wiki/inbox/queries",
            ".llm-wiki/inbox/concepts",
            ".llm-wiki/inbox/synthesis",
            ".llm-wiki/inbox/comparisons",
            ".llm-wiki/inbox/entities",
            ".llm-wiki/inbox/sources",
            ".llm-wiki/inbox/actions",
            ".llm-wiki/history",
        ]:
            (root / rel).mkdir(parents=True, exist_ok=True)
        _write_text_if_missing(root / "purpose.md", _default_purpose())
        _write_text_if_missing(root / "schema.md", _default_schema())
        _write_text_if_missing(root / "wiki" / "overview.md", "# Overview\n\nV5 wiki overview will be rebuilt from approved pages.\n")
        _write_text_if_missing(root / "wiki" / "index.md", "# Index\n\nV5 wiki index will be rebuilt from approved pages.\n")
        _write_text_if_missing(root / "wiki" / "log.md", "# Log\n")
        config_path = root / ".llm-wiki" / "config.json"
        if not config_path.exists():
            config_path.write_text(json.dumps({"version": 4}, ensure_ascii=False, indent=2) + "\n")
        self._write_base(vault_path)
        return root

    def ingest_v4(
        self,
        *,
        vault: Path | None,
        raw_text: str,
        platform: str,
        model: str,
        dry_run: bool = False,
    ) -> V4IngestResult:
        vault_path = self._resolve_vault(vault)
        if len(raw_text.strip()) < 1:
            raise ValueError("Input is empty.")
        self.init_v4(vault=vault_path)
        rules = self._load_v4_rules(vault_path)
        query, proposals = self._extract_v4_capture(raw_text, rules)
        proposals = proposals[:5]
        if dry_run:
            return V4IngestResult(written=False, query=query, proposals=proposals)

        source_id = self._next_v4_source_id(vault_path)
        source_path = vault_path / "AI Knowledge" / ".llm-wiki" / "inbox" / "sources" / f"{source_id}.md"
        source_meta = {
            "type": "raw-source",
            "date": self._today(),
            "platform": platform,
            "model": model,
            "source_platform": platform,
            "source_model": model,
            "created": self._today(),
            "updated": self._today(),
            "review_state": "pending",
        }
        source_body = f"# Raw Source {source_id}\n\n## 原始片段\n{_quote_block(raw_text)}"
        write_markdown(source_path, source_meta, source_body)

        query_path = self._write_v4_query(vault_path, source_id, platform, model, query, len(proposals))
        action_paths = [
            self._write_v4_action(vault_path, source_id, index, platform, model, proposal)
            for index, proposal in enumerate(proposals, start=1)
        ]
        self._write_base(vault_path)
        return V4IngestResult(
            written=True,
            query=query,
            proposals=proposals,
            source_path=source_path,
            query_paths=[query_path],
            action_paths=action_paths,
        )

    def ingest_v4_short(
        self,
        *,
        vault: Path | None,
        raw_text: str,
        platform: str,
        model: str,
        dry_run: bool = False,
    ) -> V4IngestResult:
        vault_path = self._resolve_vault(vault)
        if len(raw_text.strip()) < 1:
            raise ValueError("Input is empty.")
        self.init_v4(vault=vault_path)
        rules = self._load_v4_rules(vault_path)
        notes = self.extractor.extract(raw_text, rules)
        if not notes:
            return V4IngestResult(written=False)
        note = notes[0]
        candidates = self._v4_approved_candidates(vault_path, note)
        if len(candidates) == 1:
            candidate = candidates[0]
            proposal = WikiProposal(
                type="concept_update",
                target_title=str(candidate["title"]),
                action="append",
                confidence="high",
                summary=note.core_conclusion,
                rationale="唯一高置信 V4 concept 匹配。",
                source_excerpt=note.source_excerpt,
            )
        else:
            proposal = WikiProposal(
                type="concept_update",
                target_title=note.title,
                action="create",
                confidence=note.confidence,
                summary=note.core_conclusion,
                rationale="没有唯一高置信匹配，创建候选 concept。",
                source_excerpt=note.source_excerpt,
            )
        if dry_run:
            return V4IngestResult(written=False, proposals=[proposal])

        source_id = self._next_v4_source_id(vault_path)
        source_path = vault_path / "AI Knowledge" / ".llm-wiki" / "inbox" / "sources" / f"{source_id}.md"
        source_meta = {
            "type": "raw-source",
            "date": self._today(),
            "platform": platform,
            "model": model,
            "source_platform": platform,
            "source_model": model,
            "created": self._today(),
            "updated": self._today(),
            "review_state": "pending",
        }
        source_body = f"# Raw Source {source_id}\n\n## 原始片段\n{_quote_block(raw_text)}"
        write_markdown(source_path, source_meta, source_body)
        if len(candidates) == 1:
            action_path = self._write_v4_action_for_target(
                vault_path,
                source_id,
                1,
                platform,
                model,
                proposal,
                Path(str(candidates[0]["path"])),
            )
        else:
            action_path = self._write_v4_action(vault_path, source_id, 1, platform, model, proposal)
        self._write_base(vault_path)
        return V4IngestResult(
            written=True,
            proposals=[proposal],
            source_path=source_path,
            action_paths=[action_path],
        )

    def review_v4(self, *, vault: Path | None) -> list[PendingNote]:
        vault_path = self._resolve_vault(vault)
        root = vault_path / "AI Knowledge" / ".llm-wiki" / "inbox"
        paths = [
            *sorted((root / "queries").glob("*.md"), key=self._pending_sort_key),
            *sorted((root / "actions").glob("*.md"), key=self._pending_sort_key),
        ]
        pending: list[PendingNote] = []
        for index, path in enumerate(paths, start=1):
            metadata, body = read_markdown(path)
            if metadata.get("review_state") != "pending":
                continue
            kind = str(metadata.get("type", "query-note"))
            if kind == "wiki-action":
                action = str(metadata.get("action", "append")).capitalize()
                target_type = str(metadata.get("target_type", "concept"))
                title = f"{action} {target_type}: {metadata.get('target_title', path.stem)}"
                summary = _section_excerpt(body, "更新内容")
                tags: list[str] = []
                related = [str(metadata.get("target_path", ""))]
                source_excerpt = _section_excerpt(body, "来源摘录").lstrip("> ").strip()
            else:
                title = str(metadata.get("title", path.stem))
                summary = _section_excerpt(body, "一句话结论")
                tags = list(metadata.get("tags", []))
                related = [str(topic) for topic in metadata.get("topics", [])]
                source_excerpt = _section_excerpt(body, "来源")
            pending.append(
                PendingNote(
                    id=index,
                    path=path,
                    title=title,
                    summary=summary,
                    kind=kind,
                    tags=tags,
                    related=related,
                    merge_candidates=[],
                    source_note=str(metadata.get("source_note", "")),
                    action=str(metadata.get("action", "")),
                    confidence=str(metadata.get("confidence", "")),
                    source_excerpt=source_excerpt,
                    quality_warnings=list(metadata.get("quality_warnings", [])),
                )
            )
        return pending

    def commit_v4(
        self,
        *,
        vault: Path | None,
        ids: list[int] | None = None,
        all_notes: bool = False,
    ) -> CommitResult:
        vault_path = self._resolve_vault(vault)
        pending = self.review_v4(vault=vault_path)
        selected_ids = {item.id for item in pending} if all_notes else set(ids or [])
        if selected_ids:
            valid_ids = {item.id for item in pending}
            invalid_ids = sorted(selected_ids - valid_ids)
            if invalid_ids:
                joined = ", ".join(str(item) for item in invalid_ids)
                raise ValueError(f"Invalid pending note id(s): {joined}")
        if not selected_ids:
            return CommitResult(committed=0)

        blocked = [
            item
            for item in pending
            if item.id in selected_ids and _has_high_risk_warning(item.quality_warnings)
        ]
        if blocked:
            titles = ", ".join(item.title for item in blocked)
            raise ValueError(f"Cannot commit V4 item(s) with high-risk quality warnings: {titles}")

        committed_paths: list[Path] = []
        source_paths: set[Path] = set()
        for item in pending:
            if item.id not in selected_ids:
                continue
            metadata, _ = read_markdown(item.path)
            kind = str(metadata.get("type", "query-note"))
            if kind == "query-note":
                final_path = self._commit_v4_query(item.path, vault_path, metadata)
                if final_path is not None:
                    committed_paths.append(final_path)
                    source = _v4_source_path_from_link(vault_path, metadata.get("source_note"))
                    if source is not None:
                        source_paths.add(source)
                continue
            if kind == "wiki-action":
                target = self._apply_v4_action(item.path, vault_path, metadata)
                if target is not None:
                    committed_paths.append(target)
                    source = _v4_source_path_from_link(vault_path, metadata.get("source_note"))
                    if source is not None:
                        source_paths.add(source)

        for source_path in source_paths:
            self._commit_v4_source(source_path, vault_path)

        if committed_paths:
            self.rebuild_v4(vault=vault_path)
            self._append_v4_log(vault_path, len(committed_paths))
        return CommitResult(committed=len(committed_paths), note_paths=committed_paths)

    def migrate_v4(self, *, vault: Path | None, dry_run: bool = True, apply: bool = False) -> dict[str, Any]:
        vault_path = self._resolve_vault(vault)
        root = vault_path / "AI Knowledge"
        packs = sorted((root / "Packs").glob("*.md"))
        atomic = sorted((root / "Atomic").glob("*.md"))
        sources = sorted((root / "Sources").glob("*.md"))
        topics = sorted((root / "Topics").glob("*.md"))
        result: dict[str, Any] = {
            "dry_run": dry_run or not apply,
            "counts": {
                "packs": len(packs),
                "atomic": len(atomic),
                "sources": len(sources),
                "topics": len(topics),
            },
            "planned": [
                *[str(root / "wiki" / "queries" / path.name) for path in packs],
                *[str(root / "wiki" / "concepts" / path.name) for path in atomic],
                *[str(root / "raw" / "sources" / path.name) for path in sources],
                *[str(root / "legacy" / "Topics" / path.name) for path in topics],
            ],
        }
        if dry_run or not apply:
            return result

        self.init_v4(vault=vault_path)
        for path in packs:
            _copy_file_if_missing(path, root / "wiki" / "queries" / path.name)
        for path in atomic:
            _copy_file_if_missing(path, root / "wiki" / "concepts" / path.name)
        for path in sources:
            raw_target = root / "raw" / "sources" / path.name
            _copy_file_if_missing(path, raw_target)
            summary = root / "wiki" / "sources" / path.name
            if not summary.exists():
                metadata, _ = read_markdown(path)
                write_markdown(
                    summary,
                    {
                        "title": metadata.get("title", f"Source {path.stem}"),
                        "type": "source-summary",
                        "review_state": "approved",
                        "updated": self._today(),
                        "raw_source": f"[[raw/sources/{path.stem}]]",
                    },
                    f"""# Source {path.stem}

## 来源摘要
由 V4 migration 从旧 Sources 目录创建。

## 贡献的知识
- 待后续整理。

## 链接到的页面
- 待后续链接。

## Raw Source
- [[raw/sources/{path.stem}]]
""",
                )
        for path in topics:
            _copy_file_if_missing(path, root / "legacy" / "Topics" / path.name)
        for name in ["index.md", "整理日志.md", "AI 知识整理.base"]:
            path = root / name
            if path.exists():
                _copy_file_if_missing(path, root / "legacy" / name)
        history = root / ".llm-wiki" / "history" / f"{self._now_minutes().replace(':', '-')}-migrate-v4.json"
        history.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
        self.rebuild_v4(vault=vault_path)
        return result

    def _extract_capture(self, raw_text: str, rules: str) -> tuple[CapturePack, list[ExtractedNote]]:
        method = getattr(self.extractor, "extract_capture", None)
        if callable(method):
            return method(raw_text, rules)
        notes = self.extractor.extract(raw_text, rules)
        title = notes[0].related_topics[0] if notes and notes[0].related_topics else (notes[0].title if notes else "Capture Pack")
        pack = CapturePack(
            title=title,
            one_sentence=notes[0].core_conclusion if notes else "整理后的对话内容。",
            structured_summary=[note.core_conclusion for note in notes[:5]],
            reusable_points=[note.title for note in notes[:3]],
            do_not_split=[],
            follow_up_questions=[],
            topics=notes[0].related_topics if notes else [],
            tags=notes[0].tags[:3] if notes else ["ai/llm"],
            source_excerpt=notes[0].source_excerpt if notes else raw_text[:150],
        )
        return pack, notes

    def _limit_note_tags(self, note: ExtractedNote) -> ExtractedNote:
        data = note.model_dump()
        data["tags"] = note.tags[:2]
        return ExtractedNote.model_validate(data)

    def _write_pack(
        self,
        vault: Path,
        source_id: str,
        platform: str,
        model: str,
        pack: CapturePack,
        atomic_count: int,
    ) -> Path:
        slug = unique_slug(pack.title, self._existing_pack_slugs(vault))
        path = vault / "AI Knowledge" / "_Inbox" / "Packs" / f"{slug}.md"
        metadata = {
            "title": pack.title,
            "type": "capture-pack",
            "source_platform": platform,
            "source_model": model,
            "source_note": f"[[_Inbox/Sources/{source_id}]]",
            "created": self._today(),
            "updated": self._today(),
            "review_state": "pending",
            "tags": pack.tags[:3],
            "topics": pack.topics,
            "atomic_count": min(atomic_count, 3),
        }
        write_markdown(path, metadata, self._pack_body(pack))
        return path

    def _existing_pack_slugs(self, vault: Path) -> set[str]:
        slugs: set[str] = set()
        for root in ["_Inbox/Packs", "Packs"]:
            folder = vault / "AI Knowledge" / root
            if folder.exists():
                slugs.update(path.stem for path in folder.glob("*.md"))
        return slugs

    def _pack_body(self, pack: CapturePack) -> str:
        return "\n".join(
            [
                f"# {pack.title}",
                "",
                "## 一句话结论",
                pack.one_sentence,
                "",
                "## 结构化摘要",
                *_list_lines(pack.structured_summary),
                "",
                "## 可复用知识点",
                *_list_lines(pack.reusable_points),
                "",
                "## 不拆分内容",
                *_list_lines(pack.do_not_split),
                "",
                "## 后续可扩展问题",
                *_list_lines(pack.follow_up_questions),
                "",
                "## 来源",
                f"> {pack.source_excerpt[:150]}",
                "",
            ]
        )

    def _merge_action(self, vault: Path, notes: list[ExtractedNote], source_id: str) -> MergeAction | None:
        if not notes:
            return None
        note = notes[0]
        candidates = self._approved_merge_candidates(vault, note)
        if len(candidates) != 1:
            return None
        candidate = candidates[0]
        target_path = Path(str(candidate["path"]))
        return MergeAction(
            target_path=target_path,
            target_title=str(candidate["title"]),
            confidence="high" if float(candidate["similarity"]) >= self.config.similarity_threshold else "medium",
            append_summary=note.core_conclusion,
            source_excerpt=note.source_excerpt[:150],
            source_note=f"[[_Inbox/Sources/{source_id}]]",
        )

    def _approved_merge_candidates(self, vault: Path, note: ExtractedNote) -> list[dict[str, object]]:
        engine = DedupeEngine(
            self.config.similarity_threshold,
            store_dir=self.config_dir / "embeddings" / _safe_store_name(vault),
        )
        candidates = engine.find_candidates(note, self._approved_atomic_files(vault))
        return [candidate for candidate in candidates if float(candidate.get("similarity", 0.0)) >= self.config.similarity_threshold]

    def _approved_atomic_files(self, vault: Path) -> list[Path]:
        folder = vault / "AI Knowledge" / "Atomic"
        return sorted(folder.glob("*.md")) if folder.exists() else []

    def _v4_approved_candidates(self, vault: Path, note: ExtractedNote) -> list[dict[str, object]]:
        engine = DedupeEngine(
            self.config.similarity_threshold,
            store_dir=self.config_dir / "embeddings" / _safe_store_name(vault),
        )
        candidates = engine.find_candidates(note, self._v4_approved_pages(vault))
        return [candidate for candidate in candidates if float(candidate.get("similarity", 0.0)) >= self.config.similarity_threshold]

    def _v4_approved_pages(self, vault: Path) -> list[Path]:
        files: list[Path] = []
        root = vault / "AI Knowledge" / "wiki"
        for rel in ["concepts", "comparisons", "synthesis", "entities"]:
            folder = root / rel
            if folder.exists():
                files.extend(sorted(folder.glob("*.md")))
        return files

    def _write_merge_action(self, vault: Path, source_id: str, action: MergeAction) -> Path:
        path = vault / "AI Knowledge" / "_Inbox" / "Merges" / f"{source_id}-merge.md"
        target_rel = _vault_relative(vault, action.target_path)
        metadata = {
            "title": f"Merge into {action.target_title}",
            "type": "merge-action",
            "review_state": "pending",
            "target_title": action.target_title,
            "target_path": target_rel,
            "target_note": f"[[Atomic/{action.target_path.stem}]]",
            "confidence": action.confidence,
            "source_note": action.source_note,
            "created": self._today(),
            "updated": self._today(),
        }
        body = f"""# Merge into {action.target_title}

## 追加内容
{action.append_summary}

## 来源摘录
> {action.source_excerpt}
"""
        write_markdown(path, metadata, body)
        return path

    def _load_v4_rules(self, vault: Path) -> str:
        base_rules = load_rules(self.config_dir, vault)
        root = vault / "AI Knowledge"
        parts = [base_rules]
        for name in ["purpose.md", "schema.md"]:
            path = root / name
            if path.exists():
                parts.append(f"\n# {name}\n{path.read_text()}")
        return "\n\n".join(parts)

    def _extract_v4_capture(self, raw_text: str, rules: str) -> tuple[QueryNote, list[WikiProposal]]:
        method = getattr(self.extractor, "extract_v4_capture", None)
        if callable(method):
            return method(raw_text, rules)
        pack, _ = self._extract_capture(raw_text, rules)
        query = QueryNote(
            title=pack.title,
            one_sentence=pack.one_sentence,
            summary=pack.structured_summary,
            key_takeaways=pack.reusable_points,
            follow_up_questions=pack.follow_up_questions,
            topics=pack.topics,
            tags=pack.tags[:3],
            source_excerpt=pack.source_excerpt,
        )
        return query, []

    def _next_v4_source_id(self, vault: Path) -> str:
        today = self._today()
        existing: list[int] = []
        for root in [".llm-wiki/inbox/sources", "raw/sources"]:
            for path in (vault / "AI Knowledge" / root).glob(f"{today}-*.md"):
                try:
                    existing.append(int(path.stem.rsplit("-", 1)[1]))
                except (IndexError, ValueError):
                    continue
        return f"{today}-{(max(existing) if existing else 0) + 1:03d}"

    def _write_v4_query(
        self,
        vault: Path,
        source_id: str,
        platform: str,
        model: str,
        query: QueryNote,
        proposal_count: int,
    ) -> Path:
        existing = {path.stem for path in (vault / "AI Knowledge" / ".llm-wiki" / "inbox" / "queries").glob("*.md")}
        existing.update(path.stem for path in (vault / "AI Knowledge" / "wiki" / "queries").glob("*.md"))
        slug = unique_slug(query.title, existing)
        path = vault / "AI Knowledge" / ".llm-wiki" / "inbox" / "queries" / f"{slug}.md"
        metadata = {
            "title": query.title,
            "type": "query-note",
            "source_platform": platform,
            "source_model": model,
            "source_note": f"[[.llm-wiki/inbox/sources/{source_id}]]",
            "created": self._today(),
            "updated": self._today(),
            "review_state": "pending",
            "tags": query.tags[:3],
            "topics": query.topics,
            "proposal_count": proposal_count,
        }
        write_markdown(path, metadata, self._v4_query_body(query))
        return path

    def _write_v4_action(
        self,
        vault: Path,
        source_id: str,
        index: int,
        platform: str,
        model: str,
        proposal: WikiProposal,
    ) -> Path:
        target_type = _proposal_target_type(proposal.type)
        folder = _target_folder(target_type)
        target_slug = unique_slug(proposal.target_title, set())
        path = vault / "AI Knowledge" / ".llm-wiki" / "inbox" / "actions" / f"{source_id}-{index:02d}-{target_slug}.md"
        metadata = {
            "title": f"{proposal.action} {target_type}: {proposal.target_title}",
            "type": "wiki-action",
            "source_platform": platform,
            "source_model": model,
            "source_note": f"[[.llm-wiki/inbox/sources/{source_id}]]",
            "created": self._today(),
            "updated": self._today(),
            "review_state": "pending",
            "target_type": target_type,
            "target_title": proposal.target_title,
            "target_path": f"AI Knowledge/wiki/{folder}/{target_slug}.md",
            "action": proposal.action,
            "confidence": proposal.confidence,
            "quality_warnings": _proposal_quality_warnings(proposal),
        }
        write_markdown(path, metadata, self._v4_action_body(proposal))
        return path

    def _write_v4_action_for_target(
        self,
        vault: Path,
        source_id: str,
        index: int,
        platform: str,
        model: str,
        proposal: WikiProposal,
        target_path: Path,
    ) -> Path:
        target_type = _proposal_target_type(proposal.type)
        path = vault / "AI Knowledge" / ".llm-wiki" / "inbox" / "actions" / f"{source_id}-{index:02d}-{target_path.stem}.md"
        metadata = {
            "title": f"{proposal.action} {target_type}: {proposal.target_title}",
            "type": "wiki-action",
            "source_platform": platform,
            "source_model": model,
            "source_note": f"[[.llm-wiki/inbox/sources/{source_id}]]",
            "created": self._today(),
            "updated": self._today(),
            "review_state": "pending",
            "target_type": target_type,
            "target_title": proposal.target_title,
            "target_path": _vault_relative(vault, target_path),
            "action": proposal.action,
            "confidence": proposal.confidence,
            "quality_warnings": _proposal_quality_warnings(proposal),
        }
        write_markdown(path, metadata, self._v4_action_body(proposal))
        return path

    def _commit_v4_query(self, query_path: Path, vault: Path, metadata: dict[str, Any]) -> Path | None:
        final_path = vault / "AI Knowledge" / "wiki" / "queries" / query_path.name
        if final_path.exists():
            query_path.unlink(missing_ok=True)
            return None
        source_id = _v4_source_id_from_link(metadata.get("source_note"))
        updates: dict[str, Any] = {"review_state": "approved", "updated": self._today()}
        if source_id:
            updates["source_note"] = f"[[wiki/sources/{source_id}]]"
            updates["raw_source"] = f"[[raw/sources/{source_id}]]"
        replace_frontmatter(query_path, updates)
        final_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(query_path), str(final_path))
        return final_path

    def _apply_v4_action(self, action_path: Path, vault: Path, metadata: dict[str, Any]) -> Path | None:
        action = str(metadata.get("action", "append"))
        target = vault / str(metadata.get("target_path", ""))
        if action == "append" and not target.exists():
            return None
        if action == "create" and target.exists():
            action_path.unlink(missing_ok=True)
            return None
        _, action_body = read_markdown(action_path)
        summary = _section_excerpt(action_body, "更新内容")
        definition = _section_excerpt(action_body, "核心定义") or summary
        scenarios = _section_excerpt(action_body, "适用场景")
        mechanism = _section_excerpt(action_body, "方法或机制")
        boundaries = _section_excerpt(action_body, "边界与误区")
        source_excerpt = _section_excerpt(action_body, "来源摘录").lstrip("> ").strip()
        source_id = _v4_source_id_from_link(metadata.get("source_note"))
        source_link = f"[[wiki/sources/{source_id}]]" if source_id else ""
        raw_link = f"[[raw/sources/{source_id}]]" if source_id else ""
        if action == "create":
            target.parent.mkdir(parents=True, exist_ok=True)
            target_meta = {
                "title": metadata.get("target_title", target.stem),
                "type": metadata.get("target_type", "concept"),
                "review_state": "approved",
                "created": self._today(),
                "updated": self._today(),
                "tags": [],
                "quality_warnings": list(metadata.get("quality_warnings", [])),
            }
            body = self._new_v4_target_body(
                str(metadata.get("target_title", target.stem)),
                definition,
                scenarios,
                mechanism,
                boundaries,
                source_link,
                raw_link,
            )
            write_markdown(target, target_meta, body)
        else:
            target_meta, target_body = read_markdown(target)
            item = f"{self._today()}: {summary} 来源：{source_link}；Raw：{raw_link}。摘录：{source_excerpt}"
            target_body = _append_list_item_to_section(target_body, "补充与更新", item)
            target_meta["updated"] = self._today()
            write_markdown(target, target_meta, target_body)
        action_path.unlink(missing_ok=True)
        return target

    def _new_v4_target_body(
        self,
        title: str,
        definition: str,
        scenarios: str,
        mechanism: str,
        boundaries: str,
        source_link: str,
        raw_link: str,
    ) -> str:
        return f"""# {title}

## 核心定义
{definition}

## 适用场景
{scenarios}

## 方法或机制
{mechanism}

## 边界与误区
{boundaries}

## 相关来源
- {source_link}
- {raw_link}

## 补充与更新
"""

    def _commit_v4_source(self, source_path: Path, vault: Path) -> None:
        if not source_path.exists():
            return
        source_id = source_path.stem
        final_raw = vault / "AI Knowledge" / "raw" / "sources" / source_path.name
        metadata, body = read_markdown(source_path)
        source_summary = vault / "AI Knowledge" / "wiki" / "sources" / source_path.name
        if not source_summary.exists():
            summary_meta = {
                "title": f"Source {source_id}",
                "type": "source-summary",
                "source_platform": metadata.get("source_platform", metadata.get("platform", "")),
                "source_model": metadata.get("source_model", metadata.get("model", "")),
                "created": metadata.get("created", self._today()),
                "updated": self._today(),
                "review_state": "approved",
                "raw_source": f"[[raw/sources/{source_id}]]",
            }
            summary_body = f"""# Source {source_id}

## 来源摘要
由 LLM-Wiki V4 自动生成的来源摘要页。

## 贡献的知识
- 见引用该来源的 query、concept、comparison 或 synthesis 页面。

## 链接到的页面
- 待后续链接。

## Raw Source
- [[raw/sources/{source_id}]]
"""
            write_markdown(source_summary, summary_meta, summary_body)
        if final_raw.exists():
            source_path.unlink(missing_ok=True)
        else:
            metadata["review_state"] = "approved"
            metadata["updated"] = self._today()
            write_markdown(source_path, metadata, body)
            final_raw.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(source_path), str(final_raw))
        self._write_v4_source_summary(vault, source_id)

    def _write_v4_source_summary(self, vault: Path, source_id: str) -> None:
        source_summary = vault / "AI Knowledge" / "wiki" / "sources" / f"{source_id}.md"
        raw_source = vault / "AI Knowledge" / "raw" / "sources" / f"{source_id}.md"
        summary_meta: dict[str, Any] = {
            "title": f"Source {source_id}",
            "type": "source-summary",
            "created": self._today(),
            "updated": self._today(),
            "review_state": "approved",
            "raw_source": f"[[raw/sources/{source_id}]]",
        }
        if raw_source.exists():
            raw_meta, _ = read_markdown(raw_source)
            summary_meta.update(
                {
                    "source_platform": raw_meta.get("source_platform", raw_meta.get("platform", "")),
                    "source_model": raw_meta.get("source_model", raw_meta.get("model", "")),
                    "created": raw_meta.get("created", summary_meta["created"]),
                }
            )
        links = self._v4_pages_for_source(vault, source_id)
        body = "\n".join(
            [
                f"# Source {source_id}",
                "",
                "## 来源摘要",
                "由 LLM-Wiki V5 自动维护的来源地图。",
                "",
                "## 贡献的知识",
                *_list_lines(links),
                "",
                "## 链接到的页面",
                *_list_lines(links),
                "",
                "## Raw Source",
                f"- [[raw/sources/{source_id}]]",
                "",
            ]
        )
        write_markdown(source_summary, summary_meta, body)

    def _v4_pages_for_source(self, vault: Path, source_id: str) -> list[str]:
        root = vault / "AI Knowledge" / "wiki"
        links: list[str] = []
        for rel in ["queries", "concepts", "comparisons", "synthesis", "entities"]:
            for path in sorted((root / rel).glob("*.md")):
                metadata, body = read_markdown(path)
                if source_id not in json.dumps(metadata, ensure_ascii=False) and source_id not in body:
                    continue
                title = str(metadata.get("title", path.stem))
                link_rel = path.relative_to(vault / "AI Knowledge").with_suffix("")
                links.append(f"[[{link_rel}|{title}]]")
        return links

    def rebuild_v4(self, *, vault: Path | None) -> None:
        vault_path = self._resolve_vault(vault)
        root = vault_path / "AI Knowledge"
        self.init_v4(vault=vault_path)
        for raw_source in sorted((root / "raw" / "sources").glob("*.md")):
            self._write_v4_source_summary(vault_path, raw_source.stem)
        lines = ["# Overview", "", "## 当前知识地图", "由 LLM-Wiki V5 根据已批准页面自动维护。", ""]
        query_links = self._v4_links(root / "wiki" / "queries")
        concept_links = self._v4_links(root / "wiki" / "concepts")
        comparison_links = self._v4_links(root / "wiki" / "comparisons")
        synthesis_links = self._v4_links(root / "wiki" / "synthesis")
        source_links = self._v4_links(root / "wiki" / "sources")
        lines.extend(_section_lines("最近整理", query_links[:10], empty="暂无已提交 query。"))
        lines.extend(_section_lines("核心主线", concept_links[:20], empty="暂无核心概念。"))
        lines.extend(_section_lines("对比与综合", (comparison_links + synthesis_links)[:20], empty="暂无对比或综合页面。"))
        lines.extend(_section_lines("最近更新来源", source_links[:10], empty="暂无来源摘要。"))
        lines.extend(["## 开放问题", "- 从 query notes 的后续问题中继续整理。", ""])
        (root / "wiki" / "overview.md").write_text("\n".join(lines).rstrip() + "\n")

        index_lines = ["# Index", ""]
        for heading, folder in [
            ("Queries", "queries"),
            ("Concepts", "concepts"),
            ("Comparisons", "comparisons"),
            ("Synthesis", "synthesis"),
            ("Entities", "entities"),
            ("Sources", "sources"),
        ]:
            index_lines.extend(_section_lines(heading, self._v4_links(root / "wiki" / folder), empty="暂无。"))
        (root / "wiki" / "index.md").write_text("\n".join(index_lines).rstrip() + "\n")
        self._write_base(vault_path)

    def _v4_links(self, folder: Path) -> list[str]:
        links: list[str] = []
        for path in sorted(folder.glob("*.md"), key=_updated_sort_key, reverse=True):
            metadata, _ = read_markdown(path)
            title = str(metadata.get("title", path.stem))
            rel = path.relative_to(folder.parents[1])
            links.append(f"- [[{rel.with_suffix('')}|{title}]]")
        return links

    def health_v4(self, *, vault: Path | None) -> dict[str, Any]:
        vault_path = self._resolve_vault(vault)
        root = vault_path / "AI Knowledge"
        unreadable = [
            _vault_relative(vault_path, path)
            for path in sorted((root / "wiki").glob("**/*.md"))
            if _is_unreadable_slug(path.stem)
        ]
        empty_sections: list[str] = []
        source_without_backlinks: list[str] = []
        missing_sources: list[str] = []
        for path in sorted((root / "wiki").glob("**/*.md")):
            metadata, body = read_markdown(path)
            page_type = str(metadata.get("type", ""))
            if page_type in {"concept", "comparison", "synthesis", "entity"}:
                for heading in ["核心定义", "适用场景", "方法或机制", "边界与误区"]:
                    if not _section_excerpt(body, heading).strip():
                        empty_sections.append(f"{_vault_relative(vault_path, path)}#{heading}")
                if "raw/sources/" not in body and "wiki/sources/" not in body:
                    missing_sources.append(_vault_relative(vault_path, path))
            if page_type == "source-summary":
                links = self._v4_pages_for_source(vault_path, path.stem)
                if not links:
                    source_without_backlinks.append(_vault_relative(vault_path, path))
        return {
            "unreadable_slugs": unreadable,
            "empty_sections": empty_sections,
            "missing_sources": missing_sources,
            "source_without_backlinks": source_without_backlinks,
        }

    def rebuild_slugs_v4(self, *, vault: Path | None, dry_run: bool = True, apply: bool = False) -> dict[str, Any]:
        vault_path = self._resolve_vault(vault)
        root = vault_path / "AI Knowledge"
        renames: list[dict[str, str]] = []
        for path in sorted((root / "wiki").glob("**/*.md")):
            if not _is_unreadable_slug(path.stem):
                continue
            metadata, _ = read_markdown(path)
            title = str(metadata.get("title", path.stem))
            target = path.with_name(f"{_readable_filename_from_title(title)}.md")
            target = _unique_path(target)
            renames.append({"from": str(path), "to": str(target)})
        if dry_run or not apply:
            return {"dry_run": True, "renames": renames}
        for item in renames:
            source = Path(item["from"])
            target = Path(item["to"])
            source.rename(target)
            self._rewrite_v4_links_after_rename(vault_path, source, target)
        self.rebuild_v4(vault=vault_path)
        return {"dry_run": False, "renames": renames}

    def _rewrite_v4_links_after_rename(self, vault: Path, source: Path, target: Path) -> None:
        old_rel = source.relative_to(vault / "AI Knowledge").with_suffix("")
        new_rel = target.relative_to(vault / "AI Knowledge").with_suffix("")
        for path in sorted((vault / "AI Knowledge").glob("**/*.md")):
            text = path.read_text()
            updated = text.replace(str(old_rel), str(new_rel))
            if updated != text:
                path.write_text(updated)

    def _append_v4_log(self, vault: Path, count: int) -> None:
        path = vault / "AI Knowledge" / "wiki" / "log.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            path.write_text("# Log\n")
        with path.open("a") as handle:
            handle.write(f"- {self._now_minutes()} | v4 commit | {count} item(s)\n")

    def _v4_query_body(self, query: QueryNote) -> str:
        return "\n".join(
            [
                f"# {query.title}",
                "",
                "## 一句话结论",
                query.one_sentence,
                "",
                "## 整理摘要",
                *_list_lines(query.summary),
                "",
                "## 可复用要点",
                *_list_lines(query.key_takeaways),
                "",
                "## 产生的更新建议",
                "待 review/commit 时处理。",
                "",
                "## 后续问题",
                *_list_lines(query.follow_up_questions),
                "",
                "## 来源",
                f"> {query.source_excerpt[:150]}",
                "",
            ]
        )

    def _v4_action_body(self, proposal: WikiProposal) -> str:
        return "\n".join(
            [
                f"# {proposal.action.capitalize()} {proposal.target_title}",
                "",
                "## 更新内容",
                proposal.summary,
                "",
                "## 核心定义",
                proposal.definition or proposal.summary,
                "",
                "## 适用场景",
                proposal.scenarios,
                "",
                "## 方法或机制",
                proposal.mechanism,
                "",
                "## 边界与误区",
                proposal.boundaries,
                "",
                "## 选择理由",
                proposal.rationale or "由 V4 ingest 根据目标页面和内容相似度生成。",
                "",
                "## 来源摘录",
                f"> {proposal.source_excerpt[:150]}",
                "",
            ]
        )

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

    def _commit_pack(self, pack_path: Path, vault: Path, metadata: dict[str, Any]) -> Path | None:
        final_path = vault / "AI Knowledge" / "Packs" / pack_path.name
        if final_path.exists():
            pack_path.unlink(missing_ok=True)
            return None
        source_link = metadata.get("source_note")
        source_id = _source_id_from_link(source_link)
        updates: dict[str, Any] = {"review_state": "approved", "updated": self._today()}
        if source_id:
            updates["source_note"] = f"[[Sources/{source_id}]]"
        replace_frontmatter(pack_path, updates)
        final_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(pack_path), str(final_path))
        return final_path

    def _apply_merge_action(self, action_path: Path, vault: Path, metadata: dict[str, Any]) -> Path | None:
        target = vault / str(metadata.get("target_path", ""))
        if not target.exists():
            return None
        _, body = read_markdown(action_path)
        append_summary = _section_excerpt(body, "追加内容")
        source_excerpt = _section_excerpt(body, "来源摘录").lstrip("> ").strip()
        source_link = str(metadata.get("source_note", ""))
        final_source_link = source_link
        source_id = _source_id_from_link(source_link)
        if source_id:
            final_source_link = f"[[Sources/{source_id}]]"
        target_meta, target_body = read_markdown(target)
        item = f"{append_summary} 来源：{final_source_link}。摘录：{source_excerpt}"
        target_body = _append_list_item_to_section(target_body, "补充与更新", item)
        write_markdown(target, target_meta, target_body)
        action_path.unlink(missing_ok=True)
        return target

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
        pack_topic_map: dict[str, list[Path]] = {}
        for path in sorted((vault / "AI Knowledge" / "Packs").glob("*.md")):
            metadata, _ = read_markdown(path)
            for topic in metadata.get("topics", []):
                pack_topic_map.setdefault(str(topic), []).append(path)
        for path in sorted((vault / "AI Knowledge" / "Atomic").glob("*.md")):
            metadata, _ = read_markdown(path)
            for related in metadata.get("related", []):
                topic = _topic_from_link(str(related))
                if topic:
                    topic_map.setdefault(topic, []).append(path)
        topics_dir = vault / "AI Knowledge" / "Topics"
        topics_dir.mkdir(parents=True, exist_ok=True)
        for topic in sorted(set(topic_map) | set(pack_topic_map)):
            note_paths = topic_map.get(topic, [])
            body = [
                f"# {topic}",
                "",
                "## 概述",
                "由 LLM-Wiki 根据已批准原子卡片自动维护。",
                "",
                "## 推荐阅读顺序",
            ]
            body.extend(f"- [[../Packs/{path.stem}]]" for path in pack_topic_map.get(topic, []))
            body.extend(f"- [[../Atomic/{path.stem}]]" for path in note_paths)
            body.extend(
                [
                    "",
                    "## 相关整理包",
                ]
            )
            body.extend(f"- [[../Packs/{path.stem}]]" for path in pack_topic_map.get(topic, []))
            body.extend(
                [
                    "",
                    "## 关键原子笔记",
                ]
            )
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
                    "name": "Pending Actions",
                    "filters": {"and": ['type == "wiki-action"', 'review_state == "pending"']},
                    "order": ["file.name", "action", "confidence", "updated"],
                },
                {
                    "type": "table",
                    "name": "Quality Warnings",
                    "filters": {"and": ['quality_warnings != null']},
                    "order": ["file.name", "quality_warnings", "review_state", "updated"],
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


def _list_lines(items: list[str]) -> list[str]:
    return [f"- {item}" for item in items] or ["- "]


def _section_lines(heading: str, items: list[str], *, empty: str) -> list[str]:
    lines = [f"## {heading}"]
    lines.extend(items if items else [empty])
    lines.append("")
    return lines


def _proposal_quality_warnings(proposal: WikiProposal) -> list[str]:
    warnings: list[str] = []
    text = "\n".join(
        [
            proposal.summary,
            proposal.definition,
            proposal.scenarios,
            proposal.mechanism,
            proposal.boundaries,
        ]
    ).lower()
    if "create a new" in text or "create new" in text or "创建一个" in text:
        warnings.append("meta-instruction")
    if proposal.action == "create":
        required = {
            "definition": proposal.definition or proposal.summary,
            "scenarios": proposal.scenarios,
            "mechanism": proposal.mechanism,
            "boundaries": proposal.boundaries,
        }
        for name, value in required.items():
            if not str(value).strip():
                warnings.append(f"empty-{name}")
    if len((proposal.definition or proposal.summary).strip()) < 12:
        warnings.append("too-short")
    if proposal.confidence == "low":
        warnings.append("low-confidence")
    return warnings


def _has_high_risk_warning(warnings: list[str]) -> bool:
    return any(item in {"meta-instruction", "too-short"} or item.startswith("empty-") for item in warnings)


def _is_unreadable_slug(stem: str) -> bool:
    return bool(re.search(r"(?:^|-)u[0-9a-f]{4}(?:-|$)", stem))


def _readable_filename_from_title(title: str) -> str:
    cleaned = re.sub(r"[\s/_-]+", "-", title.strip())
    cleaned = re.sub(r"[^a-zA-Z0-9\u4e00-\u9fff-]+", "", cleaned)
    cleaned = re.sub(r"-+", "-", cleaned).strip("-")
    return cleaned or "note"


def _unique_path(path: Path) -> Path:
    if not path.exists():
        return path
    base = path.with_suffix("")
    suffix = path.suffix
    index = 2
    while True:
        candidate = Path(f"{base}-{index}{suffix}")
        if not candidate.exists():
            return candidate
        index += 1


def _updated_sort_key(path: Path) -> tuple[str, str]:
    metadata, _ = read_markdown(path)
    return str(metadata.get("updated", "")), path.name


def _write_text_if_missing(path: Path, text: str) -> None:
    if path.exists():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def _copy_file_if_missing(source: Path, target: Path) -> None:
    if target.exists():
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)


def _default_purpose() -> str:
    return """# Purpose

这个 wiki 用来沉淀大模型对话中值得长期复用的知识、方法、比较和综合判断。

## 关键问题
- 哪些 LLM/Agent 知识值得长期保存？
- 哪些对话输出可以转化为稳定概念或个人判断？
- 哪些短更新应该合并进既有页面，而不是制造新碎片？

## 范围
- 大模型、Agent、Prompt、知识管理、工具设计相关内容。
- 用户主动选择并导入的高价值对话或文件。

## 不收录
- 临时闲聊。
- 没有复用价值的普通回答。
- 无法追溯来源的断言。
"""


def _default_schema() -> str:
    return """# Schema

V4 使用 Karpathy-style project wiki 结构。

## 页面类型
- `raw/sources/`: 完整原始来源，不可变。
- `wiki/queries/`: 一次对话或文件导入的整理结果。
- `wiki/concepts/`: 稳定概念、方法和技术。
- `wiki/comparisons/`: 并列对比。
- `wiki/synthesis/`: 跨来源综合判断。
- `wiki/entities/`: 人物、组织、产品、模型和工具。
- `wiki/sources/`: 来源摘要，链接 raw source。

## 编译规则
- 长输入默认生成 query 和更新建议。
- 短输入默认优先合并到既有页面。
- 没有高置信目标时才创建候选页面。
- 每页 tags 最多 3 个。
- 所有正式内容必须链接来源。
- 不静默重写旧正文；更新默认追加到 `## 补充与更新`。
"""


def _vault_relative(vault: Path, path: Path) -> str:
    try:
        return str(path.relative_to(vault))
    except ValueError:
        return str(path)


def _topic_from_link(link: str) -> str | None:
    if "[[Topics/" not in link:
        return None
    return link.split("[[Topics/", 1)[1].split("]]", 1)[0]


def _proposal_target_type(proposal_type: str) -> str:
    prefix = proposal_type.split("_", 1)[0].strip().lower()
    if prefix in {"concept", "comparison", "synthesis", "entity"}:
        return prefix
    return "concept"


def _target_folder(target_type: str) -> str:
    return {
        "concept": "concepts",
        "comparison": "comparisons",
        "synthesis": "synthesis",
        "entity": "entities",
    }.get(target_type, "concepts")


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


def _v4_source_path_from_link(vault: Path, link: object) -> Path | None:
    source_id = _v4_source_id_from_link(link)
    if source_id is None:
        return None
    if isinstance(link, str) and "[[.llm-wiki/inbox/sources/" in link:
        return vault / "AI Knowledge" / ".llm-wiki" / "inbox" / "sources" / f"{source_id}.md"
    return vault / "AI Knowledge" / "raw" / "sources" / f"{source_id}.md"


def _v4_source_id_from_link(link: object) -> str | None:
    if not isinstance(link, str):
        return None
    for prefix in ("[[.llm-wiki/inbox/sources/", "[[raw/sources/", "[[wiki/sources/"):
        if prefix in link:
            return link.split(prefix, 1)[1].split("]]", 1)[0]
    return None


def _safe_store_name(vault: Path) -> str:
    return "".join(char if char.isalnum() else "-" for char in str(vault.resolve())).strip("-")
