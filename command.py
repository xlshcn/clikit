from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Protocol, cast

from .context import CommandContext
from .options import Option, Positional


class CommandAction(Protocol):
    def run(self, ctx: CommandContext) -> int:
        """Run the command and return the process exit code."""
        # Protocol method: implementations are provided by concrete actions.
        return cast(int, None)


@dataclass
class CommandNode:
    name: str
    description: str = ""
    options: Sequence[Option] = field(default_factory=list)
    children: dict[str, CommandNode] = field(default_factory=dict)
    action: CommandAction | None = None
    default_action: CommandAction | None = None
    positionals: Sequence[Positional] = field(default_factory=list)
    aliases: tuple[str, ...] = ()  # 子命令别名；help 只列主名，匹配时两者等效
    parent: CommandNode | None = field(default=None, repr=False)

    def add_child(self, child: CommandNode, aliases: Sequence[str] = ()) -> CommandNode:
        for name in (child.name, *aliases):
            if name in self.children:
                raise ValueError(f"duplicate command: {name}")
            child.parent = self
            self.children[name] = child
        child.aliases = tuple(aliases)
        return child

    @property
    def path(self) -> list[str]:
        path: list[str] = []
        node: CommandNode | None = self
        while node is not None and node.parent is not None:
            path.append(node.name)
            node = node.parent
        return list(reversed(path))

    def lineage(self) -> list[CommandNode]:
        nodes: list[CommandNode] = []
        node: CommandNode | None = self
        while node is not None:
            nodes.append(node)
            node = node.parent
        return list(reversed(nodes))

    def visible_options(self) -> list[Option]:
        return [option for node in self.lineage() for option in node.options]
