# LLM-Wiki v2 轻量命令语言 Spec

## Summary

v2 在保留现有 `config / vaults / doctor / ingest / review / commit` CLI 的基础上，新增默认交互模式：用户运行 `llm-wiki` 不带子命令时，进入一个轻量 shell。目标是把日常流程压缩成“选择库 -> 多次 ingest 粘贴 -> commit 确认”，减少重复参数、临时 ID、平台/模型输入和 `END` 记忆负担。

默认行为采用已确认的 A 方案：`commit` 只提交本次交互会话中新 ingest 的 pending notes；历史 pending 内容必须显式使用 `commit all`。

## Key Changes

- 新增 `llm-wiki` 默认交互模式：
  - 启动后先选择 Vault；若配置中有 default vault，可默认高亮并允许直接回车选择。
  - 交互提示符显示当前 Vault 短名，例如 `llm-wiki[Obsidian Vault]>`。
  - 平台和模型默认从配置读取，不再在日常 ingest 时 prompt 用户输入。
- 新增轻量命令语言：
  - `vault`：列出并切换 Vault。
  - `ingest`：进入粘贴模式，输入 `/done` 结束并写入 `_Inbox`，输入 `/cancel` 放弃本次粘贴。
  - `review`：只展示本次会话新增 pending notes。
  - `review all`：展示当前 Vault 所有 pending notes。
  - `commit`：提交本次会话新增 pending notes，提交前二次确认。
  - `commit all`：提交当前 Vault 所有 pending notes，必须二次确认。
  - `doctor`：显示配置和依赖检查。
  - `help`：显示轻量命令说明。
  - `exit` / `quit`：退出交互模式。
- 保留 v1 脚本接口：
  - `llm-wiki ingest ...`
  - `llm-wiki review ...`
  - `llm-wiki commit ...`
  - `llm-wiki doctor`
  - `llm-wiki vaults`
  - `llm-wiki config`
  - 现有 JSON 输出、`--input-file`、`--from-json`、`--dry-run` 不改变。

## Implementation Changes

- CLI 入口：
  - Typer app 使用 no-args callback：无子命令时启动交互 shell；有子命令时保持现有行为。
  - 交互 shell 放入 `llm_wiki.shell`，避免继续膨胀 `cli.py`。
- 会话状态：
  - 保存 `current_vault: Path | None`。
  - 保存 `session_note_paths: list[Path]` 和 `session_source_paths: list[Path]`。
  - 每次 `ingest` 成功后，把返回的 pending note paths 加入当前会话集合。
  - 切换 Vault 时提示是否清空当前会话集合；默认清空，避免跨库误提交。
- `ingest` 交互行为：
  - 粘贴模式提示：“粘贴内容，输入 `/done` 结束，输入 `/cancel` 放弃”。
  - 空输入或 `/cancel` 不调用 LLM、不写文件。
  - LLM/API 错误时沿用 v1 行为：保存备份到 `/tmp/llm-wiki-backup.txt` 并留在 shell 内，不退出整个程序。
- `commit` 交互行为：
  - `commit` 只提交 `session_note_paths` 对应的 pending notes。
  - 若本次会话无新增 pending notes，提示使用 `review all` 或 `commit all`。
  - 实现时按 path 从 `review` 结果映射到临时 ID 后复用现有 `commit(ids=...)`，不改变 v1 commit 语义。
  - 成功提交后，从 `session_note_paths` 移除已提交项。
- 交互输出：
  - 每次 ingest 成功后显示标题、核心结论摘要和 pending 数量。
  - `review` 输出沿用 Rich table，但标题区分 “Session Pending Notes” 和 “All Pending Notes”。
  - 所有危险操作使用明确确认文案，例如 `确认提交本次 2 条 notes？[y/N]`。

## Test Plan

- CLI 默认入口：
  - 运行 `llm-wiki` 无参数会进入交互 shell，而不是只显示 help。
  - 运行 `llm-wiki --help` 和现有子命令仍正常。
- Vault 选择：
  - 有默认 Vault 时可直接选择。
  - 多 Vault 时可按编号切换。
  - 未选择 Vault 时输入 `ingest` / `review` / `commit` 会先触发选择流程。
- Ingest shell：
  - `ingest` + 粘贴 + `/done` 会写入 `_Inbox` 并记录到 session。
  - `/cancel` 不写文件。
  - LLM 失败时保存 `/tmp/llm-wiki-backup.txt`，shell 不崩溃。
- Review/commit 范围：
  - 连续两次 `ingest` 后，`review` 只显示这两次新增内容。
  - `commit` 只提交本次 session notes，不提交旧 pending。
  - `review all` 显示所有 pending。
  - `commit all` 提交所有 pending，但必须确认。
- 回归：
  - 现有 v1 CLI 测试保持通过。
  - `--json`、`--input-file`、`--from-json`、`--dry-run` 行为不变。
  - 全量测试使用 `/opt/anaconda3/bin/python3 -m pytest -q`。

## Assumptions

- v2 仍是 Python CLI，不做 Obsidian 插件、浏览器扩展、自动抓取聊天历史或复杂 TUI。
- 轻量 shell 是日常入口；v1 子命令是自动化和调试入口。
- `commit` 默认安全优先，只提交本次会话新增内容。
- `commit all` 是显式高级操作，用来处理历史 pending。
- 粘贴结束符统一使用 `/done`；旧 CLI 的 `END` 仅保留在 `llm-wiki ingest` 子命令中，避免破坏现有用法。
