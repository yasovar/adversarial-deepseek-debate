from __future__ import annotations

import copy
import threading
import time
from typing import Any

READY_MARKER = "[READY_FOR_CONSENSUS]"


def _now() -> float:
    return time.time()


def flatten_server_tools(
    server_tool_calls: list[dict[str, Any]] | None,
) -> list[dict[str, Any]]:
    """Flatten DeepSeek's per-step server_tool_calls into display records."""
    tools: list[dict[str, Any]] = []
    for step in server_tool_calls or []:
        step_index = step.get("index")
        step_reasoning = step.get("reasoning_content") or ""
        for call in step.get("calls") or []:
            tools.append(
                {
                    "step": step_index,
                    "reasoning": step_reasoning,
                    "id": call.get("id"),
                    "type": call.get("type"),
                    "kind": call.get("kind"),
                    "action": copy.deepcopy(call.get("action") or {}),
                    "status": call.get("status"),
                    "sources": copy.deepcopy(call.get("sources") or []),
                    "page": copy.deepcopy(call.get("page")),
                    "output": call.get("output"),
                    "error": copy.deepcopy(call.get("error")),
                }
            )
    return tools


def _same_tool(left: dict[str, Any], right: dict[str, Any]) -> bool:
    left_id = left.get("id")
    right_id = right.get("id")
    if left_id and right_id:
        return left_id == right_id
    return (
        left.get("step") == right.get("step")
        and (left.get("action") or {}) == (right.get("action") or {})
    )


