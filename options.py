from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, Literal

OptionAction = Literal["store", "store_true", "append"]


def _default_key(names: Sequence[str]) -> str:
    for name in names:
        if name.startswith("--"):
            return name[2:].replace("-", "_")
    return names[0].lstrip("-").replace("-", "_")


@dataclass(frozen=True)
class Option:
    names: tuple[str, ...]
    key: str
    type: Callable[[str], Any] = str
    action: OptionAction = "store"
    default: Any = None
    choices: Sequence[Any] | None = None
    help: str = ""
    metavar: str | None = None

    def __init__(
        self,
        *names: str,
        key: str | None = None,
        type: Callable[[str], Any] = str,
        action: OptionAction = "store",
        default: Any = None,
        choices: Sequence[Any] | None = None,
        help: str = "",
        metavar: str | None = None,
    ) -> None:
        if not names:
            raise ValueError("option requires at least one name")
        object.__setattr__(self, "names", tuple(names))
        object.__setattr__(self, "key", key or _default_key(names))
        object.__setattr__(self, "type", type)
        object.__setattr__(self, "action", action)
        object.__setattr__(self, "default", default)
        object.__setattr__(self, "choices", choices)
        object.__setattr__(self, "help", help)
        object.__setattr__(self, "metavar", metavar)

    @property
    def takes_value(self) -> bool:
        return self.action != "store_true"


def flag(*names: str, **kwargs: Any) -> Option:
    return Option(*names, action="store_true", default=False, **kwargs)


@dataclass(frozen=True)
class Positional:
    name: str
    required: bool = True
    multiple: bool = False
    type: Callable[[str], Any] = str
    help: str = ""
