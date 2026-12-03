# Changelog

## 2026-12-02 — repository snapshot

### Added

- Full experiment log and engineering history.
- Architecture, DeepSeek API, sandbox, operations, and RSA-2048 documentation.
- Selected public transcripts from the two completed RSA-2048 debate runs.
- Dashboard screenshot from a seeded demo phase transition.
- Public repository packaging under `yasovar`.

### Execution mode

- `ToolRegistry` with DeepSeek Search, DeepSeek Fetch, and local `run_python`.
- Client-side function-tool loop with private tool-call and tool-result history.
- Capped macOS Python sandbox:
  - network denied;
  - home reads/writes denied;
  - writes only to a temp directory and `/dev`;
  - process execution restricted to the Python base `bin`;
  - 5s CPU/wall, 256 MB, 6,000-char script, 4,000-char output;
  - trusted rlimit wrapper instead of `preexec_fn`.
- Dashboard code/source/output rendering, code counts, and aggregate search/fetch/code totals.
- `--execution` / `--no-execution`, `--early-stop` / `--no-early-stop`.
- Tool budgets and client tool usage stats in result JSON.

### Earlier

- Server-side `deepseek_web_search` / `deepseek_read_url` mode with streaming.
- SSE dashboard with public and two private panes.
- Context isolation and consensus clean-room.
- Numbered tracks, transcript/JSONL/result artifacts.
- Partial artifacts on error/interrupt.
- Mocked and live verification.

### Fixed / changed

- Early-stop behavior made explicit; `--no-early-stop` forces all debate turns.
- Python execution moved out of the `preexec_fn` path to avoid fork-in-thread deadlocks.
- Result usage now includes `code_runs`; dashboard totals come from actual tool records.
- Tool output is displayed in the private pane.

### Known issues

- The full 100/20 execution run is not yet launched.
- Server-mode thinking-disabled responses can leak raw tool-call XML in public content.
- The Python sandbox is macOS-specific and best-effort; it is not a VM.
- The dashboard serves one live run; historical runs are file artifacts.
