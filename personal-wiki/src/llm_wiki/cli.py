from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import List, Optional

import typer
from rich.console import Console
from rich.table import Table

from llm_wiki.config import default_config_dir, write_config
from llm_wiki.doctor import REQUIRED_DEPENDENCIES, OPTIONAL_DEPENDENCIES, run_doctor
from llm_wiki.extractor import JsonFileExtractor
from llm_wiki.providers import get_provider_preset
from llm_wiki.shell import run_interactive_shell
from llm_wiki.vaults import default_vault_roots, discover_vaults
from llm_wiki.workflow import LlmWikiApp

app = typer.Typer(
    help="Organize selected LLM chat fragments into an Obsidian LLM wiki.",
    invoke_without_command=True,
    no_args_is_help=False,
)
console = Console()


@app.callback()
def root(ctx: typer.Context) -> None:
    """Start the lightweight shell when no subcommand is provided."""
    if ctx.invoked_subcommand is None:
        run_interactive_shell()


@app.command()
def config(
    preset: Optional[str] = typer.Option(None, "--preset", help="Provider preset: openai, deepseek, kimi, doubao."),
    api_key: Optional[str] = typer.Option(None),
    model: Optional[str] = typer.Option(None),
    base_url: Optional[str] = typer.Option(None),
    vault: Optional[List[Path]] = typer.Option(None, "--vault", help="Vault path. Repeat for multiple vaults."),
    default_vault: Optional[Path] = typer.Option(None, help="Default vault path."),
) -> None:
    """Create ~/.llm-wiki/config.toml."""
    provider = get_provider_preset(preset)
    if preset and provider is None:
        raise typer.BadParameter("Unknown provider preset. Use one of: openai, deepseek, kimi, doubao.")
    resolved_api_key = api_key or (
        f"${{ENV:{provider.api_key_env}}}" if provider else "${ENV:OPENAI_API_KEY}"
    )
    resolved_model = model or (provider.model if provider else "gpt-4o-mini")
    resolved_base_url = base_url if base_url is not None else (provider.base_url if provider else "")
    vaults = vault or []
    path = write_config(
        default_config_dir(),
        api_key=resolved_api_key,
        model=resolved_model,
        base_url=resolved_base_url,
        vaults=vaults,
        default_vault=default_vault or (vaults[0] if vaults else None),
    )
    console.print(f"Wrote config to {path}")


@app.command()
def vaults(
    root: Optional[List[Path]] = typer.Option(
        None,
        "--root",
        help="Root directory to scan for Obsidian vaults. Repeat for multiple roots.",
    ),
    max_depth: int = typer.Option(4, help="Maximum directory depth to scan below each root."),
) -> None:
    """List discovered Obsidian vault paths without modifying them."""
    roots = root or default_vault_roots()
    found = discover_vaults(roots, max_depth=max_depth)
    if not found:
        typer.echo("No Obsidian vaults found.")
        return
    typer.echo("Discovered Obsidian Vaults:")
    for path in found:
        typer.echo(str(path))


@app.command()
def doctor() -> None:
    """Check config, dependencies, and Vault paths without modifying anything."""
    result = run_doctor(default_config_dir())
    typer.echo(f"Config dir: {result['config_dir']}")
    typer.echo(f"API key: {'set' if result['api_key'] else 'missing'}")
    typer.echo(f"Model: {result['model']}")
    typer.echo(f"Base URL: {result['base_url'] or '(default provider)'}")
    typer.echo(f"Default vault: {result['default_vault'] or '(none)'}")
    typer.echo("Vaults:")
    if result["vaults"]:
        for path, exists in result["vaults"].items():
            typer.echo(f"- {path}: {'ok' if exists else 'missing'}")
    else:
        typer.echo("- (none configured)")
    typer.echo("Required dependencies:")
    for name in REQUIRED_DEPENDENCIES:
        typer.echo(f"- {name}: {'ok' if result['dependencies'].get(name) else 'missing'}")
    typer.echo("Optional dependencies:")
    for name in OPTIONAL_DEPENDENCIES:
        typer.echo(f"- {name}: {'ok' if result['dependencies'].get(name) else 'missing'}")


