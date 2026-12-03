# Operations Guide

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r requirements.txt
cp .env.example .env
```

Edit `.env`:

```text
DEEPSEEK_API_KEY=sk-...
```

The key can also be exported in the shell; real environment variables override `.env`.

`python3 -m venv` and the dashboard require Python 3.10+; tested on 3.11. The sandbox uses the base Python that created the venv (`sys.base_prefix`) so that `sympy` is available on the original machine.

## Commands

Server-tool mode (default), research-only:

```bash
python3 main.py "Your question" --open
```

Cheap server-tool smoke:

```bash
python3 main.py "Your question" \
  --debate-turns 6 \
  --consensus-turns 6 \
  --thinking-b disabled \
  --open
```

Execution mode with local Python and DeepSeek Search/Fetch:

```bash
python3 main.py "Use run_python and web_search to test ..." \
  --debate-turns 10 \
  --consensus-turns 6 \
  --execution \
  --open
```

Forced full debate, no readiness stop:

```bash
python3 main.py "Attempt to crack RSA-2048 ..." \
  --debate-turns 100 \
  --consensus-turns 20 \
  --execution \
  --no-early-stop \
  --port 8802 \
  --out runs/rsa-2048-execution
```

Headless:

```bash
python3 main.py "..." --no-dashboard --out runs/my-run
```

The dashboard stays alive after the run by default so you can inspect it. `Ctrl+C` stops it. `--exit-after-run` stops it automatically.

## CLI flags

| Flag | Meaning |
|---|---|
| `topic` | Required positional question |
| `--debate-turns N` | Public debate cap |
| `--consensus-turns N` | Public consensus cap |
| `--model-a`, `--model-b` | Model names |
| `--thinking-a`, `--thinking-b` | `enabled`/`disabled` |
| `--execution` / `--no-execution` | Client tools + sandbox / server web tools |
| `--early-stop` / `--no-early-stop` | Readiness marker may end debate / run all turns |
| `--no-stream` | Non-streaming server mode |
| `--out DIR` | Artifact base directory |
| `--no-dashboard` | Do not start the web server |
| `--port N` | Dashboard port; `0` picks a free one |
| `--open` | Open the dashboard in the default browser |
| `--exit-after-run` | Stop the dashboard when the run ends |

`--execution` and `--no-execution` are a boolean pair; the same for early stop.

## Early stop

When enabled:

```text
after each debate turn:
  if both agents' latest public messages contain [READY_FOR_CONSENSUS]:
      stop debate immediately
```

When disabled:

- the system prompt tells the agents the phase will run exactly N turns and forbids the marker;
- the orchestrator never breaks on the marker;
- all configured turns run.

The consensus phase still ends on agreement before its cap.

## Dashboard

The CLI prints a URL such as `http://127.0.0.1:8802`. It binds to localhost only.

- **Public record** — shared debate/consensus.
- **Auditor / Red Team** — private system prompt, exact inputs, reasoning, tool calls, code, output, final reply.
- **Phase tabs** — Debate/Consensus; counts and status.
- **Stats** — phase, prompt/output/reasoning tokens, searches, fetches, code runs.
- **Tool boxes** — DeepSeek sources, page fetches, Python source and output.
- **Result banner** — agreed conclusion or last proposal, plus artifact paths.
- **Connection** — live/reconnecting/offline.

The browser loads a snapshot and then streams SSE events. The server closes the stream after `run_completed` or `run_error`.

The dashboard exposes private reasoning. Do not bind it to a public interface. There is no authentication.

## Artifacts

```text
runs/TRACK-.../
├── transcript.md
├── debate.jsonl
├── consensus.jsonl
└── result.json
```

- `transcript.md`: public record, public citations, outcome.
- `debate.jsonl`: one public debate turn per line.
- `consensus.jsonl`: one public consensus turn per line.
- `result.json`: track, models, counts, usage, agreement, final proposal, paths.

Errors and Ctrl+C produce partial artifacts plus the error message.

