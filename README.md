# Adversarial DeepSeek Debate

Two isolated DeepSeek agents argue a question, research the web privately, run small Python experiments in a local sandbox, then converge in a separate consensus phase. A live local dashboard shows the public record and each agent's private context side by side.

```text
                 public transcript only
   Auditor  <──────────────────────────────>  Red Team
      │                                           │
      ├── private web_search / fetch_url          ├── private web_search / fetch_url
      ├── private run_python sandbox              ├── private run_python sandbox
      └── private reasoning + tool results        └── private reasoning + tool results
                          \                     /
                           \── consensus phase ─/
                         numbered public record only
```

![Dashboard during a live phase transition](docs/images/dashboard-live.png)

_Dashboard capture from a seeded demo state during a live phase transition; real runs populate the same public and private panes._

## What it does

- **100 debate turns** by default, alternating between **Auditor** and **Red Team**.
- **20 consensus turns** by default, in fresh contexts seeded only with the numbered public transcript.
- **Private research.** Web searches, fetched pages, tool results, and reasoning are never shared with the other agent. Only the final public reply string crosses.
- **DeepSeek web research.** Two modes:
  - **Server mode** (default): DeepSeek's server-side `deepseek_web_search` and `deepseek_read_url` tools.
  - **Execution mode** (`--execution`): client-side `web_search` and `fetch_url` against DeepSeek's standalone Search & Fetch APIs, plus a local capped Python sandbox.
- **Local Python sandbox.** `run_python` runs short scripts with network denied, home-directory reads/writes denied, process spawning denied, a fresh temp directory, 5s CPU/wall clock, 256 MB memory, 6,000-char script limit, 4,000-char output limit, and `sympy` available in the base interpreter on this machine.
- **Full-turn mode.** `--no-early-stop` forces every configured debate turn. The agents are told the phase will run exactly N turns and not to use `[READY_FOR_CONSENSUS]`.
- **Live dashboard.** FastAPI + Uvicorn + vanilla JS, SSE updates, public record, two private panes, tool calls/sources/code/output, token usage, phase tabs, result banner.
- **Artifacts.** `runs/TRACK-.../` contains a Markdown transcript, JSONL debate/consensus turns, and a result JSON.

## Quick start

```bash
git clone https://github.com/yasovar/adversarial-deepseek-debate.git
cd adversarial-deepseek-debate

python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r requirements.txt

cp .env.example .env
# edit .env and set DEEPSEEK_API_KEY=sk-...

python3 main.py "Your question" --open
```

The CLI prints the dashboard URL and opens it. The dashboard is bound to `127.0.0.1` only.

### Server-tool mode

This is the default. Web research is executed by DeepSeek inside each Chat Completions turn; no local code runs.

```bash
python3 main.py "Is a four-day week better for this team?" \
  --debate-turns 10 \
  --consensus-turns 6 \
  --open
```

### Execution mode

This enables the capped local Python sandbox and switches web research to DeepSeek's standalone Search & Fetch APIs. It is required if you want the agents to run code.

```bash
python3 main.py "Attempt to crack RSA-2048..." \
  --debate-turns 100 \
  --consensus-turns 20 \
  --execution \
  --no-early-stop \
  --open
```

Server-side `deepseek_web_search`/`deepseek_read_url` **cannot be combined with other tools** in the same request, so the harness uses two mutually exclusive modes rather than silently dropping either research or execution.

## Early stopping

When early stop is enabled, the orchestrator checks after every debate turn:

```text
if both latest public messages contain [READY_FOR_CONSENSUS]:
    debate ends immediately
```

That is why a previous 100-turn run stopped at T03: both agents chose to signal readiness. `--no-early-stop` disables the check entirely and the prompt tells the agents not to use the marker. The consensus phase still ends as soon as both agents accept the same proposal; it is capped at `--consensus-turns`.

## Dashboard

The dashboard has three live columns:

1. **Public record** — the shared debate and consensus messages.
2. **Auditor private context** — system prompt, exact inputs, reasoning, web calls, Python scripts/output, and final reply.
3. **Red Team private context** — the same for the second agent.

Phase tabs switch between the debate and the fresh consensus contexts. The result banner shows the agreed conclusion, or the last proposal if the consensus limit is hit.

The dashboard is a local observer. It is never fed back into either agent's context.

## Turn accounting

| Phase | Public messages | Private research |
|---|---:|---|
| Debate | `MAX_DEBATE_TURNS` total (default 100) | Web/code tools; not counted |
| Consensus | `MAX_CONSENSUS_TURNS` total (default 20) | Web/code tools; not counted |

A public turn is one agent's visible reply. A tool loop can contain multiple searches, page fetches, and Python runs inside that single turn.

## Context isolation

- Each agent has its own `messages` list.
- Only `completion.message["content"]` is sent to the opponent.
- The opponent never receives system prompts, reasoning, tool calls, sources, code, or tool output.
- Consensus is a clean room: fresh contexts seeded from the public transcript only.
- The dashboard is an operator view, not a shared model context.

## Sandbox

`run_python` is deliberately small and defensive, but it is **not a virtual machine**. On macOS it uses `/usr/bin/sandbox-exec` with a profile that:

- denies all network access;
- denies reads under the user's home directory, except the Python base installation;
- denies all writes, except a fresh temp directory and `/dev`;
- denies process execution outside the Python base `bin` directory;
- runs through a trusted wrapper that applies CPU, address-space, file-size, and file-descriptor limits.

Observed tests: sympy imports and factors small numbers; network, `.env` reads, home writes, and `/bin/echo` spawns raise `PermissionError`; an infinite sleep is killed at 5s. The sandbox is best-effort and should not be used to run hostile third-party code on a machine with valuable data. See [docs/SANDBOX.md](docs/SANDBOX.md) for the profile, limits, and caveats.

## Configuration

`.env` is loaded from the repo root; real environment variables win. See [.env.example](.env.example).

| Variable | Default | Meaning |
|---|---:|---|
| `DEEPSEEK_API_KEY` | required | DeepSeek API key |
| `DEEPSEEK_BASE_URL` | `https://api.deepseek.com` | API base |
| `AGENT_A_MODEL` | `deepseek-flash` | Auditor model |
| `AGENT_B_MODEL` | `deepseek-flash` | Red Team model |
| `AGENT_A_THINKING` | `disabled` | Auditor thinking/deep search |
| `AGENT_B_THINKING` | `enabled` | Red Team thinking/deep search |
| `AGENT_A_TEMPERATURE` | `0.3` | Auditor sampling (ignored in thinking mode) |
| `AGENT_B_TEMPERATURE` | `0.8` | Red Team sampling (ignored in thinking mode) |
| `REASONING_EFFORT` | `high` | `low`, `high`, or `max` |
| `STREAM` | `true` | Server-mode streaming |
| `MAX_DEBATE_TURNS` | `100` | Total public debate messages |
| `MAX_CONSENSUS_TURNS` | `20` | Total public consensus messages |
| `MAX_TOKENS` | `6000` | Per-response output cap |
| `HTTP_TIMEOUT` | `300` | Request timeout (s) |
| `OUT_DIR` | `runs` | Artifact directory |
| `ENABLE_EXECUTION` | `false` | Local sandbox + client web tools |
| `EARLY_STOP` | `true` | Allow `[READY_FOR_CONSENSUS]` to end the debate |
| `MAX_TOOL_CALLS_PER_TURN` | `6` | Per public turn |
| `MAX_TOOL_CALLS_PER_AGENT` | `250` | Per agent for the whole run |
| `EXEC_TIMEOUT` | `5` | Python sandbox CPU/wall seconds |
| `EXEC_MEMORY_MB` | `256` | Address-space cap |
| `EXEC_OUTPUT_CHARS` | `4000` | Tool output cap |
| `EXEC_SCRIPT_CHARS` | `6000` | Script size cap |
| `SEARCH_RESULTS` | `6` | Search API results |
| `FETCH_CHARS` | `6000` | Fetched Markdown cap |

CLI flags override the important ones: `--debate-turns`, `--consensus-turns`, `--model-a`, `--model-b`, `--thinking-a`, `--thinking-b`, `--execution/--no-execution`, `--early-stop/--no-early-stop`, `--no-stream`, `--out`, `--no-dashboard`, `--port`, `--open`, `--exit-after-run`.

## Outputs

```text
runs/TRACK-YYYYMMDD-HHMMSS-XXXX/
├── transcript.md
├── debate.jsonl
├── consensus.jsonl
└── result.json
```

If a run fails, partial artifacts and the error are written to the same layout.

## Documentation

- [Experiments and run history](docs/EXPERIMENTS.md) — what was built, tested, failed, and changed.
- [Architecture](docs/ARCHITECTURE.md) — phases, isolation, tool loop, SSE, files.
- [DeepSeek API notes](docs/DEEPSEEK_API.md) — server web tools, Search & Fetch, thinking, streaming, gotchas.
- [Sandbox](docs/SANDBOX.md) — exact macOS profile, limits, tests, security caveats.
- [Operations](docs/OPERATIONS.md) — setup, flags, dashboard, artifacts, troubleshooting.
- [RSA-2048 notes](docs/RSA_2048.md) — the actual research question, run outcomes, and what the harness can/cannot do.
- [Changelog](docs/CHANGELOG.md)
- [Selected run transcripts](docs/examples/README.md)

## What has actually been tested

- DeepSeek key validation, streaming, server-side web search, thinking, and multi-turn replay.
- Mocked-and-real harness runs with context-isolation assertions.
- Live 2/2, 6/6, and 100/20 server-tool runs.
- Dashboard in Chromium and cmux, including a live debate→consensus transition.
- Search & Fetch APIs, client function-tool loop, and the local Python sandbox.
- Sandbox network/home/write/spawn denial and timeout.
- End-to-end harness with `--execution --no-early-stop` at 2/2.

The new full **100/20 execution run** with the “attempt to crack RSA-2048” task is prepared but was not launched before this repository snapshot; see [docs/EXPERIMENTS.md](docs/EXPERIMENTS.md).

## Reality check

RSA-2048 is a 2048-bit modulus, about 617 decimal digits. No public classical or quantum capability is known to break it. This harness is a research, debate, and experiment tool: it can read papers, run small scripts, test reduced-size cases, and produce a feasibility and attack-path assessment. It cannot factor a real RSA-2048 key. Do not use it against systems without authorization.

## Credits

Built around the current DeepSeek API documentation:

- [Web Tools](https://api-docs.deepseek.com/guides/web_tools/)
- [Search & Fetch](https://api-docs.deepseek.com/guides/search/)
- [Thinking Mode](https://api-docs.deepseek.com/guides/thinking_mode/)
- [Chat Completions](https://api-docs.deepseek.com/api/create-chat-completion/)
- [Models & Pricing](https://api-docs.deepseek.com/quick_start/pricing/)

Dashboard stack: [FastAPI](https://github.com/fastapi/fastapi) and [Uvicorn](https://github.com/encode/uvicorn). The UI is vanilla HTML/CSS/JS with no build step.
