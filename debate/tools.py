from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Callable

from .config import Settings
from .execution import PythonSandbox


class ToolError(RuntimeError):
    pass


@dataclass
class ToolOutcome:
    text: str
    type: str
    kind: str
    action: dict[str, Any]
    category: str
    status: str = "completed"
    sources: list[dict[str, Any]] = field(default_factory=list)
    page: dict[str, Any] | None = None
    output: str | None = None
    error: dict[str, Any] | None = None


class ToolRegistry:
    """Client-side research and execution tools.

    These are declared as normal Chat Completions function tools, so they can
    coexist with one another. Web calls use DeepSeek's standalone Search and
    Fetch APIs; execution uses the local capped Python sandbox.
    """

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._base = settings.base_url.rstrip("/")
        self._sandbox = (
            PythonSandbox(
                timeout=settings.exec_timeout,
                memory_mb=settings.exec_memory_mb,
                output_chars=settings.exec_output_chars,
                script_chars=settings.exec_script_chars,
            )
            if settings.execution_enabled
            else None
        )

    def _tool_url(self, name: str) -> str:
        if self._base.endswith("/v1"):
            return f"{self._base}/tools/{name}"
        return f"{self._base}/v1/tools/{name}"

    @property
    def schemas(self) -> list[dict[str, Any]]:
        tools: list[dict[str, Any]] = [
            {
                "type": "function",
                "function": {
                    "name": "web_search",
                    "description": (
                        "Search the public web through DeepSeek Search. Use for "
                        "primary papers, standards, benchmarks, vulnerability "
                        "reports, and cost estimates. Returns titles, URLs, dates, "
                        "and summaries."
                    ),
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "query": {
                                "type": "string",
                                "description": "Search query, 1-128 characters.",
                            },
                            "max_results": {
                                "type": "integer",
                                "minimum": 1,
                                "maximum": 10,
                            },
                        },
                        "required": ["query"],
                        "additionalProperties": False,
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "fetch_url",
                    "description": (
                        "Fetch one public http(s) page through DeepSeek Fetch and "
                        "return it as Markdown. Use for primary sources; output is "
                        "truncated."
                    ),
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "url": {
                                "type": "string",
                                "description": "Absolute http(s) URL.",
                            }
                        },
                        "required": ["url"],
                        "additionalProperties": False,
                    },
                },
            },
        ]
        if self._sandbox is not None:
            tools.append(
                {
                    "type": "function",
                    "function": {
                        "name": "run_python",
                        "description": (
                            "Run a small Python 3.11 script on the local machine. "
                            "Network is disabled, reads outside the sandbox are "
                            "blocked, writes are limited to a temporary directory, "
                            f"CPU time is limited to {self.settings.exec_timeout}s "
                            f"and memory to {self.settings.exec_memory_mb} MB. "
                            "sympy is available. Use it for small experiments, "
                            "math checks, and scaling measurements, not long jobs."
                        ),
                        "parameters": {
                            "type": "object",
                            "properties": {
                                "code": {
                                    "type": "string",
                                    "description": (
                                        "Python source. Print results. No network. "
                                        "Keep it short."
                                    ),
                                }
                            },
                            "required": ["code"],
                            "additionalProperties": False,
                        },
                    },
                }
            )
        return tools

    def _http_json(
        self, url: str, payload: dict[str, Any], timeout: int = 40
    ) -> dict[str, Any]:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers = {
            "Authorization": f"Bearer {self.settings.api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "adversarial-debate/1.0",
        }
        last_error: Exception | None = None
        for attempt in range(3):
            request = urllib.request.Request(
                url, data=body, method="POST", headers=headers
            )
            try:
                with urllib.request.urlopen(request, timeout=timeout) as response:
                    raw = response.read()
                parsed = json.loads(raw.decode("utf-8", "replace"))
                if parsed.get("error"):
                    raise ToolError(str(parsed["error"])[:1000])
                return parsed
            except urllib.error.HTTPError as exc:
                detail = exc.read().decode("utf-8", "replace")[:1000]
                last_error = ToolError(f"HTTP {exc.code}: {detail}")
                if exc.code in {408, 429, 500, 502, 503, 504} and attempt < 2:
                    time.sleep(1 + attempt)
                    continue
                raise last_error from exc
            except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
                last_error = ToolError(f"request failed: {exc}")
                if attempt < 2:
                    time.sleep(1 + attempt)
                    continue
                raise last_error from exc
        raise last_error or ToolError("request failed")

    def _search(self, query: str, max_results: int) -> ToolOutcome:
        query = query.strip()
        if not query:
            raise ToolError("query is empty")
        if len(query) > 128:
            query = query[:128]
        count = max(1, min(10, int(max_results or self.settings.search_results)))
        data = self._http_json(
            self._tool_url("search"),
            {"query": query, "count": count, "need_content": False},
        )
        results = data.get("results") or []
        sources: list[dict[str, Any]] = []
        lines = [f"Search results for: {query}", ""]
        for index, item in enumerate(results[:count], 1):
            title = item.get("title") or item.get("url") or "untitled"
            url = item.get("url") or ""
            summary = item.get("summary") or item.get("snippet") or ""
            site = item.get("site_name") or ""
            date = item.get("date") or ""
            sources.append(
                {
                    "title": title,
                    "url": url,
                    "snippet": item.get("snippet") or "",
                    "summary": summary,
                    "site_name": site,
                    "date": date,
                    "authority": item.get("authority"),
                }
            )
            lines.append(f"{index}. {title}")
            lines.append(f"   URL: {url}")
            meta = " | ".join(part for part in (site, date) if part)
            if meta:
                lines.append(f"   {meta}")
            if summary:
                lines.append(f"   {summary}")
            lines.append("")
        if not results:
            lines.append("No results returned.")
        text = "\n".join(lines).strip()
        return ToolOutcome(
            text=text,
            type="web_search",
            kind="search",
            action={"type": "search", "queries": [query]},
            category="search",
            sources=sources,
        )

    def _fetch(self, url: str) -> ToolOutcome:
        url = url.strip()
        parsed = urllib.parse.urlsplit(url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ToolError("url must be an absolute http(s) URL")
        if len(url) > 8192:
            raise ToolError("url is too long")
        data = self._http_json(self._tool_url("fetch"), {"url": url})
        title = data.get("title") or ""
        content = data.get("content") or ""
        full_text = f"Title: {title or '(untitled)'}\nURL: {url}\n\n{content}"
        truncated = len(full_text) > self.settings.fetch_chars
        if truncated:
            full_text = (
                full_text[: self.settings.fetch_chars]
                + "\n\n...[page content truncated]"
            )
        return ToolOutcome(
            text=full_text,
            type="fetch_url",
            kind="read_link",
            action={"type": "read_link", "url": url},
            category="fetch",
            page={"url": url, "title": title},
            output=content[:2000] if content else "(no page text)",
        )

    def _python(self, code: str) -> ToolOutcome:
        if self._sandbox is None:
            raise ToolError("Python execution is not enabled")
        result = self._sandbox.run(code)
        status = (
            "completed"
            if result.exit_code == 0 and not result.timed_out
            else "failed"
        )
        return ToolOutcome(
            text=result.output,
            type="run_python",
            kind="code",
            action={"type": "run_python", "code": code},
            category="code",
            status=status,
            output=result.output,
            error=None
            if status == "completed"
            else {"code": "nonzero_exit" if not result.timed_out else "timeout"},
        )

    def execute(
        self,
        name: str,
        arguments: str | dict[str, Any] | None,
        *,
        call_id: str,
        step: int,
        on_event: Callable[[dict[str, Any]], None] | None = None,
    ) -> ToolOutcome:
        if isinstance(arguments, str):
            try:
                parsed_args = json.loads(arguments or "{}")
            except json.JSONDecodeError as exc:
                raise ToolError(f"invalid tool arguments JSON: {exc}") from exc
        else:
            parsed_args = arguments or {}
        if not isinstance(parsed_args, dict):
            raise ToolError("tool arguments must be a JSON object")

        if name == "web_search":
            action = {
                "type": "search",
                "queries": [str(parsed_args.get("query") or "").strip()],
            }
            type_name, kind = "web_search", "search"
        elif name == "fetch_url":
            action = {
                "type": "read_link",
                "url": str(parsed_args.get("url") or "").strip(),
            }
            type_name, kind = "fetch_url", "read_link"
        elif name == "run_python":
            action = {
                "type": "run_python",
                "code": str(parsed_args.get("code") or ""),
            }
            type_name, kind = "run_python", "code"
        else:
            raise ToolError(f"unknown tool: {name}")

        started_call = {
            "id": call_id,
            "type": type_name,
            "kind": kind,
            "action": action,
            "status": "running",
        }
        if on_event:
            on_event(
                {
                    "type": "tool_started",
                    "step": step,
                    "call": started_call,
                }
            )

        try:
            if name == "web_search":
                outcome = self._search(
                    str(parsed_args.get("query") or ""),
                    int(parsed_args.get("max_results") or self.settings.search_results),
                )
            elif name == "fetch_url":
                outcome = self._fetch(str(parsed_args.get("url") or ""))
            else:
                outcome = self._python(str(parsed_args.get("code") or ""))
        except Exception as exc:
            outcome = ToolOutcome(
                text=f"ERROR: {type(exc).__name__}: {exc}",
                type=type_name,
                kind=kind,
                action=action,
                category={"web_search": "search", "fetch_url": "fetch"}.get(
                    name, "code"
                ),
                status="failed",
                error={"code": type(exc).__name__},
                output=str(exc),
            )

        completed_call = {
            "id": call_id,
            "type": outcome.type,
            "kind": outcome.kind,
            "action": outcome.action,
            "status": outcome.status,
            "sources": outcome.sources,
            "page": outcome.page,
            "output": outcome.output,
            "error": outcome.error,
        }
        if on_event:
            on_event(
                {
                    "type": "tool_completed",
                    "step": step,
                    "call": completed_call,
                }
            )
        return outcome
