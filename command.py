from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from .context import CommandContext
from .options import Constraint, Option, OptionGroup, Positional, Processor, ResolvedOption


class CommandAction(Protocol):
    def run(self, ctx: CommandContext) -> object: ...


IntentRouter = Callable[[list[str], CommandContext], list[str] | None]


@dataclass
class CommandNode:
    name: str
    description: str = ""
    options: Sequence[Option | OptionGroup] = field(default_factory=list)
    children: dict[str, CommandNode] = field(default_factory=dict)
    action: CommandAction | None = None
    default_action: CommandAction | None = None
    positionals: Sequence[Positional] = field(default_factory=list)
    aliases: tuple[str, ...] = ()
    parent: CommandNode | None = field(default=None, repr=False)
    option_groups: list[OptionGroup] = field(default_factory=list)
    processor: Processor | None = None
    constraints: list[Constraint] = field(default_factory=list)
    examples: list[str] = field(default_factory=list)
    intent_router: IntentRouter | None = None
    parse_options: bool = True

    def __post_init__(self) -> None:
        expanded_options: list[Option] = []
        groups = list(self.option_groups)
        for item in self.options:
            if isinstance(item, OptionGroup):
                groups.append(item)
            else:
                expanded_options.append(item)
        self.options = expanded_options
        self.option_groups = groups

    def add_child(self, child: CommandNode, aliases: Sequence[str] = ()) -> CommandNode:
        names = (child.name, *(aliases or child.aliases))
        seen: set[str] = set()
        for name in names:
            if name in self.children or name in seen:
                raise ValueError(f"duplicate command: {name} under {self.name}")
            seen.add(name)
        child.aliases = names[1:]
        child.parent = self
        self.children.update(dict.fromkeys(names, child))
        return child

    def primary_children(self) -> list[CommandNode]:
        return [child for name, child in self.children.items() if name == child.name]

    @property
    def path(self) -> list[str]:
        parts: list[str] = []
        node: CommandNode | None = self
        while node is not None and node.parent is not None:
            parts.append(node.name)
            node = node.parent
        return list(reversed(parts))

    def all_options(self) -> list[Option]:
        out = [item for item in self.options if isinstance(item, Option)]
        for group in self.option_groups:
            out.extend(group.options)
        return out

    def option_entries(self) -> list[ResolvedOption]:
        return [ResolvedOption(option, self.path, self.group_for_option(option)) for option in self.all_options()]

    def lineage(self) -> list[CommandNode]:
        nodes: list[CommandNode] = []
        current: CommandNode | None = self
        while current is not None:
            nodes.append(current)
            current = current.parent
        return list(reversed(nodes))

    def visible_options(self) -> list[Option]:
        return [option for node in self.lineage() for option in node.all_options()]

    def resolved_options(self) -> list[ResolvedOption]:
        out: list[ResolvedOption] = []
        for node in self.lineage():
            out.extend(node.option_entries())
        return out

    def group_for_option(self, option: Option) -> str:
        for group in self.option_groups:
            if option in group.options:
                return group.name
        return ""

    def processors(self) -> list[tuple[str, Processor]]:
        items: list[tuple[str, Processor]] = []
        for group in self.option_groups:
            if group.processor is not None:
                items.append((group.name, group.processor))
        if self.processor is not None:
            items.append((self.name, self.processor))
        return items

    def to_schema(self, *, debug: bool = False) -> dict[str, Any]:
        visible_options = self.resolved_options()
        data: dict[str, Any] = {
            "name": self.name,
            "description": self.description,
            "options": [option_schema(resolved.option, resolved.group, debug=debug) for resolved in visible_options],
            "positionals": [
                {"name": item.name, "required": item.required, "multiple": item.multiple, "help": item.help} for item in self.positionals
            ],
            "examples": self.examples,
        }
        if debug:
            data["debug_schema"] = {
                "processed_keys": [resolved.option.key for resolved in visible_options],
                "option_groups": [group.name for group in self.option_groups],
                "constraints": [{"kind": constraint.kind, "keys": constraint.keys, "group": constraint.group} for constraint in self.constraints],
            }
        return data


def option_schema(option: Option, group: str = "", *, debug: bool = False) -> dict[str, Any]:
    data: dict[str, Any] = {
        "names": list(option.names),
        "key": option.key,
        "required": option.required,
        "multiple": option.multiple,
        "action": option.action,
        "help": option.help,
    }
    if option.default is not None:
        data["default"] = option.default
    if option.choices is not None:
        data["choices"] = list(option.choices)
    if group:
        data["group"] = group
    if debug:
        data["sensitive"] = option.sensitive
        data["takes_value"] = option.takes_value
    return data