## Costs and time

- Every public turn resends the agent's full private context.
- Execution mode can make multiple model requests per public turn because of the tool loop.
- Server-side deep search can perform up to ~20 internal tool calls per turn.
- The standalone Search & Fetch API is billed per successful request; model tokens are billed separately.
- A 2/2 server-tool run took ~123s and 123k prompt tokens. A 100-turn thinking-enabled run can take hours and substantial tokens. Use the cheap smoke first.
- Thinking mode ignores temperature and spends reasoning tokens.

## Troubleshooting

### `DEEPSEEK_API_KEY is not set`

Add the key to `.env` or export it. The harness never prints the key. The `.env` loader strips surrounding quotes.

### 401 / 402 / 403

- 401: bad/missing key.
- 402: insufficient balance.
- 403: Fetch security policy rejection for a page.

### Search or Fetch 429 / 5xx

The Search API has a 100 QPS limit and Fetch 25 QPS; per-domain Fetch limits also apply. The tool retries transient statuses, then returns an error to the model. Reduce research pace or wait.

### Sandbox unavailable

`run_python` refuses to run if `/usr/bin/sandbox-exec` is missing. Execution mode is macOS-oriented. On Linux, add an equivalent sandbox backend before enabling execution.

### Python script timeout / nonzero exit

The tool returns `exit`, `timed_out`, stdout/stderr. The model sees the failure and can simplify. The agent gets a maximum of 5s CPU/wall and 256MB by default.

### Tool budget exhausted

The model receives an error tool result and the next request omits tools. Increase `MAX_TOOL_CALLS_PER_TURN` / `MAX_TOOL_CALLS_PER_AGENT` only if you accept the cost.

### No agreement

The result is honest: `agreed: false` and the last proposal. Two consensus turns is usually too few. Use the default 20. The consensus phase is a fresh context over the public record; if the public record is too thin, the agents cannot converge.

### Debate ended early despite a 100-turn setting

Early stop is on by default. Both agents emitted `[READY_FOR_CONSENSUS]`. Use `--no-early-stop` and verify the prompt text; the orchestrator ignores the marker only when the flag is set.

### Raw `<tool_search>` markup in a public message

Observed in a thinking-disabled server-tool run. It is a model/tool-format quirk, not an auth failure. The opponent treated it as a research probe. Thinking-enabled server runs were clean. Use `--execution` for real function calls or keep thinking enabled. The harness does not currently rewrite public content.

### Context length

Every turn resends the full private context. Long 100-turn runs with many tool results can approach the 1M-token window. Reduce `MAX_TOOL_CALLS_PER_AGENT`, `SEARCH_RESULTS`, `FETCH_CHARS`, or the turn count if you hit a 400 context error.

### Dashboard port in use

Use `--port 0` to choose a free port, or another explicit port. The dashboard prints the selected URL.

### cmux / browser helper

The harness itself does not depend on cmux. The current environment's browser helper can open the local dashboard in a cmux split by default. An explicit `app:"cmux"` may try to execute a non-existent `cmux` binary; use the default browser selection or a supported `app` value.

## Safe stop

Ctrl+C during the run produces partial artifacts and marks the dashboard status error/interrupted. The CLI may ask you to press Ctrl+C again because it keeps the dashboard alive; `--exit-after-run` avoids that.

## Verification

There is no committed test suite; the verification was performed with direct scripts and live runs. Reproduce the core checks with:

```bash
.venv/bin/python -m compileall -q .
.venv/bin/python - <<'PY'
from debate.config import load_dotenv, Settings
from debate.orchestrator import parse_consensus
from debate.execution import PythonSandbox
load_dotenv()
s = Settings.from_env()
assert s.api_key
assert parse_consensus("PROPOSE: x")[0] == "PROPOSE"
print("config and parser OK")
print(PythonSandbox().run("print('sandbox ok')").output[:200])
PY
node --check dashboard/static/app.js
```

The live tool tests additionally require a valid API key and will spend tokens.
