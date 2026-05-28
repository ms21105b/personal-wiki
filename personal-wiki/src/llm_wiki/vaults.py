from __future__ import annotations

from pathlib import Path


def discover_vaults(roots: list[Path], max_depth: int = 4) -> list[Path]:
    vaults: set[Path] = set()
    for root in roots:
        expanded = root.expanduser()
        if not expanded.exists() or not expanded.is_dir():
            continue
        for obsidian_dir in _iter_obsidian_dirs(expanded.resolve(), max_depth=max_depth):
            vaults.add(obsidian_dir.parent)
    return sorted(vaults, key=lambda path: str(path).casefold())


def default_vault_roots() -> list[Path]:
    home = Path.home()
    candidates = [
        home / "Documents",
        home / "Library" / "Mobile Documents",
    ]
    return [path for path in candidates if path.exists()]


def _iter_obsidian_dirs(root: Path, max_depth: int) -> list[Path]:
    found: list[Path] = []
    stack: list[tuple[Path, int]] = [(root, 0)]
    while stack:
        current, depth = stack.pop()
        obsidian = current / ".obsidian"
        if obsidian.is_dir():
            found.append(obsidian)
            continue
        if depth >= max_depth:
            continue
        try:
            children = [child for child in current.iterdir() if child.is_dir() and not child.name.startswith(".")]
        except (OSError, PermissionError):
            continue
        stack.extend((child, depth + 1) for child in children)
    return found
