from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path


def test_cli_module_runs_fixture_ingest_review_commit_end_to_end(tmp_path: Path) -> None:
    vault = tmp_path / "Vault"
    vault.mkdir()
    config_dir = tmp_path / "config"
    raw = tmp_path / "fragment.md"
    raw.write_text("ChatGPT explained that raw source records should remain traceable.")
    extracted = tmp_path / "extracted.json"
    extracted.write_text(
        json.dumps(
            [
                {
                    "title": "Traceable Source Records",
                    "core_conclusion": "Full source records keep compiled wiki notes auditable.",
                    "scenarios": "整理 ChatGPT、Claude、DeepSeek 或豆包输出后的复查。",
                    "mechanism": "保存完整来源记录，并从原子卡片链接回 source_note。",
                    "caveats": "不要在 commit 前静默改写旧笔记正文。",
                    "related_topics": ["LLM Wiki"],
                    "source_excerpt": "raw source records should remain traceable",
                    "tags": ["ai/llm", "knowledge/wiki"],
                    "confidence": "high",
                }
            ]
        )
    )
    env = {
        **os.environ,
        "LLM_WIKI_CONFIG_DIR": str(config_dir),
        "PYTHONPATH": str(Path.cwd() / "src"),
    }

    config = _run_cli(
        [
            "config",
            "--preset",
            "openai",
            "--vault",
            str(vault),
        ],
        env=env,
    )
    assert config.returncode == 0

    ingest = _run_cli(
        [
            "ingest",
            "--vault",
            str(vault),
            "--platform",
            "chatgpt",
            "--model",
            "gpt-4o",
            "--input-file",
            str(raw),
            "--from-json",
            str(extracted),
            "--json",
        ],
        env=env,
    )
    assert ingest.returncode == 0
    ingest_payload = json.loads(ingest.stdout)
    pending_note = Path(ingest_payload["note_paths"][0])
    pending_source = Path(ingest_payload["source_path"])
    assert pending_note.exists()
    assert pending_source.exists()
    assert "raw source records should remain traceable" in pending_source.read_text()

    review = _run_cli(["review", "--vault", str(vault), "--json"], env=env)
    assert review.returncode == 0
    review_payload = json.loads(review.stdout)
    assert review_payload[0]["id"] == 1
    assert review_payload[0]["title"] == "Traceable Source Records"

    commit = _run_cli(["commit", "--vault", str(vault), "--all", "--json"], env=env)
    assert commit.returncode == 0
    commit_payload = json.loads(commit.stdout)
    final_note = Path(commit_payload["note_paths"][0])
    assert commit_payload["committed"] == 1
    assert final_note.exists()
    assert not pending_note.exists()
    assert "review_state: approved" in final_note.read_text()
    assert (vault / "AI Knowledge" / "index.md").exists()
    assert (vault / "AI Knowledge" / "AI 知识整理.base").exists()


def _run_cli(args: list[str], *, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "llm_wiki.cli", *args],
        cwd=Path.cwd(),
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )
