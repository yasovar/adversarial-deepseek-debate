# Architecture

## High-level flow

```mermaid
flowchart LR
    CLI[main.py] --> CFG[Settings / .env]
    CLI --> SRV[DashboardServer<br/>FastAPI + Uvicorn thread]
    CLI --> H[DebateHarness]

    H --> D1[Debate phase]
    D1 --> A[Auditor context]
    D1 --> B[Red Team context]

    A --> TA{Private tools}
    B --> TB{Private tools}
    TA --> WS1[web_search<br/>DeepSeek Search API]
    TA --> F1[fetch_url<br/>DeepSeek Fetch API]
    TA --> PY1[run_python<br/>sandbox]
    TB --> WS2[web_search]
    TB --> F2[fetch_url]
    TB --> PY2[run_python]

    A -. only final public content .-> B
    B -. only final public content .-> A

    H --> D2[Consensus phase<br/>fresh contexts]
    D2 --> PUB[Numbered public record]
    PUB --> AG[Agree on conclusion]

    H --> ART[Artifacts: transcript.md<br/>debate.jsonl<br/>consensus.jsonl<br/>result.json]
    H --> DS[DashboardState<br/>events + snapshot]
    DS --> SRV
    SRV --> UI[Browser SSE]
```

## Components

| File | Responsibility |
|---|---|
| `main.py` | CLI, settings overrides, dashboard lifecycle, result printing |
| `debate/config.py` | `.env` loader, settings, validation |
| `debate/deepseek.py` | Chat Completions client, server-tool streaming parser, client function-tool loop |
| `debate/prompts.py` | Debate/consensus system prompts, readiness rules, tool descriptions |
| `debate/agent.py` | One isolated agent context and one public turn |
| `debate/tools.py` | Tool registry, DeepSeek Search/Fetch clients, tool schemas/events |
| `debate/execution.py` | Sandboxed Python runner and resource/sandbox profile |
| `debate/orchestrator.py` | Phase loops, early stop, consensus protocol, artifacts |
| `dashboard/state.py` | Thread-safe snapshot + append-only SSE event log |
| `dashboard/server.py` | FastAPI app, SSE endpoint, Uvicorn thread |
| `dashboard/static/` | Dashboard HTML/CSS/JS |

## Two tool modes

### Server mode (default)

The request declares DeepSeek's server tools:

```json
"tools": [
  {"type": "deepseek_web_search"},
  {"type": "deepseek_read_url"}
]
```

The client does not execute them. The assistant response includes `server_tool_calls` and the service's web results. The streaming parser turns `server_tool_event` events into dashboard events. Research is internal to the turn.

This mode is used when `ENABLE_EXECUTION=false` / no `--execution`.

### Execution mode (`--execution`)

The request declares normal client function tools:

```json
"tools": [
  {"type": "function", "function": {"name": "web_search", ...}},
  {"type": "function", "function": {"name": "fetch_url", ...}},
  {"type": "function", "function": {"name": "run_python", ...}}
]
```

The model returns `tool_calls`; the harness executes them and sends back `role: "tool"` messages. The loop continues until the model returns a final assistant message without tool calls.

This mode exists because DeepSeek's server web tools cannot be combined with other tools in one request. The client web tools use the standalone DeepSeek Search & Fetch APIs.

## Debate phase

For each turn:

1. Orchestrator picks the speaker (alternating, starting with Auditor).
2. Builds the user message:
   - T01 opening instructions, or
   - the opponent's previous public message with turn/track headers.
3. `DashboardState.begin_turn` creates the public skeleton and private assistant entry.
4. `Agent.respond` appends the user message and calls either:
   - `DeepSeekClient.complete` (server mode, streaming), or
   - `DeepSeekClient.complete_with_tools` (execution mode, non-streaming tool loop).
5. The agent's private context holds the system prompt, all user/assistant messages, reasoning, tool calls, and tool results.
6. The orchestrator extracts only the final public `content`.
7. The opponent receives only that string on its next turn.
8. `DashboardState.complete_turn` finalizes the entry and public turn.
9. If early stop is enabled, both readiness flags are checked; if disabled, the loop continues to the configured limit.

### Early stop

```text
both_ready = READY_MARKER in agent_a.latest_public and READY_MARKER in agent_b.latest_public
if early_stop and both_ready:
    break
```

The marker is `[READY_FOR_CONSENSUS]`. When `--no-early-stop` is used:

- the system prompt says the phase will run exactly N turns and forbids the marker;
- the orchestrator still records the marker if a model emits it, but never breaks on it.

## Client function-tool loop

```mermaid
sequenceDiagram
    participant A as Agent context
    participant M as DeepSeek model
    participant T as ToolRegistry
    participant S as PythonSandbox

    A->>M: system + user + tools
    M-->>A: assistant content/reasoning + tool_calls
    A->>A: append assistant tool-call message
    loop each tool call
        A->>T: execute(name, arguments, call_id, step)
        T->>T: emit tool_started
        alt web_search
            T->>T: DeepSeek Search API
        else fetch_url
            T->>T: DeepSeek Fetch API
        else run_python
            T->>S: sandboxed script
            S-->>T: exit/stdout/stderr/timeout
        end
        T->>T: emit tool_completed
        T-->>A: result text
        A->>A: append role=tool message
    end
    A->>M: next request with tool results
    M-->>A: final content (no tool_calls)
    A->>A: append final assistant message
```

Limits:

- At most `MAX_TOOL_CALLS_PER_TURN` (default 6) per public turn.
- At most `MAX_TOOL_CALLS_PER_AGENT` (default 250) across the run.
- The iteration loop is bounded; if the model never produces a final answer, the turn fails with `DeepSeekError`.
- Tool results are capped; Python output is capped by the sandbox.

The client tool loop is non-streaming. The dashboard still gets per-step reasoning deltas (one per API response), content deltas for the final answer, and live tool start/complete events. The server-tool mode streams token-level deltas.

## Context isolation

Each `Agent` owns a `messages` list:

```text
system prompt
user T01
assistant T01 (final public content + reasoning + server tool calls)
user T02 (opponent content only)
assistant T02
...
```

The other agent never receives any of this except the string placed in its user message. Tool results, code, sources, and reasoning are private.

Consensus is deliberately a **fresh context**:

- both agents receive the same numbered public record;
- neither receives the other's private research;
- they can research again with their own tools;
- the transcript is embedded in each consensus system prompt.

This is stronger than merely “not showing tool output”: the consensus decisions are based on the public record only, so private notes cannot bias the agreement asymmetrically.

## Consensus protocol

- Up to `MAX_CONSENSUS_TURNS`.
- Alternating speakers, starting with Auditor.
- Each reply starts with `PROPOSE:` or `AGREE:`.
- The current proposal is tracked with its author.
- `AGREE` accepts the current proposal unchanged.
- The proposer is considered to accept its own proposal.
- Agreement completes when both agents have accepted the same proposal.
- If the limit is reached, the run records `agreed: false` and keeps the last proposal.
- The parser tolerates bold markers, list bullets, and missing colons; malformed replies are treated as proposals.

The consensus phase can end early on agreement even when debate early stop is disabled. The 20-turn consensus limit is a cap, not a requirement.

## Dashboard

`DashboardState` is thread-safe and holds:

- run metadata;
- status (`idle`, `running`, `finished`, `error`);
- phases, each with agents, public turns, and private timelines;
- per-agent tools and counts;
- token usage;
- an append-only event log with monotonically increasing sequence IDs.

The FastAPI app exposes:

| Endpoint | Purpose |
|---|---|
| `GET /` | static dashboard |
| `GET /api/state` | full snapshot, including `last_seq` |
| `GET /api/events?after=N` | SSE event stream |
| `GET /api/health` | liveness/status |

The browser loads `/api/state` once, then connects to `/api/events?after=last_seq`. SSE events update the local state and patch the DOM. An event ID lets `EventSource` resume with `Last-Event-ID`. The server closes the stream after `run_completed`/`run_error`.

The dashboard is bound to `127.0.0.1` and has no authentication. It displays private reasoning and tool output; do not expose the port.

## Artifacts

`DebateHarness._persist` writes:

- `transcript.md` — human-readable public debate, consensus, citations, outcome.
- `debate.jsonl` — one JSON object per public debate turn.
- `consensus.jsonl` — one public consensus turn per line.
- `result.json` — track id, models, counts, usage, agreement, final proposal, artifact paths.

On an exception or Ctrl+C, `_persist_partial` writes partial artifacts plus the error. It does not include private tool logs or candidate private reasoning; only the public record and metrics.

## Error handling and lifecycle

- API/network failures retry up to three times for transient statuses; mid-stream failures abort the run.
- Invalid JSON, missing choices, invalid messages, and context errors surface as `DeepSeekError`.
- Tool errors are returned to the model as text; they do not crash the run unless the tool loop itself fails.
- The dashboard server is started before the run, then the harness runs; after completion the CLI keeps the dashboard alive until Ctrl+C unless `--exit-after-run`.
- Uvicorn runs in a daemon thread with signal handlers disabled; Ctrl+C is handled by the main thread.
- `--exit-after-run` stops the server as soon as the harness returns.

## Security boundaries

- The dashboard is local-only.
- `.env` is gitignored and not sent to the sandbox.
- The Python sandbox uses macOS `sandbox-exec`, a trusted rlimit wrapper, a temp cwd, network denial, home read/write denial, and process-exec denial outside the Python base.
- The sandbox is not a VM. It can read system files outside the denied home and runs on the host. Do not run hostile code with it.
- Web content and opponent messages are treated as untrusted data by prompt instruction, not by a content-security system.
- The harness has no capability to factor RSA-2048; it can only research, run small experiments, and reason.

## Why the dashboard is custom

Existing debate dashboards are tied to AutoGen, Streamlit, Next.js, or a single shared chat transcript. The requirement here was unusual: show **two private contexts** plus the public record, with live tool calls and reasoning, and keep the operator view out of the model contexts. A small FastAPI + vanilla JS UI was the least complex way to meet that contract. FastAPI and Uvicorn are the only third-party runtime dependencies.
