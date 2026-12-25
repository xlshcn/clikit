from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class Suggestion:
    replacement: str
    forms: list[str] = field(default_factory=list)
    message: str = ""
    valid_after: str | None = None

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {"replacement": self.replacement}
        if self.forms:
            data["forms"] = self.forms
        if self.message:
            data["message"] = self.message
        if self.valid_after:
            data["valid_after"] = self.valid_after
        return data


class CommandError(Exception):
    exit_code = 1
    kind = "command_error"

    def __init__(self, message: str = "", *, kind: str | None = None, command: list[str] | None = None, **details: Any) -> None:
        super().__init__(message)
        self.message = message
        self.kind = kind or self.kind
        self.command = command or []
        self.details = details

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {"kind": self.kind, "message": self.message}
        for key, value in self.details.items():
            if value is None:
                continue
            if isinstance(value, Suggestion):
                data[key] = value.to_dict()
            else:
                data[key] = value
        return data


class UsageError(CommandError):
    exit_code = 2
    kind = "usage_error"

    def __init__(self, message: str = "", *, kind: str | None = None, command: list[str] | None = None, **details: Any) -> None:
        super().__init__(message, kind=kind or self.kind, command=command, **details)


class ExecutionError(CommandError):
    exit_code = 1
    kind = "execution_error"
