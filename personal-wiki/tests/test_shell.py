from __future__ import annotations

from pathlib import Path

from llm_wiki.config import AppConfig, LlmConfig
from llm_wiki.models import CommitResult, ExtractedNote, IngestResult, PendingNote
from llm_wiki.shell import LlmWikiShell


class FakeWikiApp:
    def __init__(self, vault: Path) -> None:
        self.config = AppConfig(
            llm=LlmConfig(api_key="test", model="deepseek-v4-flash", base_url="https://api.deepseek.com/v1"),
            vaults=[vault],
            default_vault=vault,
        )
        self.ingested_texts: list[str] = []
        self.commits: list[dict[str, object]] = []
        self.session_paths: list[Path] = []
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
