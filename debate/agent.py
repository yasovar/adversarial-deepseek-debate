from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from .config import Settings
from .deepseek import Completion, DeepSeekClient
from .tools import ToolRegistry

EventCallback = Callable[[dict[str, Any]], None]


@dataclass(frozen=True)
class AgentProfile:
    name: str
    model: str
    thinking: bool
    temperature: float
    mandate: str


class Agent:
    """One independent context. Nothing here is shared with the other agent."""

    def __init__(
        self,
        profile: AgentProfile,
        system_prompt: str,
        client: DeepSeekClient,
        settings: Settings,
        tools: ToolRegistry | None = None,
    ) -> None:
        self.profile = profile
        self.system_prompt = system_prompt
        self.client = client
        self.settings = settings
        self.tools = tools
        self.tool_calls_used = 0
        self.messages: list[dict[str, Any]] = [
            {"role": "system", "content": system_prompt}
        ]

    @property
    def name(self) -> str:
        return self.profile.name

    def respond(
        self,
        user_message: str,
        *,
        on_event: EventCallback | None = None,
    ) -> Completion:
        self.messages.append({"role": "user", "content": user_message})
        if self.settings.execution_enabled and self.tools is not None:
            completion = self.client.complete_with_tools(
                model=self.profile.model,
                messages=self.messages,
                tools=self.tools.schemas,
                execute_tool=self.tools.execute,
                thinking=self.profile.thinking,
                temperature=self.profile.temperature,
                max_tokens=self.settings.max_tokens,
                reasoning_effort=self.settings.reasoning_effort,
                max_tool_calls_per_turn=self.settings.max_tool_calls_per_turn,
                max_tool_calls=max(
                    0,
                    self.settings.max_tool_calls_per_agent
                    - self.tool_calls_used,
                ),
                on_event=on_event,
            )
            self.tool_calls_used += completion.tool_calls_used
            # complete_with_tools already appended the final assistant message
            # and every tool-call/tool-result pair to this context.
            return completion

        completion = self.client.complete(
            model=self.profile.model,
            messages=self.messages,
            thinking=self.profile.thinking,
            temperature=self.profile.temperature,
            max_tokens=self.settings.max_tokens,
            stream=self.settings.stream,
            reasoning_effort=self.settings.reasoning_effort,
            on_event=on_event,
        )
        # The assistant message intentionally contains only the fields the API
        # needs back: content, reasoning_content (thinking mode), and
        # server_tool_calls. Annotations are display-only and are omitted.
        self.messages.append(completion.message)
        return completion
