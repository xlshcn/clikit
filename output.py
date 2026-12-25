from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, TextIO

from .context import CommandContext
from .errors import CommandError


@dataclass(frozen=True)
class CommandResult:
    exit_code: int = 0
    data: Any = None
    output_handled: bool = False


def success_envelope(command: list[str], data: Any, meta: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"ok": True, "command": command, "data": data, "meta": meta or {}}


def error_envelope(error: CommandError, meta: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"ok": False, "command": error.command, "error": error.to_dict(), "meta": meta or {}}


def write_json(stream: TextIO, payload: Any) -> None:
    stream.write(json.dumps(payload, ensure_ascii=False, indent=2, default=str) + "\n")


def context_meta(ctx: CommandContext) -> dict[str, Any]:
    meta = dict(ctx.meta)
    if ctx.debug:
        meta.setdefault("debug", {})["parse_trace"] = ctx.trace
    return meta