@app.command()
def ingest(
    vault: Optional[Path] = typer.Option(None, "--vault", help="Target Obsidian vault."),
    dry_run: bool = typer.Option(False, help="Preview extraction without writing files."),
    platform: str = typer.Option("unknown", prompt=True),
    model: str = typer.Option("unknown", prompt=True),
    input_file: Optional[Path] = typer.Option(
        None,
        "--input-file",
        help="Read the selected conversation fragment from a file instead of stdin.",
    ),
    from_json: Optional[Path] = typer.Option(
        None,
        "--from-json",
        help="Use a strict JSON extracted-notes fixture instead of calling a live LLM.",
    ),
    as_json: bool = typer.Option(False, "--json", help="Output ingest result as machine-readable JSON."),
) -> None:
    """Paste a conversation fragment and write pending notes to _Inbox."""
    if input_file:
        raw_text = input_file.read_text()
    else:
        if not as_json:
            console.print('Paste conversation fragment. End with "END" on its own line.')
        raw_text = _read_until_end()
    try:
        extractor = JsonFileExtractor(str(from_json)) if from_json else None
        result = LlmWikiApp(extractor=extractor).ingest(
            vault=vault,
            raw_text=raw_text,
            platform=platform,
            model=model,
            dry_run=dry_run,
        )
    except Exception as exc:
        backup = Path("/tmp/llm-wiki-backup.txt")
        backup.write_text(raw_text)
        console.print(f"{exc}\nSaved input backup to {backup}", style="red")
        raise typer.Exit(1) from exc

    if as_json:
        typer.echo(
            json.dumps(
                {
                    "written": result.written,
                    "source_path": str(result.source_path) if result.source_path else None,
                    "note_paths": [str(path) for path in result.note_paths],
                    "notes": [note.model_dump(mode="json") for note in result.notes],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return

    for note in result.notes:
        console.print(f"- {note.title}: {note.core_conclusion}")
    if result.written:
        console.print(f"Wrote {len(result.note_paths)} pending note(s) to _Inbox.")
    else:
        console.print("Dry run complete; no files written.")


@app.command()
def review(
    vault: Optional[Path] = typer.Option(None, "--vault", help="Target Obsidian vault."),
    as_json: bool = typer.Option(False, "--json", help="Output pending notes as machine-readable JSON."),
) -> None:
    """List pending notes and merge candidates."""
    pending = LlmWikiApp().review(vault=vault)
    if as_json:
        typer.echo(
            json.dumps(
                [
                    {
                        **item.model_dump(mode="json"),
                        "path": str(item.path),
                    }
                    for item in pending
                ],
                ensure_ascii=False,
                indent=2,
            )
        )
        return
    table = Table(title="Pending LLM-Wiki Notes")
    table.add_column("ID")
    table.add_column("Title")
    table.add_column("Summary")
    table.add_column("Tags", overflow="fold")
    table.add_column("Topics", overflow="fold")
    table.add_column("Merge Candidates", overflow="fold")
    for item in pending:
        candidates = "\n".join(
            f"{candidate.get('title')} ({candidate.get('similarity')})"
            for candidate in item.merge_candidates
        )
        table.add_row(
            str(item.id),
            item.title,
            item.summary,
            "\n".join(item.tags),
            "\n".join(item.related),
            candidates,
        )
    console.print(table)
    for item in pending:
        console.print(
            f"{item.id}. tags: {', '.join(item.tags) or '-'} | "
            f"topics: {', '.join(item.related) or '-'}"
        )


@app.command()
def commit(
    vault: Optional[Path] = typer.Option(None, "--vault", help="Target Obsidian vault."),
    ids: Optional[str] = typer.Option(None, "--ids", help="Comma-separated review IDs."),
    all_notes: bool = typer.Option(False, "--all", help="Commit all pending notes."),
    resolve_merges: bool = typer.Option(False, help="Update existing notes with confirmed links."),
    as_json: bool = typer.Option(False, "--json", help="Output commit result as machine-readable JSON."),
) -> None:
    """Approve pending notes and move them into the formal wiki."""
    parsed_ids = [int(item.strip()) for item in ids.split(",") if item.strip()] if ids else None
    try:
        result = LlmWikiApp().commit(
            vault=vault,
            ids=parsed_ids,
            all_notes=all_notes,
            resolve_merges=resolve_merges,
        )
    except Exception as exc:
        console.print(str(exc), style="red")
        raise typer.Exit(1) from exc
    if as_json:
        typer.echo(
            json.dumps(
                {
                    "committed": result.committed,
                    "note_paths": [str(path) for path in result.note_paths],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return
    console.print(f"Committed {result.committed} note(s).")


def _read_until_end() -> str:
    lines: list[str] = []
    for line in sys.stdin:
        if line.rstrip("\n") == "END":
            break
        lines.append(line.rstrip("\n"))
    return "\n".join(lines).strip()


def main() -> None:
    app()


if __name__ == "__main__":
    main()
