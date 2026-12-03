from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_ENV_PATH = ROOT / ".env"


def load_dotenv(path: Path = DEFAULT_ENV_PATH) -> None:
    """Load simple KEY=VALUE pairs without overriding the real environment."""
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        key, value = line.split("=", 1)
        key = key.strip()
        if not key:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        os.environ.setdefault(key, value)


def _text(name: str, default: str) -> str:
    value = os.environ.get(name)
    return value.strip() if value and value.strip() else default


def _int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw.strip())
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer, got {raw!r}") from exc


def _float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        return float(raw.strip())
    except ValueError as exc:
        raise ValueError(f"{name} must be a number, got {raw!r}") from exc


def _bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    value = raw.strip().lower()
    if value in {"1", "true", "yes", "on", "enabled"}:
        return True
    if value in {"0", "false", "no", "off", "disabled"}:
        return False
    raise ValueError(
        f"{name} must be a boolean (true/false or enabled/disabled), got {raw!r}"
    )


def _path(name: str, default: Path) -> Path:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    path = Path(raw.strip()).expanduser()
    if not path.is_absolute():
        path = ROOT / path
    return path


@dataclass(frozen=True)
class Settings:
    api_key: str = field(repr=False)
    base_url: str = "https://api.deepseek.com"
    model_a: str = "deepseek-flash"
    model_b: str = "deepseek-flash"
    thinking_a: bool = False
    thinking_b: bool = True
    temperature_a: float = 0.3
    temperature_b: float = 0.8
    reasoning_effort: str = "high"
    stream: bool = True
    debate_turns: int = 100
    consensus_turns: int = 20
    max_tokens: int = 6000
    http_timeout: int = 300
    out_dir: Path = ROOT / "runs"
    execution_enabled: bool = False
    early_stop: bool = True
    max_tool_calls_per_turn: int = 6
    max_tool_calls_per_agent: int = 250
    exec_timeout: int = 5
    exec_memory_mb: int = 256
    exec_output_chars: int = 4000
    exec_script_chars: int = 6000
    search_results: int = 6
    fetch_chars: int = 6000

    def __post_init__(self) -> None:
        if not self.api_key.strip():
            raise ValueError(
                "DEEPSEEK_API_KEY is not set. Copy .env.example to .env and add your key."
            )
        if not self.base_url.startswith(("http://", "https://")):
            raise ValueError("DEEPSEEK_BASE_URL must start with http:// or https://")
        if not self.model_a.strip() or not self.model_b.strip():
            raise ValueError("AGENT_A_MODEL and AGENT_B_MODEL must not be empty")
        if self.debate_turns < 1:
            raise ValueError("MAX_DEBATE_TURNS must be at least 1")
        if self.consensus_turns < 1:
            raise ValueError("MAX_CONSENSUS_TURNS must be at least 1")
        if self.max_tokens < 128:
            raise ValueError("MAX_TOKENS must be at least 128")
        if not (0.0 <= self.temperature_a <= 2.0):
            raise ValueError("AGENT_A_TEMPERATURE must be between 0 and 2")
        if not (0.0 <= self.temperature_b <= 2.0):
            raise ValueError("AGENT_B_TEMPERATURE must be between 0 and 2")
        if self.reasoning_effort not in {"low", "high", "max"}:
            raise ValueError("REASONING_EFFORT must be one of: low, high, max")
        if self.http_timeout < 10:
            raise ValueError("HTTP_TIMEOUT must be at least 10 seconds")
        if self.max_tool_calls_per_turn < 0:
            raise ValueError("MAX_TOOL_CALLS_PER_TURN must be >= 0")
        if self.max_tool_calls_per_agent < 0:
            raise ValueError("MAX_TOOL_CALLS_PER_AGENT must be >= 0")
        if not (1 <= self.exec_timeout <= 30):
            raise ValueError("EXEC_TIMEOUT must be between 1 and 30 seconds")
        if not (32 <= self.exec_memory_mb <= 2048):
            raise ValueError("EXEC_MEMORY_MB must be between 32 and 2048")
        if not (200 <= self.exec_output_chars <= 20000):
            raise ValueError("EXEC_OUTPUT_CHARS must be between 200 and 20000")
        if not (200 <= self.exec_script_chars <= 20000):
            raise ValueError("EXEC_SCRIPT_CHARS must be between 200 and 20000")
        if not (1 <= self.search_results <= 10):
            raise ValueError("SEARCH_RESULTS must be between 1 and 10")
        if not (1000 <= self.fetch_chars <= 30000):
            raise ValueError("FETCH_CHARS must be between 1000 and 30000")

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            api_key=os.environ.get("DEEPSEEK_API_KEY", "").strip(),
            base_url=_text("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
            model_a=_text("AGENT_A_MODEL", "deepseek-flash"),
            model_b=_text("AGENT_B_MODEL", "deepseek-flash"),
            thinking_a=_bool("AGENT_A_THINKING", False),
            thinking_b=_bool("AGENT_B_THINKING", True),
            temperature_a=_float("AGENT_A_TEMPERATURE", 0.3),
            temperature_b=_float("AGENT_B_TEMPERATURE", 0.8),
            reasoning_effort=_text("REASONING_EFFORT", "high").lower(),
            stream=_bool("STREAM", True),
            debate_turns=_int("MAX_DEBATE_TURNS", 100),
            consensus_turns=_int("MAX_CONSENSUS_TURNS", 20),
            max_tokens=_int("MAX_TOKENS", 6000),
            http_timeout=_int("HTTP_TIMEOUT", 300),
            out_dir=_path("OUT_DIR", ROOT / "runs"),
            execution_enabled=_bool("ENABLE_EXECUTION", False),
            early_stop=_bool("EARLY_STOP", True),
            max_tool_calls_per_turn=_int("MAX_TOOL_CALLS_PER_TURN", 6),
            max_tool_calls_per_agent=_int("MAX_TOOL_CALLS_PER_AGENT", 250),
            exec_timeout=_int("EXEC_TIMEOUT", 5),
            exec_memory_mb=_int("EXEC_MEMORY_MB", 256),
            exec_output_chars=_int("EXEC_OUTPUT_CHARS", 4000),
            exec_script_chars=_int("EXEC_SCRIPT_CHARS", 6000),
            search_results=_int("SEARCH_RESULTS", 6),
            fetch_chars=_int("FETCH_CHARS", 6000),
        )
