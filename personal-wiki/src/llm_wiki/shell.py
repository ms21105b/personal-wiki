from __future__ import annotations

import os
import subprocess
import sys
import termios
import tempfile
import tty
from pathlib import Path
from typing import Callable, Iterable

from rich.console import Console
from rich.table import Table

from llm_wiki.doctor import REQUIRED_DEPENDENCIES, OPTIONAL_DEPENDENCIES, run_doctor
from llm_wiki.models import PendingNote
from llm_wiki.vaults import discover_all_vaults
from llm_wiki.workflow import LlmWikiApp


InputFunc = Callable[[str], str]
EditorFunc = Callable[[Path], bool]
VaultSelectorFunc = Callable[[list[Path], int | None], int | None]


class LlmWikiShell:
    def __init__(
        self,
        *,
        wiki_app: LlmWikiApp | None = None,
        input_func: InputFunc | None = None,
        editor_func: EditorFunc | None = None,
        vault_selector: VaultSelectorFunc | None = None,
        temp_dir: Path | None = None,
        console: Console | None = None,
    ) -> None:
        self.wiki_app = wiki_app or LlmWikiApp()
        self.input_func = input_func or input
        self.editor_func = editor_func or _open_editor
        self.vault_selector = vault_selector
        self.temp_dir = temp_dir
        self.console = console or Console()
        self.current_vault: Path | None = None
        self.session_pack_paths: list[Path] = []
        self.session_note_paths: list[Path] = []
        self.session_merge_action_paths: list[Path] = []
        self.session_v4_query_paths: list[Path] = []
        self.session_v4_action_paths: list[Path] = []
        self.session_source_paths: list[Path] = []

    def run(self) -> None:
        self.console.print("LLM-Wiki V5")
        if not self._select_vault():
            return

        while True:
            try:
                command = self.input_func(self._prompt()).strip()
            except (EOFError, StopIteration):
                self.console.print()
                return
            if not command:
                continue
            if command in {"exit", "quit", "/q", "q"}:
                return
            self._run_command(command)

    def _run_command(self, command: str) -> None:
        if command.startswith("/file "):
            self._file_ingest(command.split(" ", 1)[1].strip())
        elif command in {"help", "/help"}:
            self._print_help()
        elif command == "vault":
            self._select_vault(force=True)
        elif command in {"ingest", "/i"}:
            self._ingest(capture_pack=False, merge_short=command == "/i")
        elif command == "/edit":
            self._edit_ingest()
        elif command in {"review", "/r", "r"}:
            self._review(session_only=True)
        elif command in {"review all", "/ra"}:
            self._review(session_only=False)
        elif command in {"commit", "/c", "c"}:
            self._commit_session()
        elif command in {"commit all", "/ca"}:
            self._commit_all()
        elif command == "doctor":
            self._doctor()
        else:
            self.console.print(f"Unknown command: {command}", style="red")
            self.console.print("Type `help` to see available commands.")

    def _prompt(self) -> str:
        name = self.current_vault.name if self.current_vault else "no-vault"
        return f"llm-wiki[{name}]> "

    def _select_vault(self, *, force: bool = False) -> bool:
        if self.current_vault is not None and not force:
            return True
        if force and self.current_vault is not None and self.session_note_paths:
            if not self._confirm("切换 Vault 会清空当前会话记录，继续？", default=True):
                return False
            self.session_pack_paths.clear()
            self.session_note_paths.clear()
            self.session_merge_action_paths.clear()
            self.session_v4_query_paths.clear()
            self.session_v4_action_paths.clear()
            self.session_source_paths.clear()

        vaults = self._vault_options()
        if not vaults:
            self.console.print("No Obsidian vaults found. Run `llm-wiki config --vault PATH` first.", style="red")
            return False

        default = self.wiki_app.config.default_vault
        default_index = _default_index(vaults, default)
        self.console.print("请选择知识库：")
        selected_index = self._choose_vault_index(vaults, default_index)
        if selected_index is None:
            return False
        self.current_vault = vaults[selected_index - 1]
        self.console.print(f"当前库：{self.current_vault}")
        return True

    def _vault_options(self) -> list[Path]:
        options: list[Path] = []
        if self.wiki_app.config.default_vault is not None:
            options.append(self.wiki_app.config.default_vault)
        options.extend(self.wiki_app.config.vaults)
        options.extend(discover_all_vaults(max_depth=4))
        return _dedupe_paths(options)

    def _choose_vault_index(self, vaults: list[Path], default_index: int | None) -> int | None:
        if self.vault_selector is not None:
            selected = self.vault_selector(vaults, default_index)
            if selected is not None and 1 <= selected <= len(vaults):
                return selected
            return None
        if _can_use_arrow_selector(self.input_func):
            selected = self._choose_vault_with_arrows(vaults, default_index)
            if selected is not None:
                return selected
        return self._choose_vault_with_prompt(vaults, default_index)

    def _choose_vault_with_prompt(self, vaults: list[Path], default_index: int | None) -> int | None:
        for index, vault in enumerate(vaults, start=1):
            suffix = " (default)" if index == default_index else ""
            self.console.print(f"{index}. {vault.name}{suffix}")

        while True:
            try:
                answer = self.input_func("> ").strip()
            except (EOFError, StopIteration):
                return None
            if not answer and default_index is not None:
                return default_index
            if answer.isdigit() and 1 <= int(answer) <= len(vaults):
                return int(answer)
            candidate = Path(answer).expanduser() if answer else None
            if candidate and candidate.exists() and candidate.is_dir():
                normalized = candidate.resolve()
                if normalized not in vaults:
                    vaults.append(normalized)
                return vaults.index(normalized) + 1
            self.console.print("Please choose a listed number or enter an existing Vault path.", style="red")

    def _choose_vault_with_arrows(self, vaults: list[Path], default_index: int | None) -> int | None:
        selected = (default_index or 1) - 1
        self.console.print("使用 ↑/↓ 选择 Vault，或输入数字编号；Enter 确认，q 取消。")
        rendered_lines = 0
        numeric_buffer = ""

        def render() -> None:
            nonlocal rendered_lines
            if rendered_lines:
                self.console.print(f"\x1b[{rendered_lines}F\x1b[J", end="")
            for index, vault in enumerate(vaults):
                marker = "›" if index == selected else " "
                suffix = " (default)" if default_index == index + 1 else ""
                self.console.print(f"{marker} {index + 1}. {vault.name}{suffix}  [dim]{vault}[/dim]")
            rendered_lines = len(vaults)

        try:
            with _raw_terminal_mode(sys.stdin):
                render()
                while True:
                    key = _read_menu_key(sys.stdin)
                    if key in {"q", "cancel"}:
                        self.console.print()
                        return None
                    if key == "enter":
                        self.console.print()
                        return selected + 1
                    if key.isdigit():
                        selected, numeric_buffer = _update_numeric_menu_selection(
                            selected,
                            numeric_buffer,
                            key,
                            len(vaults),
                        )
                        render()
                        continue
                    numeric_buffer = ""
                    new_selected = _move_menu_selection(selected, key, len(vaults))
                    if new_selected != selected:
                        selected = new_selected
                        render()
        except (OSError, termios.error):
            return None

    def _ingest(self, *, capture_pack: bool = False, merge_short: bool = False) -> None:
        if not self._select_vault():
            return
        self.console.print("粘贴内容，输入 `/done` 结束，输入 `/cancel` 放弃。")
        raw_text = self._read_paste()
        if raw_text is None:
            self.console.print("已取消本次 ingest。")
            return
        if not raw_text.strip():
            self.console.print("输入为空，未写入。")
            return
        self._ingest_raw(raw_text, capture_pack=capture_pack, merge_short=merge_short)

    def _ingest_raw(self, raw_text: str, *, capture_pack: bool, merge_short: bool = False) -> None:
        try:
            if self._is_v4_vault() and merge_short:
                result = self.wiki_app.ingest_v4_short(
                    vault=self.current_vault,
                    raw_text=raw_text,
                    platform=self._default_platform(),
                    model=self.wiki_app.config.llm.model or "unknown",
                )
            elif self._is_v4_vault() and capture_pack:
                result = self.wiki_app.ingest_v4(
                    vault=self.current_vault,
                    raw_text=raw_text,
                    platform=self._default_platform(),
                    model=self.wiki_app.config.llm.model or "unknown",
                )
            else:
                result = self.wiki_app.ingest(
                    vault=self.current_vault,
                    raw_text=raw_text,
                    platform=self._default_platform(),
                    model=self.wiki_app.config.llm.model or "unknown",
                    capture_pack=capture_pack,
                    merge_short=merge_short,
                )
        except Exception as exc:
            backup = Path("/tmp/llm-wiki-backup.txt")
            backup.write_text(raw_text)
            self.console.print(f"{exc}\nSaved input backup to {backup}", style="red")
            return

        if result.source_path is not None:
            self.session_source_paths.append(result.source_path)
        if hasattr(result, "query_paths"):
            self.session_v4_query_paths.extend(result.query_paths)
            self.session_v4_action_paths.extend(result.action_paths)
            if result.query is not None:
                self.console.print(f"- Query: {result.query.title}: {result.query.one_sentence}")
            for proposal in result.proposals:
                self.console.print(f"- {proposal.action} {proposal.target_title}: {proposal.summary}")
            total = len(result.query_paths) + len(result.action_paths)
            self.console.print(f"已生成 {total} 条 pending items。")
            return
        self.session_pack_paths.extend(result.pack_paths)
        self.session_note_paths.extend(result.note_paths)
        self.session_merge_action_paths.extend(result.merge_action_paths)
        for pack in result.packs:
            self.console.print(f"- Pack: {pack.title}: {pack.one_sentence}")
        for note in result.notes:
            self.console.print(f"- {note.title}: {note.core_conclusion}")
        total = len(result.pack_paths) + len(result.note_paths) + len(result.merge_action_paths)
        self.console.print(f"已生成 {total} 条 pending items。")

    def _file_ingest(self, value: str) -> None:
        if not self._select_vault():
            return
        path = Path(value).expanduser()
        if not path.exists() or not path.is_file():
            self.console.print(f"File does not exist: {path}", style="red")
            return
        self._ingest_raw(path.read_text(), capture_pack=True)

    def _edit_ingest(self) -> None:
        if not self._select_vault():
            return
        temp_path = self._new_temp_markdown_path()
        self.console.print(f"打开临时 Markdown 文件：{temp_path}")
        self.console.print("请在编辑器中粘贴内容，保存并关闭窗口后，llm-wiki 会继续整理。")
        if not self.editor_func(temp_path):
            self.console.print("编辑已取消，未写入。")
            return
        raw_text = temp_path.read_text() if temp_path.exists() else ""
        if not raw_text.strip():
            self.console.print("临时文件为空，未写入。")
            return
        self._ingest_raw(raw_text, capture_pack=True)

    def _new_temp_markdown_path(self) -> Path:
        directory = self.temp_dir or Path(tempfile.gettempdir())
        directory.mkdir(parents=True, exist_ok=True)
        handle = tempfile.NamedTemporaryFile(prefix="llm-wiki-edit-", suffix=".md", dir=directory, delete=False)
        handle.close()
        return Path(handle.name)

    def _read_paste(self) -> str | None:
        lines: list[str] = []
        while True:
            try:
                line = self.input_func("")
            except (EOFError, StopIteration):
                return "\n".join(lines).strip()
            if line.strip() == "/done":
                return "\n".join(lines).strip()
            if line.strip() == "/cancel":
                return None
            lines.append(line)

    def _review(self, *, session_only: bool) -> None:
        if not self._select_vault():
            return
        pending = self._session_pending() if session_only else self._all_pending()
        title = "Session Pending Notes" if session_only else "All Pending Notes"
        self._print_pending(title, pending)

    def _commit_session(self) -> None:
        if not self._select_vault():
            return
        pending = self._session_pending()
        if not pending:
            self.console.print("本次会话没有 pending notes。可使用 `review all` 或 `commit all` 处理历史 pending。")
            return
        self._print_pending("Session Pending Notes", pending)
        if not self._confirm(f"确认提交本次 {len(pending)} 条 notes？", default=False):
            self.console.print("已取消 commit。")
            return
        ids = [item.id for item in pending]
        committed_inbox_paths = {item.path.resolve() for item in pending}
        if self._is_v4_vault():
            result = self.wiki_app.commit_v4(vault=self.current_vault, ids=ids)
        else:
            result = self.wiki_app.commit(vault=self.current_vault, ids=ids)
        self.session_pack_paths = [path for path in self.session_pack_paths if path.resolve() not in committed_inbox_paths]
        self.session_note_paths = [path for path in self.session_note_paths if path.resolve() not in committed_inbox_paths]
        self.session_merge_action_paths = [
            path for path in self.session_merge_action_paths if path.resolve() not in committed_inbox_paths
        ]
        self.session_v4_query_paths = [
            path for path in self.session_v4_query_paths if path.resolve() not in committed_inbox_paths
        ]
        self.session_v4_action_paths = [
            path for path in self.session_v4_action_paths if path.resolve() not in committed_inbox_paths
        ]
        self.console.print(f"Committed {result.committed} note(s).")

    def _commit_all(self) -> None:
        if not self._select_vault():
            return
        pending = self._all_pending()
        if not pending:
            self.console.print("当前 Vault 没有 pending notes。")
            return
        self._print_pending("All Pending Notes", pending)
        if not self._confirm(f"确认提交当前 Vault 全部 {len(pending)} 条 pending notes？", default=False):
            self.console.print("已取消 commit all。")
            return
        committed_inbox_paths = {item.path.resolve() for item in pending}
        if self._is_v4_vault():
            result = self.wiki_app.commit_v4(vault=self.current_vault, all_notes=True)
        else:
            result = self.wiki_app.commit(vault=self.current_vault, all_notes=True)
        self.session_pack_paths = [path for path in self.session_pack_paths if path.resolve() not in committed_inbox_paths]
        self.session_note_paths = [path for path in self.session_note_paths if path.resolve() not in committed_inbox_paths]
        self.session_merge_action_paths = [
            path for path in self.session_merge_action_paths if path.resolve() not in committed_inbox_paths
        ]
        self.session_v4_query_paths = [
            path for path in self.session_v4_query_paths if path.resolve() not in committed_inbox_paths
        ]
        self.session_v4_action_paths = [
            path for path in self.session_v4_action_paths if path.resolve() not in committed_inbox_paths
        ]
        self.console.print(f"Committed {result.committed} note(s).")

    def _session_pending(self) -> list[PendingNote]:
        wanted = {
            path.resolve()
            for path in [
                *self.session_pack_paths,
                *self.session_note_paths,
                *self.session_merge_action_paths,
                *self.session_v4_query_paths,
                *self.session_v4_action_paths,
            ]
        }
        return [item for item in self._all_pending() if item.path.resolve() in wanted]

    def _all_pending(self) -> list[PendingNote]:
        if self._is_v4_vault():
            return self.wiki_app.review_v4(vault=self.current_vault)
        return self.wiki_app.review(vault=self.current_vault)

    def _is_v4_vault(self) -> bool:
        if self.current_vault is None:
            return False
        root = self.current_vault / "AI Knowledge"
        return (root / "schema.md").exists() and (root / "wiki").is_dir()

    def _print_pending(self, title: str, pending: list[PendingNote]) -> None:
        if not pending:
            self.console.print(f"{title}: none")
            return
        table = Table(title=title)
        table.add_column("ID")
        table.add_column("Title")
        table.add_column("Summary")
        table.add_column("Tags", overflow="fold")
        table.add_column("Topics", overflow="fold")
        for item in pending:
            table.add_row(str(item.id), item.title, item.summary, "\n".join(item.tags), "\n".join(item.related))
        self.console.print(table)

    def _doctor(self) -> None:
        result = run_doctor(self.wiki_app.config_dir)
        self.console.print(f"Config dir: {result['config_dir']}")
        self.console.print(f"API key: {'set' if result['api_key'] else 'missing'}")
        self.console.print(f"Model: {result['model']}")
        self.console.print(f"Base URL: {result['base_url'] or '(default provider)'}")
        self.console.print(f"Default vault: {result['default_vault'] or '(none)'}")
        self.console.print("Required dependencies:")
        for name in REQUIRED_DEPENDENCIES:
            self.console.print(f"- {name}: {'ok' if result['dependencies'].get(name) else 'missing'}")
        self.console.print("Optional dependencies:")
        for name in OPTIONAL_DEPENDENCIES:
            self.console.print(f"- {name}: {'ok' if result['dependencies'].get(name) else 'missing'}")

    def _print_help(self) -> None:
        self.console.print(
            "\n".join(
                [
                    "Commands:",
                    "  vault       选择或切换 Obsidian Vault",
                    "  ingest      粘贴内容，使用 /done 结束或 /cancel 放弃",
                    "  /i          快速短输入，优先合并已有 note",
                    "  /edit       打开临时 Markdown 文件后导入",
                    "  /file PATH  从 Markdown/TXT 文件导入",
                    "  review      查看本次会话新增 pending notes",
                    "  /r          review",
                    "  review all  查看当前 Vault 所有 pending notes",
                    "  commit      提交本次会话新增内容",
                    "  /c          commit",
                    "  commit all  提交当前 Vault 所有 pending 内容",
                    "  /q          退出",
                    "  doctor      检查配置和依赖",
                    "  help        显示帮助",
                    "  exit        退出",
                ]
            )
        )

    def _confirm(self, message: str, *, default: bool) -> bool:
        suffix = "[Y/n]" if default else "[y/N]"
        self.console.print(f"{message} {suffix}")
        try:
            answer = self.input_func("> ").strip().lower()
        except (EOFError, StopIteration):
            return False
        if not answer:
            return default
        return answer in {"y", "yes", "是", "确认"}

    def _default_platform(self) -> str:
        llm = self.wiki_app.config.llm
        text = f"{llm.base_url} {llm.model}".lower()
        for name in ["deepseek", "doubao", "kimi", "openai", "claude"]:
            if name in text:
                return name
        return "unknown"


