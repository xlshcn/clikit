from __future__ import annotations

import sys
from typing import TextIO

from .command import CommandNode
from .errors import UsageError
from .parser import CommandParser


class CommandApplication:
    def __init__(
        self,
        root: CommandNode,
        *,
        prog: str | None = None,
        stdout: TextIO | None = None,
        stderr: TextIO | None = None,
    ) -> None:
        self.root = root
        self.prog = prog or root.name
        self.stdout = stdout or sys.stdout
        self.stderr = stderr or sys.stderr
        self._validate_options(root, {})
        self.parser = CommandParser(root)

    def main(self, argv: list[str] | None = None) -> int:
        try:
            result = self.parser.parse(list(sys.argv[1:] if argv is None else argv))
            if result.help_requested:
                self.stdout.write(self.help_text(result.node))
                return 0
            action = result.node.action or result.node.default_action
            if action is None:
                self.stdout.write(self.help_text(result.node))
                return 0
            return action.run(result.ctx)
        except UsageError as exc:
            self.stderr.write(f"error: {exc}\n")
            return 2
        except KeyboardInterrupt:
            return 130

    def help_text(self, node: CommandNode) -> str:
        """Render the help page for ``node`` (actions may reuse it)."""
        usage = [self.prog, *node.path]
        if node.children:
            usage.append("<command>")
        if node.visible_options():
            usage.append("[options]")
        for positional in node.positionals:
            name = positional.name.upper() + ("..." if positional.multiple else "")
            usage.append(name if positional.required else f"[{name}]")
        lines = [f"Usage: {' '.join(usage)}", ""]
        if node.description:
            lines.extend([node.description, ""])
        if node.children:
            lines.append("Commands:")
            commands = [
                (name, child)
                for name, child in node.children.items()
                if child.name == name  # 别名指向同一节点，只列主名
            ]
            width = max(map(len, (name for name, _ in commands)))
            lines.extend(
                f"  {name.ljust(width)}  {child.description}"
                for name, child in commands
            )
            lines.append("")
        options = node.visible_options()
        if options:
            lines.append("Options:")
            for option in options:
                label = ", ".join(option.names)
                if option.takes_value:
                    label += f" {option.metavar or option.key.upper()}"
                lines.append(f"  {label.ljust(28)} {option.help}")
            lines.append("")
        if node.positionals:
            lines.append("Arguments:")
            lines.extend(
                f"  {positional.name.ljust(28)} {positional.help}"
                for positional in node.positionals
            )
            lines.append("")
        return "\n".join(lines).rstrip() + "\n"

    def _validate_options(self, node: CommandNode, inherited: dict[str, str]) -> None:
        names = dict(inherited)
        for option in node.options:
            for name in option.names:
                if name in names:
                    raise ValueError(f"duplicate option {name}")
                names[name] = option.key
        for child in node.children.values():
            self._validate_options(child, names)
