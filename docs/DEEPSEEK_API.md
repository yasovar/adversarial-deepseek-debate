# DeepSeek API Notes

This is the API surface the harness relies on, based on the DeepSeek documentation as read on 2026-12-02. API behavior and pricing can change; check the official docs before a production run.

## Models and base URL

- Default model: **`deepseek-flash`**.
- Other documented model: `deepseek-v4-pro`.
- OpenAI-compatible base URL: `https://api.deepseek.com`.
- Auth: `Authorization: Bearer <DEEPSEEK_API_KEY>`.
- The harness uses Chat Completions for both modes:
  - `POST /chat/completions` (server-tool mode)
  - `POST /chat/completions` with client `tools` (execution mode)

Current docs list a 1M context and up to 384K output tokens. `deepseek-flash` is the documented model for the `deepseek_web_search` / `deepseek_read_url` server tools. `deepseek-v4-pro` instead documents a Responses API `web_search` tool; the harness does not use that path.

Links:

- [Models & Pricing](https://api-docs.deepseek.com/quick_start/pricing/)
- [Chat Completions](https://api-docs.deepseek.com/api/create-chat-completion/)

## Thinking mode

Request control:

```json
"thinking": {"type": "enabled"}
```

or

```json
"thinking": {"type": "disabled"}
```

- Thinking enabled is the default when `thinking` is omitted.
- `reasoning_effort` accepts `low`, `high`, `max` (compat aliases map to these).
- Temperature has no effect in thinking mode.
- The model returns `reasoning_content` alongside `content`.
- With **tools present**, `reasoning_content` must be passed back on subsequent requests or the API returns 400.
- Without tools it is ignored if passed back.
- For server web tools, the assistant message's top-level `reasoning_content` is the final step's thinking; earlier step thinking is inside `server_tool_calls`.

Source: [Thinking Mode](https://api-docs.deepseek.com/guides/thinking_mode/).

## Server web tools

Declare:

```json
"model": "deepseek-flash",
"tools": [
  {"type": "deepseek_web_search"},
  {"type": "deepseek_read_url"}
],
"thinking": {"type": "disabled"},
"messages": [{"role": "user", "content": "..."}]
```

Behavior:

- The **service** decides when to search/read and executes the tools.
- With thinking disabled, `deepseek_web_search` is ordinary web search and generally answers with citations.
- With thinking enabled, it becomes deep thinking search: search, open pages, find-in-page, up to roughly 20 tool calls in one response.
- `deepseek_read_url` reads links found in the **last user message**.
- `tool_choice` cannot name these tools; `required` is treated as `auto`.
- Other tools cannot currently be declared together with these server tools.
- For deep search, page opens are part of `deepseek_web_search`; this is different from URL reading.

### Response shape

```json
{
  "role": "assistant",
  "content": "Answer ...",
  "reasoning_content": "last-step thinking ...",
  "annotations": [
    {
      "type": "url_citation",
      "url_citation": {
        "url": "https://example.com",
        "title": "...",
        "start_index": 0,
        "end_index": 21
      }
    }
  ],
  "server_tool_calls": [
    {
      "index": 0,
      "reasoning_content": "",
      "calls": [
        {
          "index": 0,
          "id": "srvtoolu_...",
          "type": "deepseek_web_search",
          "kind": "search",
          "action": {"type": "search", "queries": ["..."]},
          "status": "completed",
          "sources": [
            {
              "type": "url",
              "url": "https://example.com",
              "title": "...",
              "snippet": "...",
              "site_name": "...",
              "published_at": "..."
            }
          ]
        }
      ]
    }
  ]
}
```

Call `kind` values include `search`, `deep_search`, `read_link`, `image_search`, `deep_image_search`. `action` can be:

- `{"type": "search", "queries": [...]}`
- `{"type": "open_page", "url": "..."}`
- `{"type": "find_in_page", "url": "...", "pattern": "..."}`
- `{"type": "read_link", "url": "..."}`

Read-link calls may carry an encrypted `signature` that restores the page on later turns.

### Streaming

`server_tool_event` is an extension field of the choice:

| Event | Payload |
|---|---|
| `step_reasoning_done` | `step` |
| `call_started` | `step`, complete `call` with `action` |
| `call_completed` | `step`, `call` with `status`, `sources`/`page`/`error`, no `signature` |

The final chunk's `delta` contains the complete `server_tool_calls` and `annotations`. The harness's parser captures those, emits dashboard events, and appends the assistant message to the private history.

### Multi-turn rules

- Pass the assistant message back with `server_tool_calls` unchanged.
- Preserve `kind` and `signature`.
- Do not strip `reasoning_content` when tools are present.
- If a framework drops `server_tool_calls`, the request can still succeed but earlier read pages are not restored.
- Search results and earlier tool thinking are not re-added to context; only the answer text is, unless the tool blocks are passed back.

Source: [Web Tools](https://api-docs.deepseek.com/guides/web_tools/).

## Standalone Search & Fetch API

Used by execution mode. These are raw JSON endpoints, authenticated with the same key.

| API | Endpoint |
|---|---|
| Search | `POST https://api.deepseek.com/v1/tools/search` |
| Fetch | `POST https://api.deepseek.com/v1/tools/fetch` |

### Search request

```json
{
  "query": "RSA-2048 GNFS cost",
  "count": 6,
  "need_content": false
}
```

Fields:

- `query` 1–128 chars; supports `site:`, `-site:`, quoted phrases, `lang:`, `after:`, `before:`.
- `count` 1–50, default 10.
- `ori_question` optional context.
- `localization` optional IP.
- `need_content` optional page content in `content`.

Response:

```json
{
  "results": [
    {
      "rerank_score": 2.4,
      "title": "...",
      "url": "https://...",
      "snippet": "...",
      "summary": "...",
      "content": "",
      "site_name": "...",
      "site_icon": "...",
      "date": "2026-01-02T03:04:05+00:00",
      "authority": 3
    }
  ]
}
```

The harness formats title, URL, site/date, and summary for the model. The dashboard receives a `sources` array.

### Fetch request

```json
{"url": "https://example.com/article"}
```

Response:

```json
{"title": "Example", "content": "# Markdown page ..."}
```

The harness truncates the Markdown to `FETCH_CHARS` (default 6000) before returning it to the agent. The dashboard shows a 2000-character preview.

### Errors, limits, billing

- Errors use OpenAI-style JSON.
- 400 invalid request; 401 auth; 402 balance; 403 fetch security policy; 404 unusable page; 408 timeout; 413 too large; 429 QPS; 5xx server.
- Search QPS: 100; Fetch QPS: 25, with per-domain Fetch limits.
- Search/Fetch are billed per **successful** request: $0.75 per 1,000 each (as documented).
- A search with no results is not billed; failed fetches are not billed.
- Server-side web tools are not billed per request as of the documented November 18, 2026 pricing, but the returned content is billed as model tokens.

Source: [Search & Fetch](https://api-docs.deepseek.com/guides/search/), [Search API](https://api-docs.deepseek.com/api/search/).

## Client function tools (execution mode)

The harness sends normal function schemas:

```json
{
  "type": "function",
  "function": {
    "name": "run_python",
    "description": "...",
    "parameters": {
      "type": "object",
      "properties": {"code": {"type": "string"}},
      "required": ["code"],
      "additionalProperties": false
    }
  }
}
```

The model returns:

```json
{
  "role": "assistant",
  "content": "",
  "reasoning_content": "...",
  "tool_calls": [
    {
      "id": "call_...",
      "type": "function",
      "function": {
        "name": "web_search",
        "arguments": "{\"query\":\"...\"}"
      }
    }
  ]
}
```

The harness must:

1. append the assistant tool-call message (including `reasoning_content` in thinking mode);
2. execute each tool;
3. append a `role: "tool"` message with the matching `tool_call_id` and result text;
4. call the model again;
5. repeat until a final assistant message has no tool calls.

The final assistant message is appended to the private history. The client loop's total usage is summed across requests. The harness caps tool calls per turn/agent and appends an error tool result if the budget is exhausted.

## DeepSeek-specific gotchas observed

1. **Server tools cannot be mixed with client tools** in the same request. This forced the two-mode design.
2. **Thinking-off server-tool responses can leak tool-call markup.** One 6/6 run showed `<tool_search>` XML in the public content on a thinking-disabled turn. The other agent adapted and the run recovered. Thinking-enabled runs were clean. The execution/client-tool mode uses a different shape (real `tool_calls` and `tool` messages), so this specific leak does not apply there.
3. **With thinking + tools, do not drop `reasoning_content`.** The API can return 400.
4. **Deep search is slow and token-heavy.** A 2/2 run took 122.9s and 123k prompt tokens with 23 searches and 11 fetches. A 100-turn run with Red Team thinking on will be long and expensive.
5. **Two consensus turns are too few** for adversarial agents to converge; the default 20 is deliberate.
6. **Server tool calls are not turns.** A single public turn can contain many internal searches/fetches.
7. **`deepseek_read_url` only reads the last user message.** Links buried in the system prompt or older turns are not considered for URL reading.
8. **The context is stateless.** Every request resends the full private history, including tool-call/tool-result messages. Context growth is the main long-run cost.

## Why the harness uses both modes

| Need | Server mode | Execution mode |
|---|---|---|
| DeepSeek server web search | yes | no (uses standalone Search/Fetch) |
| Local Python experiments | no | yes |
| Function tools in same request | no | yes |
| Streaming token deltas | yes | no (per-step events) |
| Setup | simplest | needs macOS sandbox for Python |

Server mode is the default for pure research. Execution mode is for genuine small experiments and is the mode used for the planned 100/20 “attempt to crack RSA-2048” run.