def run_interactive_shell() -> None:
    LlmWikiShell().run()


def _open_editor(path: Path) -> bool:
    editor = os.environ.get("EDITOR")
    if editor:
        return subprocess.run([editor, str(path)], check=False).returncode == 0
    if os.name == "posix":
        return subprocess.run(["open", "-W", "-t", str(path)], check=False).returncode == 0
    return False


def _can_use_arrow_selector(input_func: InputFunc) -> bool:
    return input_func is input and sys.stdin.isatty()


class _raw_terminal_mode:
    def __init__(self, stream) -> None:
        self.stream = stream
        self.fd = stream.fileno()
        self.previous = None

    def __enter__(self):
        self.previous = termios.tcgetattr(self.fd)
        tty.setcbreak(self.fd)
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        if self.previous is not None:
            termios.tcsetattr(self.fd, termios.TCSADRAIN, self.previous)


def _read_menu_key(stream) -> str:
    char = stream.read(1)
    if char in {"\r", "\n"}:
        return "enter"
    if char in {"q", "Q", "\x03"}:
        return "cancel"
    if char == "\x1b":
        suffix = stream.read(2)
        if suffix == "[A":
            return "up"
        if suffix == "[B":
            return "down"
    return char


def _move_menu_selection(current: int, key: str, count: int) -> int:
    if count <= 0:
        return current
    if key == "up":
        return (current - 1) % count
    if key == "down":
        return (current + 1) % count
    return current


def _update_numeric_menu_selection(current: int, buffer: str, key: str, count: int) -> tuple[int, str]:
    if not key.isdigit():
        return current, buffer
    candidate = f"{buffer}{key}".lstrip("0")
    if candidate and 1 <= int(candidate) <= count:
        return int(candidate) - 1, candidate
    if key != "0" and int(key) <= count:
        return int(key) - 1, key
    return current, buffer


def _dedupe_paths(paths: Iterable[Path]) -> list[Path]:
    seen: set[Path] = set()
    result: list[Path] = []
    for path in paths:
        normalized = path.expanduser().resolve() if path.exists() else path.expanduser()
        if normalized not in seen:
            seen.add(normalized)
            result.append(normalized)
    return result


def _default_index(vaults: list[Path], default: Path | None) -> int | None:
    if not vaults:
        return None
    if default is None:
        return 1
    normalized = default.expanduser().resolve() if default.exists() else default.expanduser()
    for index, vault in enumerate(vaults, start=1):
        if vault == normalized:
            return index
    return 1
