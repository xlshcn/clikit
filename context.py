from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class CommandContext:
    path: list[str]
    raw_tokens: list[str]
    options: dict[str, Any] = field(default_factory=dict)
    positionals: dict[str, Any] = field(default_factory=dict)
