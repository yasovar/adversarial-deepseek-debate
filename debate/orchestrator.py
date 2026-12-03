from __future__ import annotations

import json
import re
import secrets
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from dashboard.state import READY_MARKER, DashboardState

from .agent import Agent, AgentProfile
from .config import Settings
from .deepseek import Completion, DeepSeekClient
from .tools import ToolRegistry
from .prompts import (
    AUDITOR_MANDATE,
    RED_TEAM_MANDATE,
    consensus_opening,
    consensus_system_prompt,
    consensus_turn,
    debate_opening,
    debate_system_prompt,
    debate_turn,
)

_CONSENSUS_MARKER = re.compile(
    r"^[ \t]*(?:[-*][ \t]+)?(?:\*\*|__)?[ \t]*(AGREE|PROPOSE)\b"
    r"[^\S\n]*(?:\*\*|__)?[ \t]*:?[ \t]*(?:\*\*|__)?[ \t]*(.*)$",
    re.IGNORECASE | re.MULTILINE | re.DOTALL,
)


def parse_consensus(text: str) -> tuple[str, str]:
    """Return (PROPOSE|AGREE, body). Malformed replies become proposals."""
    match = _CONSENSUS_MARKER.search(text)
    if not match:
        return "PROPOSE", text.strip()
    return match.group(1).upper(), match.group(2).strip()


@dataclass
class Turn:
    index: int
    phase: str
    agent: str
    text: str
    kind: str | None = None
    annotations: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class RunResult:
    track_id: str
    topic: str
    agreed: bool
    conclusion: str | None
    final_proposal: str | None
    final_proposal_author: str | None
    debate_turns: int
    consensus_turns: int
    usage: dict[str, int]
    models: dict[str, str]
    transcript_path: Path
    result_path: Path

    def to_dict(self) -> dict[str, Any]:
        return {
            "track_id": self.track_id,
            "topic": self.topic,
            "status": "finished",
            "agreed": self.agreed,
            "conclusion": self.conclusion,
            "final_proposal": self.final_proposal,
            "final_proposal_author": self.final_proposal_author,
            "debate_turns": self.debate_turns,
            "consensus_turns": self.consensus_turns,
            "usage": self.usage,
            "models": self.models,
            "artifacts": {
                "run_dir": str(self.transcript_path.parent),
                "transcript": str(self.transcript_path),
                "result": str(self.result_path),
            },
        }