class DashboardState:
    """Mutable run state plus an append-only SSE event log.

    All methods are safe to call from the run thread while the HTTP server
    reads snapshots and events from another thread.
    """

    def __init__(self, enabled: bool = True) -> None:
        self.enabled = enabled
        self._lock = threading.RLock()
        self._seq = 0
        self._events: list[dict[str, Any]] = []
        self._data = self._empty_data()

    @staticmethod
    def _empty_data() -> dict[str, Any]:
        return {
            "meta": {},
            "status": "idle",
            "active_phase": None,
            "phases": {},
            "result": None,
            "error": None,
            "started_at": None,
            "finished_at": None,
            "usage": {
                "prompt_tokens": 0,
                "completion_tokens": 0,
                "total_tokens": 0,
                "cached_tokens": 0,
                "reasoning_tokens": 0,
                "searches": 0,
                "fetches": 0,
                "code_runs": 0,
            },
        }

    @property
    def last_seq(self) -> int:
        with self._lock:
            return self._seq

    @property
    def status(self) -> str:
        with self._lock:
            return str(self._data["status"])

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            data = copy.deepcopy(self._data)
            data["last_seq"] = self._seq
            return data

    def events_after(self, seq: int) -> list[dict[str, Any]]:
        with self._lock:
            if seq < 0:
                seq = 0
            if seq >= len(self._events):
                return []
            return copy.deepcopy(self._events[seq:])

    def _publish(self, event_type: str, payload: dict[str, Any]) -> None:
        if not self.enabled:
            return
        self._seq += 1
        self._events.append(
            {
                "seq": self._seq,
                "type": event_type,
                "payload": copy.deepcopy(payload),
                "at": _now(),
            }
        )

    def _phase(self, name: str) -> dict[str, Any] | None:
        return self._data["phases"].get(name)

    def begin_run(self, meta: dict[str, Any]) -> None:
        if not self.enabled:
            return
        with self._lock:
            self._seq = 0
            self._events = []
            self._data = self._empty_data()
            self._data["status"] = "running"
            self._data["meta"] = copy.deepcopy(meta)
            self._data["started_at"] = _now()
            self._publish("run_started", {"meta": copy.deepcopy(meta)})

    def begin_phase(self, phase: str, label: str, max_turns: int) -> None:
        if not self.enabled:
            return
        with self._lock:
            self._data["active_phase"] = phase
            self._data["phases"][phase] = {
                "label": label,
                "max_turns": max_turns,
                "status": "running",
                "agents": {},
                "public_turns": [],
                "started_at": _now(),
                "finished_at": None,
            }
            self._publish(
                "phase_started",
                {"phase": phase, "label": label, "max_turns": max_turns},
            )

    def register_agent(
        self,
        phase: str,
        name: str,
        *,
        model: str,
        thinking: bool,
        temperature: float,
        system_prompt: str,
    ) -> None:
        if not self.enabled:
            return
        with self._lock:
            phase_data = self._phase(phase)
            if phase_data is None:
                return
            phase_data["agents"][name] = {
                "name": name,
                "model": model,
                "thinking": thinking,
                "temperature": temperature,
                "system_prompt": system_prompt,
                "timeline": [],
                "turn_count": 0,
                "tool_count": 0,
                "search_count": 0,
                "fetch_count": 0,
                "code_count": 0,
            }
            self._publish(
                "agent_ready",
                {
                    "phase": phase,
                    "agent": name,
                    "model": model,
                    "thinking": thinking,
                    "system_prompt": system_prompt,
                },
            )

    def begin_turn(
        self,
        phase: str,
        index: int,
        agent: str,
        user_message: str,
    ) -> None:
        if not self.enabled:
            return
        with self._lock:
            phase_data = self._phase(phase)
            if phase_data is None or agent not in phase_data["agents"]:
                return
            agent_data = phase_data["agents"][agent]
            now = _now()
            agent_data["turn_count"] += 1
            agent_data["timeline"].append(
                {"kind": "user", "turn": index, "text": user_message, "at": now}
            )
            agent_data["timeline"].append(
                {
                    "kind": "assistant",
                    "turn": index,
                    "content": "",
                    "reasoning": "",
                    "reasoning_steps": [],
                    "tools": [],
                    "annotations": [],
                    "usage": {},
                    "status": "streaming",
                    "marker": None,
                    "ready": False,
                    "finish_reason": None,
                    "elapsed": None,
                    "started_at": now,
                }
            )
            phase_data["public_turns"].append(
                {
                    "index": index,
                    "agent": agent,
                    "phase": phase,
                    "content": "",
                    "annotations": [],
                    "status": "streaming",
                    "marker": None,
                    "ready": False,
                    "at": now,
                }
            )
            self._publish(
                "turn_started",
                {
                    "phase": phase,
                    "index": index,
                    "agent": agent,
                    "user_message": user_message,
                },
            )

    @staticmethod
    def _find_assistant(
        agent_data: dict[str, Any], index: int
    ) -> dict[str, Any] | None:
        for entry in reversed(agent_data["timeline"]):
            if entry.get("kind") == "assistant" and entry.get("turn") == index:
                return entry
        return None

    @staticmethod
    def _find_public(
        phase_data: dict[str, Any], index: int
    ) -> dict[str, Any] | None:
        for turn in reversed(phase_data["public_turns"]):
            if turn.get("index") == index:
                return turn
        return None

    def delta(self, phase: str, index: int, agent: str, kind: str, text: str) -> None:
        if not self.enabled or not text or kind not in {"content", "reasoning"}:
            return
        with self._lock:
            phase_data = self._phase(phase)
            if phase_data is None or agent not in phase_data["agents"]:
                return
            agent_data = phase_data["agents"][agent]
            entry = self._find_assistant(agent_data, index)
            if entry is None:
                return
            entry[kind] = (entry.get(kind) or "") + text
            if kind == "content":
                public_turn = self._find_public(phase_data, index)
                if public_turn is not None:
                    public_turn["content"] = (
                        public_turn.get("content") or ""
                    ) + text
            self._publish(
                "delta",
                {
                    "phase": phase,
                    "index": index,
                    "agent": agent,
                    "kind": kind,
                    "text": text,
                },
            )

    def reasoning_done(self, phase: str, index: int, agent: str, step: Any) -> None:
        if not self.enabled:
            return
        with self._lock:
            phase_data = self._phase(phase)
            if phase_data is None or agent not in phase_data["agents"]:
                return
            agent_data = phase_data["agents"][agent]
            entry = self._find_assistant(agent_data, index)
            if entry is not None:
                entry.setdefault("reasoning_steps", []).append(step)
            self._publish(
                "reasoning_done",
                {"phase": phase, "index": index, "agent": agent, "step": step},
            )

    def tool_started(
        self,
        phase: str,
        index: int,
        agent: str,
        step: Any,
        call: dict[str, Any],
    ) -> None:
        if not self.enabled:
            return
        with self._lock:
            phase_data = self._phase(phase)
            if phase_data is None or agent not in phase_data["agents"]:
                return
            agent_data = phase_data["agents"][agent]
            entry = self._find_assistant(agent_data, index)
            if entry is None:
                return
            tool = {
                "step": step,
                "reasoning": call.get("reasoning_content") or "",
                "id": call.get("id"),
                "type": call.get("type"),
                "kind": call.get("kind"),
                "action": copy.deepcopy(call.get("action") or {}),
                "status": call.get("status") or "running",
                "sources": copy.deepcopy(call.get("sources") or []),
                "page": copy.deepcopy(call.get("page")),
                "output": call.get("output"),
                "error": copy.deepcopy(call.get("error")),
            }
            existing = next(
                (item for item in entry["tools"] if _same_tool(item, tool)), None
            )
            if existing is None:
                entry["tools"].append(tool)
            else:
                existing.update(tool)
            self._recount_agent(agent_data)
            self._publish(
                "tool_started",
                {
                    "phase": phase,
                    "index": index,
                    "agent": agent,
                    "step": step,
                    "call": tool,
                },
            )

    def tool_completed(
        self,
        phase: str,
        index: int,
        agent: str,
        step: Any,
        call: dict[str, Any],
    ) -> None:
        if not self.enabled:
            return
        with self._lock:
            phase_data = self._phase(phase)
            if phase_data is None or agent not in phase_data["agents"]:
                return
            agent_data = phase_data["agents"][agent]
            entry = self._find_assistant(agent_data, index)
            if entry is None:
                return
            patch = {
                "step": step,
                "id": call.get("id"),
                "status": call.get("status") or "completed",
                "sources": copy.deepcopy(call.get("sources") or []),
                "page": copy.deepcopy(call.get("page")),
                "output": call.get("output"),
                "error": copy.deepcopy(call.get("error")),
            }
            if call.get("action"):
                patch["action"] = copy.deepcopy(call["action"])
            if call.get("type"):
                patch["type"] = call["type"]
            if call.get("kind"):
                patch["kind"] = call["kind"]
            candidates: list[dict[str, Any]] = []
            if patch["id"]:
                candidates = [
                    item
                    for item in entry["tools"]
                    if item.get("id") == patch["id"]
                ]
            if not candidates:
                candidates = [
                    item
                    for item in entry["tools"]
                    if item.get("step") == step
                    and item.get("status") == "running"
                ]
            if not candidates:
                candidates = [
                    item
                    for item in entry["tools"]
                    if item.get("step") == step
                    and item.get("type") == call.get("type")
                    and item.get("kind") == call.get("kind")
                ]
            existing = candidates[0] if candidates else None
            if existing is None:
                existing = {
                    "step": step,
                    "reasoning": call.get("reasoning_content") or "",
                    "id": call.get("id"),
                    "type": call.get("type"),
                    "kind": call.get("kind"),
                    "action": copy.deepcopy(call.get("action") or {}),
                    "status": call.get("status") or "completed",
                    "sources": copy.deepcopy(call.get("sources") or []),
                    "page": copy.deepcopy(call.get("page")),
                    "output": call.get("output"),
                    "error": copy.deepcopy(call.get("error")),
                }
                entry["tools"].append(existing)
            else:
                existing.update(patch)
            self._recount_agent(agent_data)
            self._publish(
                "tool_completed",
                {
                    "phase": phase,
                    "index": index,
                    "agent": agent,
                    "step": step,
                    "call": copy.deepcopy(existing),
                },
            )

    @staticmethod
    def _recount_agent(agent_data: dict[str, Any]) -> None:
        tools = [
            tool
            for entry in agent_data["timeline"]
            if entry.get("kind") == "assistant"
            for tool in entry.get("tools") or []
        ]
        agent_data["tool_count"] = len(tools)
        agent_data["search_count"] = sum(
            1
            for tool in tools
            if (tool.get("action") or {}).get("type") == "search"
        )
        agent_data["fetch_count"] = sum(
            1
            for tool in tools
            if (tool.get("action") or {}).get("type")
            in {"open_page", "find_in_page", "read_link"}
        )
        agent_data["code_count"] = sum(
            1
            for tool in tools
            if (tool.get("action") or {}).get("type") == "run_python"
        )

    def _add_usage(self, usage: dict[str, Any]) -> None:
        totals = self._data["usage"]
        totals["prompt_tokens"] += int(usage.get("prompt_tokens") or 0)
        totals["completion_tokens"] += int(usage.get("completion_tokens") or 0)
        totals["total_tokens"] += int(usage.get("total_tokens") or 0)
        details = usage.get("prompt_tokens_details") or {}
        totals["cached_tokens"] += int(
            details.get("cached_tokens")
            or usage.get("prompt_cache_hit_tokens")
            or 0
        )
        completion_details = usage.get("completion_tokens_details") or {}
        totals["reasoning_tokens"] += int(
            completion_details.get("reasoning_tokens") or 0
        )
        server = usage.get("server_tool_use") or {}
        totals["searches"] += int(server.get("tool_search") or 0)
        totals["fetches"] += int(server.get("tool_fetch") or 0)

    def complete_turn(
        self,
        phase: str,
        index: int,
        agent: str,
        *,
        message: dict[str, Any],
        content: str,
        annotations: list[dict[str, Any]],
        usage: dict[str, Any],
        finish_reason: str | None,
        elapsed: float,
        marker: str | None = None,
    ) -> None:
        if not self.enabled:
            return
        with self._lock:
            phase_data = self._phase(phase)
            if phase_data is None or agent not in phase_data["agents"]:
                return
            agent_data = phase_data["agents"][agent]
            entry = self._find_assistant(agent_data, index)
            if entry is None:
                return
            final_tools = flatten_server_tools(
                message.get("server_tool_calls") or []
            )
            if final_tools:
                entry["tools"] = final_tools
            reasoning = entry.get("reasoning") or ""
            if not reasoning:
                reasoning_parts: list[str] = []
                for step in message.get("server_tool_calls") or []:
                    step_reasoning = step.get("reasoning_content")
                    if step_reasoning:
                        reasoning_parts.append(step_reasoning)
                if message.get("reasoning_content"):
                    reasoning_parts.append(message["reasoning_content"])
                reasoning = "\n\n".join(reasoning_parts)
            ready = READY_MARKER.lower() in content.lower()
            entry.update(
                {
                    "content": content,
                    "reasoning": reasoning,
                    "annotations": copy.deepcopy(annotations),
                    "usage": copy.deepcopy(usage),
                    "status": "done",
                    "marker": marker,
                    "ready": ready,
                    "finish_reason": finish_reason,
                    "elapsed": elapsed,
                }
            )
            public_turn = self._find_public(phase_data, index)
            if public_turn is not None:
                public_turn.update(
                    {
                        "content": content,
                        "annotations": copy.deepcopy(annotations),
                        "status": "done",
                        "marker": marker,
                        "ready": ready,
                    }
                )
            self._recount_agent(agent_data)
            self._add_usage(usage)
            self._publish(
                "turn_completed",
                {
                    "phase": phase,
                    "index": index,
                    "agent": agent,
                    "content": content,
                    "reasoning": reasoning,
                    "tools": copy.deepcopy(entry["tools"]),
                    "annotations": copy.deepcopy(annotations),
                    "usage": copy.deepcopy(usage),
                    "finish_reason": finish_reason,
                    "elapsed": elapsed,
                    "marker": marker,
                    "ready": ready,
                },
            )

    def complete_phase(self, phase: str) -> None:
        if not self.enabled:
            return
        with self._lock:
            phase_data = self._phase(phase)
            if phase_data is None:
                return
            phase_data["status"] = "completed"
            phase_data["finished_at"] = _now()
            self._publish("phase_completed", {"phase": phase})

    def finish(self, result: dict[str, Any]) -> None:
        if not self.enabled:
            return
        with self._lock:
            self._data["status"] = "finished"
            self._data["result"] = copy.deepcopy(result)
            self._data["finished_at"] = _now()
            self._publish("run_completed", {"result": copy.deepcopy(result)})

    def fail(
        self,
        message: str,
        artifacts: dict[str, str] | None = None,
    ) -> None:
        if not self.enabled:
            return
        with self._lock:
            if self._data["status"] == "finished":
                return
            for phase_data in self._data["phases"].values():
                for public_turn in phase_data.get("public_turns") or []:
                    if public_turn.get("status") == "streaming":
                        public_turn["status"] = "error"
                for agent_data in (phase_data.get("agents") or {}).values():
                    for entry in agent_data.get("timeline") or []:
                        if (
                            entry.get("kind") == "assistant"
                            and entry.get("status") == "streaming"
                        ):
                            entry["status"] = "error"
            self._data["status"] = "error"
            self._data["error"] = message
            self._data["error_artifacts"] = copy.deepcopy(artifacts or {})
            self._data["finished_at"] = _now()
            self._publish(
                "run_error",
                {"message": message, "artifacts": copy.deepcopy(artifacts or {})},
            )
