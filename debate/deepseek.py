from __future__ import annotations

import http.client
import json
import random
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Callable

SERVER_TOOLS: list[dict[str, str]] = [
    {"type": "deepseek_web_search"},
    {"type": "deepseek_read_url"},
]

EventCallback = Callable[[dict[str, Any]], None]


class DeepSeekError(RuntimeError):
    """A DeepSeek API or streaming failure."""


@dataclass
class Completion:
    message: dict[str, Any]
    usage: dict[str, Any] = field(default_factory=dict)
    finish_reason: str | None = None
    annotations: list[dict[str, Any]] = field(default_factory=list)
    tool_calls_used: int = 0
    tool_stats: dict[str, int] = field(default_factory=dict)


class DeepSeekClient:
    """Small stateless client for DeepSeek Chat Completions.

    The web tools are server-side DeepSeek extensions. Their calls and results
    arrive in `message.server_tool_calls`; the client does not execute them.
    """

    def __init__(
        self,
        api_key: str,
        base_url: str = "https://api.deepseek.com",
        timeout: int = 300,
    ) -> None:
        self._api_key = api_key
        self._url = base_url.rstrip("/") + "/chat/completions"
        self._timeout = timeout

    def build_payload(
        self,
        *,
        model: str,
        messages: list[dict[str, Any]],
        thinking: bool,
        temperature: float,
        max_tokens: int,
        stream: bool,
        reasoning_effort: str = "high",
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "stream": stream,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "thinking": {"type": "enabled" if thinking else "disabled"},
            "tools": SERVER_TOOLS,
        }
        if thinking:
            payload["reasoning_effort"] = reasoning_effort
        return payload

    def complete(
        self,
        *,
        model: str,
        messages: list[dict[str, Any]],
        thinking: bool,
        temperature: float,
        max_tokens: int,
        stream: bool = True,
        reasoning_effort: str = "high",
        on_event: EventCallback | None = None,
    ) -> Completion:
        payload = self.build_payload(
            model=model,
            messages=messages,
            thinking=thinking,
            temperature=temperature,
            max_tokens=max_tokens,
            stream=stream,
            reasoning_effort=reasoning_effort,
        )
        if stream:
            response = self._open(payload)
            return self.parse_stream(response, on_event=on_event)
        return self._complete_once(payload)

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "adversarial-debate/1.0",
        }

    def _open(self, payload: dict[str, Any]) -> Any:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        last_error: DeepSeekError | None = None
        for attempt in range(3):
            request = urllib.request.Request(
                self._url,
                data=body,
                method="POST",
                headers=self._headers(),
            )
            try:
                return urllib.request.urlopen(request, timeout=self._timeout)
            except urllib.error.HTTPError as exc:
                detail = exc.read().decode("utf-8", "replace")[:1200]
                last_error = DeepSeekError(f"DeepSeek API {exc.code}: {detail}")
                if exc.code in {408, 409, 429, 500, 502, 503, 504} and attempt < 2:
                    time.sleep((2**attempt) + random.random())
                    continue
                raise last_error from exc
            except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as exc:
                last_error = DeepSeekError(f"DeepSeek request failed: {exc}")
                if attempt < 2:
                    time.sleep((2**attempt) + random.random())
                    continue
                raise last_error from exc
        raise last_error or DeepSeekError("DeepSeek request failed")

    def _request_message(
        self, payload: dict[str, Any]
    ) -> tuple[dict[str, Any], dict[str, Any], str | None]:
        response = self._open(payload)
        try:
            with response:
                raw = response.read()
        except (OSError, TimeoutError, http.client.HTTPException) as exc:
            raise DeepSeekError(f"DeepSeek response read failed: {exc}") from exc
        try:
            parsed = json.loads(raw.decode("utf-8", "replace"))
        except json.JSONDecodeError as exc:
            raise DeepSeekError(f"DeepSeek returned invalid JSON: {raw[:300]!r}") from exc
        if parsed.get("error") and not parsed.get("choices"):
            raise DeepSeekError(f"DeepSeek error: {parsed['error']}")
        choices = parsed.get("choices") or []
        if not choices:
            raise DeepSeekError(f"DeepSeek returned no choices: {str(parsed)[:500]}")
        message = choices[0].get("message")
        if not isinstance(message, dict):
            raise DeepSeekError(f"DeepSeek returned an invalid message: {str(parsed)[:500]}")
        return message, parsed.get("usage") or {}, choices[0].get("finish_reason")

    def _complete_once(self, payload: dict[str, Any]) -> Completion:
        message, usage, finish_reason = self._request_message(payload)
        return Completion(
            message=self._clean_message(message),
            usage=usage,
            finish_reason=finish_reason,
            annotations=message.get("annotations") or [],
        )

    @staticmethod
    def _sum_usage(total: dict[str, Any], usage: dict[str, Any]) -> None:
        for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
            total[key] = int(total.get(key) or 0) + int(usage.get(key) or 0)
        details = usage.get("prompt_tokens_details") or {}
        total_details = total.setdefault("prompt_tokens_details", {})
        total_details["cached_tokens"] = int(
            total_details.get("cached_tokens") or 0
        ) + int(
            details.get("cached_tokens")
            or usage.get("prompt_cache_hit_tokens")
            or 0
        )
        completion_details = usage.get("completion_tokens_details") or {}
        total_completion = total.setdefault("completion_tokens_details", {})
        total_completion["reasoning_tokens"] = int(
            total_completion.get("reasoning_tokens") or 0
        ) + int(completion_details.get("reasoning_tokens") or 0)

    def complete_with_tools(
        self,
        *,
        model: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        execute_tool: Callable[..., Any],
        thinking: bool,
        temperature: float,
        max_tokens: int,
        reasoning_effort: str = "high",
        max_tool_calls_per_turn: int = 6,
        max_tool_calls: int = 250,
        on_event: EventCallback | None = None,
    ) -> Completion:
        """Run a client-side function-tool loop and return the final message.

        The loop appends assistant tool-call messages and tool results to
        `messages`; the final assistant message is also appended. The caller
        must not append it again.
        """
        total_usage: dict[str, Any] = {}
        stats = {"searches": 0, "fetches": 0, "code_runs": 0}
        used = 0
        step = 0
        active_tools = list(tools) if tools and max_tool_calls > 0 else None
        iteration_limit = max(8, max_tool_calls_per_turn + 4)

        for _ in range(iteration_limit):
            payload: dict[str, Any] = {
                "model": model,
                "messages": messages,
                "max_tokens": max_tokens,
                "temperature": temperature,
                "thinking": {
                    "type": "enabled" if thinking else "disabled"
                },
            }
            if thinking:
                payload["reasoning_effort"] = reasoning_effort
            if active_tools and used < max_tool_calls:
                payload["tools"] = active_tools

            message, usage, finish_reason = self._request_message(payload)
            self._sum_usage(total_usage, usage)
            reasoning = message.get("reasoning_content") or ""
            content = message.get("content") or ""
            tool_calls = message.get("tool_calls") or []

            if reasoning:
                self._emit(
                    on_event,
                    {
                        "type": "delta",
                        "kind": "reasoning",
                        "text": reasoning + "\n\n",
                    },
                )

            assistant: dict[str, Any] = {
                "role": "assistant",
                "content": content,
            }
            if reasoning:
                assistant["reasoning_content"] = reasoning
            if tool_calls:
                assistant["tool_calls"] = tool_calls
            messages.append(assistant)

            if not tool_calls:
                if content:
                    self._emit(
                        on_event,
                        {"type": "delta", "kind": "content", "text": content},
                    )
                return Completion(
                    message=assistant,
                    usage=total_usage,
                    finish_reason=finish_reason,
                    annotations=[],
                    tool_calls_used=used,
                    tool_stats=stats,
                )

            for call_index, call in enumerate(tool_calls):
                function = call.get("function") or {}
                name = str(function.get("name") or "")
                arguments = function.get("arguments") or "{}"
                call_id = call.get("id") or f"call_{step}_{call_index}"
                if used >= max_tool_calls_per_turn or used >= max_tool_calls:
                    result_text = (
                        "ERROR: tool budget exhausted for this turn; "
                        "answer without further tools."
                    )
                else:
                    try:
                        outcome = execute_tool(
                            name,
                            arguments,
                            call_id=call_id,
                            step=step,
                            on_event=on_event,
                        )
                        result_text = outcome.text
                        category = getattr(outcome, "category", "")
                        if category == "search":
                            stats["searches"] += 1
                        elif category == "fetch":
                            stats["fetches"] += 1
                        elif category == "code":
                            stats["code_runs"] += 1
                        used += 1
                    except Exception as exc:
                        result_text = (
                            f"ERROR: tool execution failed: "
                            f"{type(exc).__name__}: {exc}"
                        )
                        used += 1
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call_id,
                        "content": result_text,
                    }
                )

            step += 1
            if used >= max_tool_calls_per_turn or used >= max_tool_calls:
                active_tools = None

        raise DeepSeekError("tool loop exceeded its iteration budget without a final answer")

    @staticmethod
    def _clean_message(message: dict[str, Any]) -> dict[str, Any]:
        cleaned: dict[str, Any] = {
            "role": "assistant",
            "content": message.get("content") or "",
        }
        reasoning = message.get("reasoning_content")
        if reasoning:
            cleaned["reasoning_content"] = reasoning
        server_tool_calls = message.get("server_tool_calls")
        if server_tool_calls:
            # Pass the server tool calls back unchanged on the next request.
            cleaned["server_tool_calls"] = server_tool_calls
        return cleaned

    @staticmethod
    def _emit(callback: EventCallback | None, event: dict[str, Any]) -> None:
        if callback is not None:
            callback(event)

    @classmethod
    def parse_stream(
        cls,
        lines: Any,
        *,
        on_event: EventCallback | None = None,
    ) -> Completion:
        """Consume Chat Completions SSE lines and assemble the assistant message."""
        content_parts: list[str] = []
        reasoning_parts: list[str] = []
        reasoning_boundary = 0
        server_tool_calls: list[dict[str, Any]] = []
        annotations: list[dict[str, Any]] = []
        usage: dict[str, Any] = {}
        finish_reason: str | None = None

        try:
            for raw_line in lines:
                if isinstance(raw_line, bytes):
                    line = raw_line.decode("utf-8", "replace").strip()
                else:
                    line = str(raw_line).strip()
                if not line or line.startswith(":"):
                    continue
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                try:
                    chunk = json.loads(data)
                except json.JSONDecodeError as exc:
                    raise DeepSeekError(f"Invalid streaming JSON: {data[:300]}") from exc
                if chunk.get("error") and not chunk.get("choices"):
                    raise DeepSeekError(f"DeepSeek stream error: {chunk['error']}")

                if chunk.get("usage"):
                    usage = chunk["usage"]
                choices = chunk.get("choices") or []
                if not choices:
                    continue
                choice = choices[0]
                delta = choice.get("delta") or {}

                reasoning = delta.get("reasoning_content")
                if reasoning:
                    reasoning_parts.append(reasoning)
                    cls._emit(
                        on_event,
                        {"type": "delta", "kind": "reasoning", "text": reasoning},
                    )

                content = delta.get("content")
                if content:
                    content_parts.append(content)
                    cls._emit(
                        on_event,
                        {"type": "delta", "kind": "content", "text": content},
                    )

                tool_event = choice.get("server_tool_event")
                if tool_event:
                    event_type = tool_event.get("type")
                    if event_type == "step_reasoning_done":
                        # Thinking streamed before this event belongs to the
                        # completed step. Only thinking after the last boundary
                        # is the top-level reasoning_content of the final step.
                        reasoning_boundary = len(reasoning_parts)
                        cls._emit(
                            on_event,
                            {"type": "reasoning_done", "step": tool_event.get("step")},
                        )
                    elif event_type == "call_started":
                        cls._emit(
                            on_event,
                            {
                                "type": "tool_started",
                                "step": tool_event.get("step"),
                                "call": tool_event.get("call") or {},
                            },
                        )
                    elif event_type == "call_completed":
                        cls._emit(
                            on_event,
                            {
                                "type": "tool_completed",
                                "step": tool_event.get("step"),
                                "call": tool_event.get("call") or {},
                            },
                        )

                if choice.get("finish_reason"):
                    finish_reason = choice["finish_reason"]
                    message_extra = choice.get("message") or {}
                    server_tool_calls = (
                        delta.get("server_tool_calls")
                        or message_extra.get("server_tool_calls")
                        or server_tool_calls
                    )
                    annotations = (
                        delta.get("annotations")
                        or message_extra.get("annotations")
                        or annotations
                    )
                    break
        except DeepSeekError:
            raise
        except (OSError, TimeoutError, http.client.HTTPException) as exc:
            raise DeepSeekError(f"DeepSeek stream interrupted: {exc}") from exc

        if finish_reason is None and not content_parts and not server_tool_calls:
            raise DeepSeekError("DeepSeek stream ended without a final chunk")

        message: dict[str, Any] = {
            "role": "assistant",
            "content": "".join(content_parts),
        }
        # The API puts only the final step's thinking in the top-level
        # reasoning_content; earlier steps live inside server_tool_calls. The
        # full streamed chain-of-thought is still delivered to the dashboard
        # through delta events.
        final_reasoning = "".join(reasoning_parts[reasoning_boundary:])
        if final_reasoning:
            message["reasoning_content"] = final_reasoning
        if server_tool_calls:
            message["server_tool_calls"] = server_tool_calls
        return Completion(
            message=message,
            usage=usage,
            finish_reason=finish_reason,
            annotations=annotations,
        )
