# Experiments and Run History

This is the chronological engineering log for the harness. It records what was built, what was actually executed, what broke, and what changed as a result. Model-generated claims in the transcripts are not independently verified; the facts here are about the harness and the measured runs.

All dates are 2026-12-02 unless noted. Paths are repo-relative. `runs/` is gitignored; selected transcripts are copied under `docs/examples/`.

## 1. Initial requirements

The starting brief was:

- two different DeepSeek agents;
- adversarial mutual checking;
- private web research that does not consume conversation turns;
- 100 public debate turns total;
- isolated contexts so neither agent sees the other's private research;
- a final consensus layer of up to 20 turns;
- a numbered conversation track both agents know;
- a dashboard showing both public and private activity;
- use DeepSeek's web search, not a generic scraper;
- reuse GitHub projects where sensible.

## 2. DeepSeek documentation research

Docs read:

- [Web Tools](https://api-docs.deepseek.com/guides/web_tools/)
- [Thinking Mode](https://api-docs.deepseek.com/guides/thinking_mode/)
- [Chat Completions API](https://api-docs.deepseek.com/api/create-chat-completion/)
- [Search & Fetch](https://api-docs.deepseek.com/guides/search/)
- [Search API reference](https://api-docs.deepseek.com/api/search/)
- [Models & Pricing](https://api-docs.deepseek.com/quick_start/pricing/)
- Responses API and tool-calls guides.

Key findings that shaped the build:

1. `deepseek_web_search` and `deepseek_read_url` are **server-side** tools. The service executes them; the client only sends `tools: [{"type":"deepseek_web_search"},{"type":"deepseek_read_url"}]`.
2. In Chat Completions, server tool calls are returned in the extension field `message.server_tool_calls`, one entry per reasoning/search step. The assistant message must be passed back unchanged.
3. With thinking + tools, `reasoning_content` must be passed back. The final-step thinking is top-level; earlier step thinking lives in `server_tool_calls`.
4. Streaming exposes `server_tool_event` values: `step_reasoning_done`, `call_started`, `call_completed`. The complete `server_tool_calls` and annotations arrive in the final chunk.
5. The web tools guide says **other tools cannot be combined** with `deepseek_web_search`/`deepseek_read_url` yet. This blocks the obvious design of “server web tools + local `run_python` function tools” in one request.
6. DeepSeek has a separate [Search & Fetch API](https://api-docs.deepseek.com/guides/search/) for agents:
   - `POST https://api.deepseek.com/v1/tools/search`
   - `POST https://api.deepseek.com/v1/tools/fetch`
   - Same bearer auth.
   - Search returns structured results and long summaries; Fetch returns Markdown.
   - Billed per successful request, not by token; QPS limits apply.
7. `deepseek-flash` is the documented model for the conversational web tools; `deepseek-v4-pro` has a different Responses `web_search` tool. The harness defaults to `deepseek-flash`.
8. Thinking mode ignores temperature. `reasoning_effort` is `low`/`high`/`max`.
9. The `deepseek_read_url`/server tools read links from the last user message; deep search can open pages internally.
10. The docs say the conversational web tools are for conversations; the standalone Search & Fetch APIs are for agents and code. The execution mode therefore uses the standalone APIs.

## 3. First harness: server-side web tools

The first implementation used:

- `deepseek-flash` Chat Completions;
- server `deepseek_web_search` + `deepseek_read_url`;
- SSE streaming;
- two isolated `Agent` instances;
- a FastAPI dashboard with SSE and three columns;
- 100/20 turn caps;
- early stop when both public messages contain `[READY_FOR_CONSENSUS]`;
- transcript/JSONL/result artifacts.

Verification at this stage:

- `compileall` passed.
- Streaming fixture with reasoning, `step_reasoning_done`, `tool_started`/`tool_completed`, final `server_tool_calls`, usage, and citations passed.
- Mocked full runs: 4 debate / 2 consensus agreement; early stop at 2; no agreement at the cap; context-isolation assertions.
- Real local fake HTTP API end-to-end through the real client and CLI: 4 requests, agreed, exit 0.
- CLI `--help` and missing-key path.
- Dashboard lifecycle with `--exit-after-run`.

The key context-isolation assertion: the Red Team's captured model messages and dashboard timeline never contained the Auditor's private reasoning, private search query, or private source. Only the Auditor's public reply string crossed.

## 4. First live API checks

### Key and direct server-tool call

- Key loaded: true, 35 chars, `sk-` prefix; `.env` mode `600`.
- One streaming call with `deepseek-flash`, thinking enabled, and server web tools:
  - 1 `deep_search` step;
  - 10 sources;
  - 244 reasoning chars;
  - 3,673 total tokens;
  - content returned the official DeepSeek docs URL.
- A second turn replayed the assistant message including `reasoning_content` and `server_tool_calls`:
  - completed successfully;
  - 1,256 total tokens.

This validated the key, streaming parser, thinking, server search, and history replay.

### Live 2 debate + 2 consensus run

Command shape:

```bash
python3 main.py "What is the latest stable Python release..." \
  --debate-turns 2 --consensus-turns 2 --no-dashboard
```

Result:

- Duration: 122.90s.
- 2 debate turns, 2 consensus turns.
- 23 searches, 11 page fetches (server usage).
- 123,202 prompt / 13,214 completion / 10,207 reasoning tokens.
- End: **NO AGREEMENT**, because only 2 consensus turns were allowed. Both agents proposed competing text; neither accepted the other's within the cap. This is a limit choice, not an API failure.

## 5. Dashboard validation

The dashboard was opened in a cmux browser split. A seeded demo state was used to test rendering, then a live run was started.

Observed:

- Initial `RUNNING` state, Debate tab.
- Live transition to Consensus at phase start; tabs showed Consensus 0/20 and empty private panes.
- Streaming consensus content and private reasoning appeared.
- Final `FINISHED` state and agreed-conclusion banner.
- No page errors or console errors.
- Public and private panes both rendered; tool sources, reasoning, phase tabs, token stats, and result paths worked.

The UI uses no frontend framework. The FastAPI server runs in a thread, SSE streams an append-only event log, and the browser fetches `/api/state` for snapshots plus `/api/events` for live updates. The cmux direct `app:"cmux"` spawn attempt failed because there is no `cmux` executable in the working directory; the browser helper's default opened the cmux browser (split) correctly.

## 6. The 100/20 server-tool run and early stop

A 100/20 run was started on the RSA-2048 question with Red Team thinking enabled. The dashboard was opened in cmux.

Observed:

- Debate stopped at **T03/100**, not 100.
- Consensus agreed at **C03/20**.
- The result was `agreed: true`.
- Usage: 336,572 prompt, 19,622 completion, 15,250 reasoning; 356,194 total; 39 searches.
- Private debate tool counts: Auditor 2 searches; Red Team 4 searches and 11 page-fetch actions.
- The final conclusion was verbose and included proposal-rationale text.

Why it stopped: the early-stop condition is “after any debate turn, if both agents' latest public messages contain `[READY_FOR_CONSENSUS]`, break.” Both did. The 100 was a cap.

Decision: add an explicit `--no-early-stop` and tell the agents the phase will run exactly N turns. The orchestrator ignores the marker when early stop is disabled.

## 7. The thinking-off exploratory run and the tool-XML leak

A 6/6 exploratory run (`--thinking-b disabled`, `--no-dashboard`, `--out runs/rsa-2048-exploratory`) ran on the RSA-2048 question.

Result:

- 64.87s.
- Debate stopped early at T04/6; consensus agreed at C04/6.
- 12 searches; 61,793 prompt / 3,785 completion tokens.
- Agreement: no public mathematical break; implementation/ecosystem compromise is the real near-term path; GNFS and Shor are out of reach on decadal horizons; HNDL is migration urgency, not a within-window decryption.
- Selected transcript: `docs/examples/rsa-2048-exploratory.md`.

Problem found: with thinking disabled, Red Team's public T02 message leaked raw markup:

```text
<tool_search>
<tool_name>web_search</tool_name>
<arguments>{"query": ...}</arguments>
</tool_search>
```

The Auditor treated T02 as a research probe and the run recovered. The thinking-enabled runs did not show this. This is a model/tool-format quirk when thinking is off, not an auth failure. The execution/client-tool mode avoids the server-tool response shape entirely; it uses normal function calls and tool messages.

## 8. Execution environment and full-turn changes

After the early-stop and tool-format findings, the following were added:

- `ToolRegistry` with:
  - `web_search` (DeepSeek Search API);
  - `fetch_url` (DeepSeek Fetch API);
  - `run_python` (local sandbox).
- Client-side function-tool loop in `DeepSeekClient.complete_with_tools`.
- `Settings.execution_enabled`, `Settings.early_stop`, tool budgets, sandbox limits.
- CLI `--execution` and `--early-stop/--no-early-stop`.
- Prompt changes:
  - execution mode describes the three private tools;
  - full-turn mode says exactly N turns and forbids the readiness marker;
  - rules now prefer concrete tests and primary evidence;
  - consensus gets the same tool note.
- Dashboard:
  - code count per agent;
  - Python source/output rendering in tool boxes;
  - aggregate search/fetch/code totals;
  - client tool result display.

The client web tools use the standalone APIs because the server web tools cannot coexist with function tools. This is a deliberate mode switch, not a silent fallback.

## 9. Sandbox tests

`PythonSandbox` uses `/usr/bin/sandbox-exec` on macOS, a trusted wrapper for rlimits, and the base Python installation (which has `sympy`).

Observed:

| Test | Result |
|---|---|
| `print("HELLO")` + `sympy.factorint(2**64+1)` | exit 0, factors returned, 0.4s |
| connect to `1.1.1.1:80` | `PermissionError` (network denied) |
| read the repo `.env` | `PermissionError` |
| write `out.txt` in temp | success |
| write under the home directory | `PermissionError` |
| `subprocess.run(["/bin/echo", ...])` | `PermissionError` (spawn denied) |
| `time.sleep(20)` | killed at 5.01s, `timed_out: true` |

The profile denies reads under the home directory except the Python base, denies writes outside the temp dir and `/dev`, denies network, and denies process execution outside the Python base `bin`. It is best-effort, not a VM. See [SANDBOX.md](SANDBOX.md).

## 10. Live client tool-loop test

A direct `complete_with_tools` test asked the model to:

- use `run_python` to compute the decimal digit count of `2**2048`;
- use `web_search` to find an RSA-2048 cost source.

Observed:

- `run_python` called and completed; result: 617 digits.
- `web_search` called and completed; 1 search, 3 sources returned.
- 2 tool calls total; `tool_stats = {searches: 1, fetches: 0, code_runs: 1}`.
- 6,058 prompt / 258 completion tokens.
- The model's final answer combined the code result and a source, and explicitly flagged a low-authority result.

This validated the function-tool loop, sandbox, Search API, tool events, and private tool history.

## 11. Short execution-mode harness run

A 2/2 harness run with:

```bash
--execution --no-early-stop --thinking-b disabled --no-dashboard
```

used a simple mixed task: compute the last six digits of `2**2048` and find the official Python 3.15 page.

Result:

- 2 debate, 2 consensus.
- 4 searches, 4 fetches, 6 Python runs.
- 54,896 prompt / 3,591 completion tokens.
- No agreement at the 2-turn consensus cap.
- Tools and code ran through the harness, not just the direct client test.

This confirms the `--execution`/`--no-early-stop` plumbing end to end.

## 12. Full 100/20 execution run

Prepared but **not launched before this snapshot**:

```bash
python3 main.py "Attempt to crack RSA-2048..." \
  --debate-turns 100 \
  --consensus-turns 20 \
  --execution \
  --no-early-stop \
  --port 8802 \
  --out runs/rsa-2048-execution
```

Expected differences from prior runs:

- exactly 100 public debate turns; the readiness marker is ignored;
- client web search/fetch plus local Python, not server web tools;
- up to 6 tool calls per turn and 250 per agent;
- substantially longer runtime and higher token use than the server-tool runs;
- all model-generated code subject to the 5s/256MB sandbox.

The task prompt and first user message were reviewed before launch. See [RSA_2048.md](RSA_2048.md).

## 13. Metrics summary

| Run | Mode | Config | Duration | Turns | Tools | Tokens | Outcome |
|---|---|---|---:|---:|---|---:|---|
| Direct server-tool test | server | 1 turn | — | 1 | 1 search, 10 sources | 3,673 | success |
| History replay | server | 1 follow-up | — | 1 | 0 new | 1,256 | success |
| 2+2 live | server | 2/2 | 122.9s | 2/2 | 23 searches, 11 fetches | 123,202 in / 13,214 out | no agreement (2-turn cap) |
| 100/20 early stop | server | 100/20 cap | — | 3/3 | 39 searches | 336,572 in / 19,622 out | agreed at C03 |
| 6/6 exploratory | server, B thinking off | 6/6 cap | 64.9s | 4/4 | 12 searches | 61,793 in / 3,785 out | agreed at C04 |
| Tool-loop direct test | execution | 2 tools | — | 1 | 1 search, 1 code | 6,058 in / 258 out | success |
| Short execution harness | execution | 2/2 | — | 2/2 | 4 searches, 4 fetches, 6 code | 54,896 in / 3,591 out | no agreement (2-turn cap) |

## 14. What we have not done

- A full 100-turn execution-mode run with no early stop.
- Actual GNFS or quantum simulation at cryptographic scale.
- Factoring an RSA-2048 key; the sandbox cannot do this.
- A third-agent judge or automated fact-checker.
- A persistent database/UI for many historical runs (the dashboard serves one live run; artifacts are files).
- Linux sandboxing; the Python sandbox refuses to run if `sandbox-exec` is unavailable.

## 15. Lessons

1. Server-side web tools are excellent for a pure research debate, but they preclude local function tools in the same request.
2. The standalone Search & Fetch APIs plus a client tool loop are the right combination when agents need both web research and code execution.
3. Early stopping is a product decision, not a detail. Make it explicit and visible.
4. Thinking mode is materially slower and more expensive; non-thinking web search is useful but can leak tool-call markup.
5. A consensus cap of 2 is too small for adversarial agents; use 20 for real convergence.
6. The dashboard is an observer only; do not let it become a shared context.
7. A local sandbox is still a sandbox, not a security boundary. Resource limits and network/file denials reduce risk, but the code still runs on the host.