class DebateHarness:
    def __init__(
        self,
        settings: Settings,
        topic: str,
        client: DeepSeekClient,
        dashboard: DashboardState,
        log: Callable[[str], None] = print,
    ) -> None:
        self.settings = settings
        self.topic = topic.strip()
        self.client = client
        self.dashboard = dashboard
        self._log = log
        self.tools = (
            ToolRegistry(settings) if settings.execution_enabled else None
        )
        self.profiles = (
            AgentProfile(
                name="Auditor",
                model=settings.model_a,
                thinking=settings.thinking_a,
                temperature=settings.temperature_a,
                mandate=AUDITOR_MANDATE,
            ),
            AgentProfile(
                name="Red Team",
                model=settings.model_b,
                thinking=settings.thinking_b,
                temperature=settings.temperature_b,
                mandate=RED_TEAM_MANDATE,
            ),
        )
        self._usage: dict[str, int] = {
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
            "cached_tokens": 0,
            "reasoning_tokens": 0,
            "searches": 0,
            "fetches": 0,
            "code_runs": 0,
        }
        self._debate_turns: list[Turn] = []
        self._consensus_turns: list[Turn] = []
        self._track_id: str | None = None

    def run(self) -> RunResult:
        track_id = self._new_track_id()
        self._track_id = track_id
        meta = {
            "track_id": track_id,
            "topic": self.topic,
            "started_at": datetime.now().isoformat(timespec="seconds"),
            "stream": self.settings.stream,
            "reasoning_effort": self.settings.reasoning_effort,
            "limits": {
                "debate_turns": self.settings.debate_turns,
                "consensus_turns": self.settings.consensus_turns,
            },
            "agents": [
                {
                    "name": profile.name,
                    "model": profile.model,
                    "thinking": profile.thinking,
                    "temperature": profile.temperature,
                }
                for profile in self.profiles
            ],
        }
        self.dashboard.begin_run(meta)
        try:
            debate_turns = self._run_debate(track_id)
            consensus_turns, agreed, proposal, author = self._run_consensus(
                track_id, debate_turns
            )
            result = self._persist(
                track_id,
                debate_turns,
                consensus_turns,
                agreed,
                proposal,
                author,
            )
            self.dashboard.finish(result.to_dict())
            return result
        except KeyboardInterrupt:
            artifacts = self._persist_partial(track_id, "Interrupted by user")
            self.dashboard.fail("Interrupted by user", artifacts)
            raise
        except Exception as exc:
            artifacts = self._persist_partial(track_id, str(exc))
            self.dashboard.fail(str(exc), artifacts)
            raise

    def _new_track_id(self) -> str:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        for _ in range(20):
            track_id = f"TRACK-{stamp}-{secrets.token_hex(2).upper()}"
            if not (self.settings.out_dir / track_id).exists():
                return track_id
        raise RuntimeError("Could not allocate a unique track id")

    def _forwarder(
        self, phase: str, turn: int, agent: str
    ) -> Callable[[dict[str, Any]], None]:
        def on_event(event: dict[str, Any]) -> None:
            event_type = event.get("type")
            if event_type == "delta":
                self.dashboard.delta(
                    phase,
                    turn,
                    agent,
                    str(event.get("kind") or "content"),
                    str(event.get("text") or ""),
                )
            elif event_type == "reasoning_done":
                self.dashboard.reasoning_done(phase, turn, agent, event.get("step"))
            elif event_type == "tool_started":
                self.dashboard.tool_started(
                    phase,
                    turn,
                    agent,
                    event.get("step"),
                    event.get("call") or {},
                )
            elif event_type == "tool_completed":
                self.dashboard.tool_completed(
                    phase,
                    turn,
                    agent,
                    event.get("step"),
                    event.get("call") or {},
                )

        return on_event

    def _visible_text(self, completion: Completion) -> str:
        content = (completion.message.get("content") or "").strip()
        reason = completion.finish_reason
        if content:
            if reason == "length":
                return content + "\n\n[response truncated by token limit]"
            return content
        if reason == "content_filter":
            return "(response blocked by content filter)"
        if reason == "length":
            return "(response truncated by token limit)"
        if reason in {"insufficient_system_resource", "aborted"}:
            return f"(generation aborted: {reason})"
        return "(no public response)"

    def _run_debate(self, track_id: str) -> list[Turn]:
        limit = self.settings.debate_turns
        self.dashboard.begin_phase("debate", "Debate", limit)
        agents: list[Agent] = []
        for profile in self.profiles:
            prompt = debate_system_prompt(
                name=profile.name,
                mandate=profile.mandate,
                topic=self.topic,
                track_id=track_id,
                max_turns=limit,
                consensus_turns=self.settings.consensus_turns,
                execution_enabled=self.settings.execution_enabled,
                early_stop=self.settings.early_stop,
            )
            agent = Agent(
                profile,
                prompt,
                self.client,
                self.settings,
                tools=self.tools,
            )
            agents.append(agent)
            self.dashboard.register_agent(
                "debate",
                profile.name,
                model=profile.model,
                thinking=profile.thinking,
                temperature=profile.temperature,
                system_prompt=prompt,
            )

        self._log(f"\n=== DEBATE — {track_id} ===")
        self._log(f"Topic: {self.topic}")
        self._log(
            "Auditor: "
            f"{self.profiles[0].model} thinking={'on' if self.profiles[0].thinking else 'off'}"
            " | Red Team: "
            f"{self.profiles[1].model} thinking={'on' if self.profiles[1].thinking else 'off'}"
        )

        ready = {profile.name: False for profile in self.profiles}
        last_text = ""
        turns: list[Turn] = []
        for turn_no in range(1, limit + 1):
            speaker_index = (turn_no - 1) % 2
            speaker = agents[speaker_index]
            opponent = agents[1 - speaker_index]
            if turn_no == 1:
                user_message = debate_opening(
                    track_id=track_id,
                    turn=turn_no,
                    max_turns=limit,
                )
            else:
                user_message = debate_turn(
                    track_id=track_id,
                    turn=turn_no,
                    max_turns=limit,
                    opponent=opponent.name,
                    opponent_text=last_text,
                )

            self.dashboard.begin_turn("debate", turn_no, speaker.name, user_message)
            self._log(
                f"\n[T{turn_no:02d}/{limit:02d}] {speaker.name} "
                f"({speaker.profile.model}, thinking="
                f"{'on' if speaker.profile.thinking else 'off'})"
            )
            started = time.monotonic()
            completion = speaker.respond(
                user_message,
                on_event=self._forwarder("debate", turn_no, speaker.name),
            )
            elapsed = time.monotonic() - started
            visible = self._visible_text(completion)
            self.dashboard.complete_turn(
                "debate",
                turn_no,
                speaker.name,
                message=completion.message,
                content=visible,
                annotations=completion.annotations,
                usage=completion.usage,
                finish_reason=completion.finish_reason,
                elapsed=elapsed,
            )
            self._merge_usage(completion.usage, completion.tool_stats)
            turn = Turn(
                index=turn_no,
                phase="debate",
                agent=speaker.name,
                text=visible,
                annotations=completion.annotations,
            )
            turns.append(turn)
            self._debate_turns = turns
            self._log(visible)
            ready[speaker.name] = READY_MARKER.lower() in visible.lower()
            last_text = visible
            if (
                self.settings.early_stop
                and turn_no >= 2
                and all(ready.values())
            ):
                self._log(
                    f"\nBoth agents signalled readiness at T{turn_no:02d}; "
                    "debate phase ends early."
                )
                break

        self.dashboard.complete_phase("debate")
        return turns

    def _run_consensus(
        self, track_id: str, debate_turns: list[Turn]
    ) -> tuple[list[Turn], bool, str | None, str | None]:
        limit = self.settings.consensus_turns
        self.dashboard.begin_phase("consensus", "Consensus", limit)
        transcript = "\n\n".join(
            f"T{turn.index:02d} {turn.agent}:\n{turn.text}" for turn in debate_turns
        )
        agents: list[Agent] = []
        for profile in self.profiles:
            prompt = consensus_system_prompt(
                name=profile.name,
                mandate=profile.mandate,
                topic=self.topic,
                track_id=track_id,
                max_turns=limit,
                transcript=transcript,
                execution_enabled=self.settings.execution_enabled,
            )
            agent = Agent(
                profile,
                prompt,
                self.client,
                self.settings,
                tools=self.tools,
            )
            agents.append(agent)
            self.dashboard.register_agent(
                "consensus",
                profile.name,
                model=profile.model,
                thinking=profile.thinking,
                temperature=profile.temperature,
                system_prompt=prompt,
            )

        self._log("\n=== CONSENSUS ===")
        self._log(
            f"Both agents received the numbered public record "
            f"({len(debate_turns)} debate turns)."
        )

        proposal: str | None = None
        proposal_author: str | None = None
        agreed_by: set[str] = set()
        last_text = ""
        turns: list[Turn] = []
        for consensus_no in range(1, limit + 1):
            speaker_index = (consensus_no - 1) % 2
            speaker = agents[speaker_index]
            opponent = agents[1 - speaker_index]
            if consensus_no == 1:
                user_message = consensus_opening(
                    track_id=track_id,
                    turn=consensus_no,
                    max_turns=limit,
                )
            else:
                user_message = consensus_turn(
                    track_id=track_id,
                    turn=consensus_no,
                    max_turns=limit,
                    opponent=opponent.name,
                    opponent_text=last_text,
                    proposal=proposal or "",
                    proposal_author=proposal_author or "the other agent",
                )

            self.dashboard.begin_turn(
                "consensus", consensus_no, speaker.name, user_message
            )
            self._log(
                f"\n[C{consensus_no:02d}/{limit:02d}] {speaker.name} "
                f"({speaker.profile.model}, thinking="
                f"{'on' if speaker.profile.thinking else 'off'})"
            )
            started = time.monotonic()
            completion = speaker.respond(
                user_message,
                on_event=self._forwarder(
                    "consensus", consensus_no, speaker.name
                ),
            )
            elapsed = time.monotonic() - started
            visible = self._visible_text(completion)
            kind, body = parse_consensus(visible)
            self.dashboard.complete_turn(
                "consensus",
                consensus_no,
                speaker.name,
                message=completion.message,
                content=visible,
                annotations=completion.annotations,
                usage=completion.usage,
                finish_reason=completion.finish_reason,
                elapsed=elapsed,
                marker=kind,
            )
            self._merge_usage(completion.usage, completion.tool_stats)
            turns.append(
                Turn(
                    index=consensus_no,
                    phase="consensus",
                    agent=speaker.name,
                    text=visible,
                    kind=kind,
                    annotations=completion.annotations,
                )
            )
            self._consensus_turns = turns
            self._log(visible)

            if proposal is None:
                proposal = body or visible
                proposal_author = speaker.name
                agreed_by = {speaker.name}
            elif kind == "AGREE":
                agreed_by.add(speaker.name)
            else:
                proposal = body or visible
                proposal_author = speaker.name
                agreed_by = {speaker.name}
            last_text = visible

            if len(agreed_by) >= 2:
                self._log(
                    f"\nBoth agents agreed at C{consensus_no:02d}."
                )
                self.dashboard.complete_phase("consensus")
                return turns, True, proposal, proposal_author

        self.dashboard.complete_phase("consensus")
        return turns, False, proposal, proposal_author

    def _merge_usage(
        self,
        usage: dict[str, Any],
        tool_stats: dict[str, int] | None = None,
    ) -> None:
        self._usage["prompt_tokens"] += int(usage.get("prompt_tokens") or 0)
        self._usage["completion_tokens"] += int(
            usage.get("completion_tokens") or 0
        )
        self._usage["total_tokens"] += int(usage.get("total_tokens") or 0)
        details = usage.get("prompt_tokens_details") or {}
        self._usage["cached_tokens"] += int(
            details.get("cached_tokens")
            or usage.get("prompt_cache_hit_tokens")
            or 0
        )
        completion_details = usage.get("completion_tokens_details") or {}
        self._usage["reasoning_tokens"] += int(
            completion_details.get("reasoning_tokens") or 0
        )
        server = usage.get("server_tool_use") or {}
        self._usage["searches"] += int(server.get("tool_search") or 0)
        self._usage["fetches"] += int(server.get("tool_fetch") or 0)
        if tool_stats:
            self._usage["searches"] += int(tool_stats.get("searches") or 0)
            self._usage["fetches"] += int(tool_stats.get("fetches") or 0)
            self._usage["code_runs"] += int(tool_stats.get("code_runs") or 0)

    @staticmethod
    def _citation_items(
        annotations: list[dict[str, Any]],
    ) -> list[tuple[str, str]]:
        items: list[tuple[str, str]] = []
        seen: set[str] = set()
        for annotation in annotations or []:
            citation = annotation.get("url_citation") or annotation
            url = citation.get("url")
            if not url or url in seen:
                continue
            seen.add(url)
            items.append((citation.get("title") or url, url))
        return items

    def _persist(
        self,
        track_id: str,
        debate_turns: list[Turn],
        consensus_turns: list[Turn],
        agreed: bool,
        proposal: str | None,
        proposal_author: str | None,
    ) -> RunResult:
        run_dir = self.settings.out_dir / track_id
        run_dir.mkdir(parents=True, exist_ok=False)
        transcript_path = run_dir / "transcript.md"
        result_path = run_dir / "result.json"
        self._write_jsonl(run_dir / "debate.jsonl", debate_turns)
        self._write_jsonl(run_dir / "consensus.jsonl", consensus_turns)

        result = RunResult(
            track_id=track_id,
            topic=self.topic,
            agreed=agreed,
            conclusion=proposal if agreed else None,
            final_proposal=proposal,
            final_proposal_author=proposal_author,
            debate_turns=len(debate_turns),
            consensus_turns=len(consensus_turns),
            usage=dict(self._usage),
            models={
                self.profiles[0].name: self.profiles[0].model,
                self.profiles[1].name: self.profiles[1].model,
            },
            transcript_path=transcript_path,
            result_path=result_path,
        )
        transcript_path.write_text(
            self._render_markdown(
                track_id,
                debate_turns,
                consensus_turns,
                agreed,
                proposal,
                proposal_author,
                status="finished",
                error=None,
            ),
            encoding="utf-8",
        )
        result_path.write_text(
            json.dumps(result.to_dict(), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        return result

    def _persist_partial(self, track_id: str, error: str) -> dict[str, str]:
        try:
            run_dir = self.settings.out_dir / track_id
            run_dir.mkdir(parents=True, exist_ok=True)
            transcript_path = run_dir / "transcript.md"
            result_path = run_dir / "result.json"
            self._write_jsonl(run_dir / "debate.jsonl", self._debate_turns)
            self._write_jsonl(run_dir / "consensus.jsonl", self._consensus_turns)
            transcript_path.write_text(
                self._render_markdown(
                    track_id,
                    self._debate_turns,
                    self._consensus_turns,
                    agreed=False,
                    proposal=None,
                    proposal_author=None,
                    status="error",
                    error=error,
                ),
                encoding="utf-8",
            )
            result_path.write_text(
                json.dumps(
                    {
                        "track_id": track_id,
                        "topic": self.topic,
                        "status": "error",
                        "error": error,
                        "debate_turns": len(self._debate_turns),
                        "consensus_turns": len(self._consensus_turns),
                        "usage": self._usage,
                        "artifacts": {
                            "run_dir": str(run_dir),
                            "transcript": str(transcript_path),
                            "result": str(result_path),
                        },
                    },
                    ensure_ascii=False,
                    indent=2,
                )
                + "\n",
                encoding="utf-8",
            )
            return {
                "run_dir": str(run_dir),
                "transcript": str(transcript_path),
                "result": str(result_path),
            }
        except Exception as exc:
            self._log(f"Could not write partial artifacts: {exc}")
            return {}

    @staticmethod
    def _write_jsonl(path: Path, turns: list[Turn]) -> None:
        with path.open("w", encoding="utf-8") as handle:
            for turn in turns:
                handle.write(
                    json.dumps(
                        {
                            "turn": turn.index,
                            "phase": turn.phase,
                            "agent": turn.agent,
                            "text": turn.text,
                            "kind": turn.kind,
                            "annotations": turn.annotations,
                        },
                        ensure_ascii=False,
                    )
                    + "\n"
                )

    def _render_markdown(
        self,
        track_id: str,
        debate_turns: list[Turn],
        consensus_turns: list[Turn],
        agreed: bool,
        proposal: str | None,
        proposal_author: str | None,
        *,
        status: str,
        error: str | None,
    ) -> str:
        lines: list[str] = [
            f"# Adversarial debate — {track_id}",
            "",
            f"**Topic:** {self.topic}",
            "",
            f"**Models:** {self.profiles[0].name} = `{self.profiles[0].model}`, "
            f"{self.profiles[1].name} = `{self.profiles[1].model}`",
            "",
            f"**Limits:** {self.settings.debate_turns} debate turns, "
            f"{self.settings.consensus_turns} consensus turns",
            "",
        ]
        if status == "finished":
            lines.append(f"**Status:** {'agreed' if agreed else 'no agreement'}")
        else:
            lines.append("**Status:** error")
        if error:
            lines += ["", f"**Error:** {error}"]
        lines += ["", "## Debate", ""]
        if not debate_turns:
            lines += ["_No debate turns completed._", ""]
        for turn in debate_turns:
            lines += [f"### T{turn.index:02d} — {turn.agent}", "", turn.text, ""]
            citations = self._citation_items(turn.annotations)
            if citations:
                lines.append("**Public sources cited:**")
                for title, url in citations:
                    lines.append(f"- [{title}]({url})")
                lines.append("")
        lines += ["## Consensus", ""]
        if not consensus_turns:
            lines += ["_No consensus turns completed._", ""]
        for turn in consensus_turns:
            label = f" — {turn.kind}" if turn.kind else ""
            lines += [f"### C{turn.index:02d} — {turn.agent}{label}", "", turn.text, ""]
            citations = self._citation_items(turn.annotations)
            if citations:
                lines.append("**Public sources cited:**")
                for title, url in citations:
                    lines.append(f"- [{title}]({url})")
                lines.append("")
        lines += ["## Outcome", ""]
        if status == "finished":
            if agreed:
                lines += ["**Agreed conclusion:**", "", proposal or "", ""]
            else:
                lines.append("**No agreement within the consensus limit.**")
                lines.append("")
                if proposal:
                    lines += [
                        f"**Last proposal ({proposal_author}):**",
                        "",
                        proposal,
                        "",
                    ]
        else:
            lines.append("Run did not finish; see the error above.")
            lines.append("")
        return "\n".join(lines).rstrip() + "\n"
