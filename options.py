from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal

if TYPE_CHECKING:
    from .context import CommandContext


OptionAction = Literal["store", "store_true", "store_false", "append"]
ConstraintKind = Literal["mutually_exclusive", "requires", "conflicts"]


def default_key(names: Sequence[str]) -> str:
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
    required: bool = False
    choices: Sequence[Any] | None = None
    multiple: bool = False
    help: str = ""
    sensitive: bool = False
    metavar: str | None = None

    def __init__(
        self,
        *names: str,
        key: str | None = None,
        type: Callable[[str], Any] = str,
        action: OptionAction = "store",
        default: Any = None,
        required: bool = False,
        choices: Sequence[Any] | None = None,
        multiple: bool = False,
        help: str = "",
        sensitive: bool = False,
        metavar: str | None = None,
    ) -> None:
        if not names:
            raise ValueError("option requires at least one name")
        object.__setattr__(self, "names", tuple(names))
        object.__setattr__(self, "key", key or default_key(names))
        object.__setattr__(self, "type", type)
        object.__setattr__(self, "action", action)
        object.__setattr__(self, "default", default)
        object.__setattr__(self, "required", required)
        object.__setattr__(self, "choices", choices)
        object.__setattr__(self, "multiple", multiple or action == "append")
        object.__setattr__(self, "help", help)
        object.__setattr__(self, "sensitive", sensitive)
        object.__setattr__(self, "metavar", metavar)

    @property
    def long_names(self) -> list[str]:
        return [name for name in self.names if name.startswith("--")]

    @property
    def short_names(self) -> list[str]:
        return [name for name in self.names if name.startswith("-") and not name.startswith("--")]

    @property
    def display(self) -> str:
        return "/".join(self.names)

    @property
    def takes_value(self) -> bool:
        return self.action in {"store", "append"}


def flag(*names: str, **kwargs: Any) -> Option:
    """Build a boolean command flag."""
    kwargs.setdefault("default", False)
    return Option(*names, action="store_true", **kwargs)


def boolean_option(name: str, *, key: str | None = None, default: bool | None = None, help: str = "") -> list[Option]:
    """Build matching ``--foo`` / ``--no-foo`` options with one value key."""
    option_key = key or default_key((name,))
    return [
        Option(name, key=option_key, action="store_true", default=default, help=help),
        Option(f"--no-{name[2:]}", key=option_key, action="store_false", default=default, help=help),
    ]


Processor = Callable[["CommandContext"], None]


@dataclass(frozen=True)
class OptionGroup:
    name: str
    options: list[Option]
    processor: Processor | None = None


@dataclass(frozen=True)
class Positional:
    name: str
    required: bool = True
    multiple: bool = False
    type: Callable[[str], Any] = str
    help: str = ""


@dataclass(frozen=True)
class Constraint:
    kind: ConstraintKind
    keys: list[str]
    group: str = ""
    message: str = ""


@dataclass
class ResolvedOption:
    option: Option
    owner_path: list[str]
    group: str = ""
