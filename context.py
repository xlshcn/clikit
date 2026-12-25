from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

OutputFormat = Literal["text", "json"]


@dataclass
class CommandContext:
    path: list[str]
    raw_tokens: list[str]
    options: dict[str, Any] = field(default_factory=dict)
    positionals: dict[str, Any] = field(default_factory=dict)
    output_format: OutputFormat = "text"
    debug: bool = False
    meta: dict[str, Any] = field(default_factory=dict)
    trace: list[dict[str, Any]] = field(default_factory=list)

    def add_trace(self, event: str, **data: Any) -> None:
        self.trace.append({"event": event, **data})
