from __future__ import annotations

from pathlib import Path

from llm_wiki.config import AppConfig, LlmConfig
from llm_wiki.models import CommitResult, ExtractedNote, IngestResult, PendingNote, QueryNote, V4IngestResult, WikiProposal
from llm_wiki.shell import LlmWikiShell, _move_menu_selection, _update_numeric_menu_selection


class FakeWikiApp:
    def __init__(self, vault: Path) -> None:
        self.config = AppConfig(
            llm=LlmConfig(api_key="test", model="deepseek-v4-flash", base_url="https://api.deepseek.com/v1"),
            vaults=[vault],
            default_vault=vault,
        )
        self.ingested_texts: list[str] = []
        self.v4_ingested_texts: list[str] = []
        self.v4_short_texts: list[str] = []
        self.commits: list[dict[str, object]] = []
        self.v4_commits: list[dict[str, object]] = []
        self.session_paths: list[Path] = []
        self.v4_session_paths: list[Path] = []
        self.old_path = vault / "AI Knowledge" / "_Inbox" / "Atomic" / "old.md"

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
        self.ingested_texts.append(raw_text)
        path = vault / "AI Knowledge" / "_Inbox" / "Atomic" / f"session-{len(self.ingested_texts)}.md"
        self.session_paths.append(path)
        return IngestResult(
            written=True,
            notes=[
                ExtractedNote(
                    title=f"Session Note {len(self.ingested_texts)}",
                    core_conclusion=f"Conclusion {len(self.ingested_texts)}",
                    scenarios="Daily capture.",
                    mechanism="Interactive shell ingest.",
                    caveats="Review before commit.",
                    related_topics=["LLM Wiki"],
                    source_excerpt="source",
                    tags=["ai/llm"],
                    confidence="high",
                )
            ],
            source_path=vault / "AI Knowledge" / "_Inbox" / "Sources" / f"source-{len(self.ingested_texts)}.md",
            note_paths=[path],
            pack_paths=[path] if capture_pack else [],
        )

    def ingest_v4(
        self,
        *,
        vault: Path | None,
        raw_text: str,
        platform: str,
        model: str,
        dry_run: bool = False,
    ) -> V4IngestResult:
        self.v4_ingested_texts.append(raw_text)
        path = vault / "AI Knowledge" / ".llm-wiki" / "inbox" / "queries" / f"v4-{len(self.v4_ingested_texts)}.md"
        action = vault / "AI Knowledge" / ".llm-wiki" / "inbox" / "actions" / f"v4-action-{len(self.v4_ingested_texts)}.md"
        self.v4_session_paths.extend([path, action])
        return V4IngestResult(
            written=True,
            query=QueryNote(
                title=f"V4 Query {len(self.v4_ingested_texts)}",
                one_sentence="V4 query summary.",
                summary=["summary"],
                key_takeaways=["takeaway"],
                follow_up_questions=[],
                topics=[],
                tags=["ai/llm"],
                source_excerpt="source",
            ),
            proposals=[
                WikiProposal(
                    type="concept_update",
                    target_title="V4 Concept",
                    action="append",
                    confidence="high",
                    summary="V4 action summary.",
                    source_excerpt="source",
                )
            ],
            source_path=vault / "AI Knowledge" / ".llm-wiki" / "inbox" / "sources" / "source.md",
            query_paths=[path],
            action_paths=[action],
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
        self.v4_short_texts.append(raw_text)
        action = vault / "AI Knowledge" / ".llm-wiki" / "inbox" / "actions" / f"v4-short-{len(self.v4_short_texts)}.md"
        self.v4_session_paths.append(action)
        return V4IngestResult(
            written=True,
            proposals=[
                WikiProposal(
                    type="concept_update",
                    target_title="V4 Concept",
                    action="append",
                    confidence="high",
                    summary="Short action summary.",
                    source_excerpt="source",
                )
            ],
            source_path=vault / "AI Knowledge" / ".llm-wiki" / "inbox" / "sources" / "short-source.md",
            action_paths=[action],
        )

    def review(self, *, vault: Path | None) -> list[PendingNote]:
        pending = [
            PendingNote(
                id=1,
                path=self.old_path,
                title="Old Pending",
                summary="Should not be committed by session commit.",
                tags=["old"],
                related=[],
                merge_candidates=[],
            )
        ]
        for index, path in enumerate(self.session_paths, start=2):
            pending.append(
                PendingNote(
                    id=index,
                    path=path,
                    title=path.stem,
                    summary="Session summary",
                    tags=["ai/llm"],
                    related=[],
                    merge_candidates=[],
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
        self.commits.append({"ids": ids, "all_notes": all_notes})
        final_paths = [vault / "AI Knowledge" / "Atomic" / path.name for path in self.session_paths]
        return CommitResult(committed=len(ids or []), note_paths=final_paths)

    def review_v4(self, *, vault: Path | None) -> list[PendingNote]:
        return [
            PendingNote(
                id=index,
                path=path,
                title=path.stem,
                summary="V4 summary",
                kind="query-note" if "action" not in path.name and "short" not in path.name else "wiki-action",
                tags=[],
                related=[],
            )
            for index, path in enumerate(self.v4_session_paths, start=1)
        ]

    def commit_v4(
        self,
        *,
        vault: Path | None,
        ids: list[int] | None = None,
        all_notes: bool = False,
    ) -> CommitResult:
        self.v4_commits.append({"ids": ids, "all_notes": all_notes})
        return CommitResult(committed=len(ids or []), note_paths=self.v4_session_paths)


def test_shell_commit_defaults_to_current_session_notes(tmp_path: Path, capsys) -> None:
    vault = tmp_path / "Vault"
    vault.mkdir()
    app = FakeWikiApp(vault)
    inputs = iter(["", "ingest", "first fragment", "/done", "ingest", "second fragment", "/done", "commit", "y", "exit"])
    shell = LlmWikiShell(wiki_app=app, input_func=lambda _prompt="": next(inputs))

    shell.run()

    assert app.ingested_texts == ["first fragment", "second fragment"]
    assert app.commits == [{"ids": [2, 3], "all_notes": False}]
    assert shell.session_note_paths == []
    output = capsys.readouterr().out
    assert "LLM-Wiki V5" in output
    assert "确认提交本次 2 条 notes" in output


def test_shell_cancelled_ingest_does_not_write(tmp_path: Path) -> None:
    vault = tmp_path / "Vault"
    vault.mkdir()
    app = FakeWikiApp(vault)
    inputs = iter(["", "ingest", "draft fragment", "/cancel", "exit"])
    shell = LlmWikiShell(wiki_app=app, input_func=lambda _prompt="": next(inputs))

    shell.run()

    assert app.ingested_texts == []
    assert app.commits == []


def test_shell_accepts_bare_short_aliases(tmp_path: Path) -> None:
    vault = tmp_path / "Vault"
    vault.mkdir()
    app = FakeWikiApp(vault)
    inputs = iter(["", "ingest", "fragment", "/done", "r", "c", "y", "q"])
    shell = LlmWikiShell(wiki_app=app, input_func=lambda _prompt="": next(inputs))

    shell.run()

    assert app.commits == [{"ids": [2], "all_notes": False}]


def test_shell_file_command_ingests_file_as_capture_pack(tmp_path: Path) -> None:
    vault = tmp_path / "Vault"
    vault.mkdir()
    source_file = tmp_path / "chat.md"
    source_file.write_text("| col | val |\n| --- | --- |\n| a | b |\n")
    app = FakeWikiApp(vault)
    inputs = iter(["", f"/file {source_file}", "exit"])
    shell = LlmWikiShell(wiki_app=app, input_func=lambda _prompt="": next(inputs))

    shell.run()

    assert app.ingested_texts == [source_file.read_text()]
    assert shell.session_note_paths


def test_shell_edit_command_reads_saved_temp_file(tmp_path: Path) -> None:
    vault = tmp_path / "Vault"
    vault.mkdir()
    app = FakeWikiApp(vault)
    inputs = iter(["", "/edit", "exit"])

    def fake_editor(path: Path) -> bool:
        path.write_text("# ChatGPT 对话\n\n| 问题 | 回答 |\n| --- | --- |\n| A | B |\n")
        return True

    shell = LlmWikiShell(
        wiki_app=app,
        input_func=lambda _prompt="": next(inputs),
        editor_func=fake_editor,
        temp_dir=tmp_path,
    )

    shell.run()

    assert app.ingested_texts == ["# ChatGPT 对话\n\n| 问题 | 回答 |\n| --- | --- |\n| A | B |\n"]


def test_shell_v4_vault_routes_file_short_and_commit_to_v4(tmp_path: Path) -> None:
    vault = tmp_path / "Vault"
    (vault / "AI Knowledge" / "wiki").mkdir(parents=True)
    (vault / "AI Knowledge" / "schema.md").write_text("# Schema\n")
    source_file = tmp_path / "chat.md"
    source_file.write_text("# Chat\n\nV4 content")
    app = FakeWikiApp(vault)
    inputs = iter(["", f"/file {source_file}", "/i", "short update", "/done", "c", "y", "q"])
    shell = LlmWikiShell(wiki_app=app, input_func=lambda _prompt="": next(inputs))

    shell.run()

    assert app.v4_ingested_texts == [source_file.read_text()]
    assert app.v4_short_texts == ["short update"]
    assert app.ingested_texts == []
    assert app.v4_commits == [{"ids": [1, 2, 3], "all_notes": False}]


def test_shell_vault_options_merge_configured_and_discovered_vaults(tmp_path: Path, monkeypatch) -> None:
    configured = tmp_path / "Configured Vault"
    discovered = tmp_path / "Discovered Vault"
    configured.mkdir()
    (discovered / ".obsidian").mkdir(parents=True)
    app = FakeWikiApp(configured)
    monkeypatch.setattr("llm_wiki.shell.discover_all_vaults", lambda max_depth=4: [discovered.resolve()])

    shell = LlmWikiShell(wiki_app=app)

    assert shell._vault_options() == [configured.resolve(), discovered.resolve()]


def test_shell_can_select_vault_with_injected_arrow_selector(tmp_path: Path, monkeypatch) -> None:
    first = tmp_path / "First Vault"
    second = tmp_path / "Second Vault"
    first.mkdir()
    second.mkdir()
    app = FakeWikiApp(first)
    app.config = AppConfig(
        llm=app.config.llm,
        vaults=[first, second],
        default_vault=first,
    )
    monkeypatch.setattr("llm_wiki.shell.discover_all_vaults", lambda max_depth=4: [])
    selected: list[tuple[list[Path], int | None]] = []

    def selector(vaults: list[Path], default_index: int | None) -> int | None:
        selected.append((vaults, default_index))
        return 2

    shell = LlmWikiShell(wiki_app=app, vault_selector=selector)

    assert shell._select_vault() is True
    assert shell.current_vault == second.resolve()
    assert selected == [([first.resolve(), second.resolve()], 1)]


def test_move_menu_selection_wraps_for_arrow_keys() -> None:
    assert _move_menu_selection(0, "down", 3) == 1
    assert _move_menu_selection(2, "down", 3) == 0
    assert _move_menu_selection(0, "up", 3) == 2
    assert _move_menu_selection(1, "enter", 3) == 1


def test_numeric_menu_selection_accepts_number_keys_and_multi_digit_indexes() -> None:
    assert _update_numeric_menu_selection(0, "", "1", 12) == (0, "1")
    assert _update_numeric_menu_selection(0, "1", "0", 12) == (9, "10")
    assert _update_numeric_menu_selection(0, "1", "3", 12) == (2, "3")
    assert _update_numeric_menu_selection(0, "", "x", 12) == (0, "")
