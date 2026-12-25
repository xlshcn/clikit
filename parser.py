from __future__ import annotations

import difflib
from collections.abc import Iterable
from dataclasses import dataclass

from .command import CommandNode
from .context import CommandContext
from .errors import UsageError
from .options import Option


@dataclass
class ParseResult:
    node: CommandNode
    ctx: CommandContext
    help_requested: bool = False


class CommandParser:
    def __init__(self, root: CommandNode) -> None:
        self.root = root

    def parse(self, argv: list[str]) -> ParseResult:
        node, command_indices = self._discover_command(argv)
        ctx = CommandContext(path=node.path, raw_tokens=list(argv))
        if any(self._option_name(token) in {"--help", "-h"} for token in argv):
            return ParseResult(node, ctx, help_requested=True)

        options = {
            name: option for option in node.visible_options() for name in option.names
        }
        positionals: list[str] = []
        index = 0
        option_mode = True
        while index < len(argv):
            arg = argv[index]
            if option_mode and arg == "--":
                option_mode = False
                index += 1
                continue
            if option_mode and index in command_indices:
                index += 1
                continue
            if option_mode and arg.startswith("-") and arg != "-":
                name, inline = self._split_option(arg)
                option = options.get(name)
                if option is None:
                    raise UsageError(f"unknown option: {name}{self._did_you_mean(name, options)}")
                index = self._consume_option(argv, index, option, inline, ctx)
                continue
            positionals.append(arg)
            index += 1

        for option in node.visible_options():
            if option.key not in ctx.options and option.default is not None:
                ctx.options[option.key] = option.default
        self._parse_positionals(node, positionals, ctx)
        return ParseResult(node, ctx)

    def _discover_command(self, argv: list[str]) -> tuple[CommandNode, set[int]]:
        node = self.root
        command_indices: set[int] = set()
        index = 0
        while index < len(argv):
            arg = argv[index]
            if arg == "--":
                break
            if arg.startswith("-") and arg != "-":
                name, inline = self._split_option(arg)
                options = {
                    name: option
                    for option in node.visible_options()
                    for name in option.names
                }
                option = options.get(name)
                if option is not None and option.takes_value and inline is None:
                    index += 2
                    continue
                index += 1
                continue
            child = node.children.get(arg)
            if child is not None:
                node = child
                command_indices.add(index)
            index += 1
        return node, command_indices

    def _consume_option(
        self,
        argv: list[str],
        index: int,
        option: Option,
        inline: str | None,
        ctx: CommandContext,
    ) -> int:
        if not option.takes_value:
            ctx.options[option.key] = True
            return index + 1
        if inline is None:
            if index + 1 >= len(argv):
                raise UsageError(f"option {option.names[0]} requires a value")
            inline = argv[index + 1]
            index += 1
        try:
            value = option.type(inline)
        except (TypeError, ValueError) as exc:
            raise UsageError(f"invalid value for {option.names[0]}: {inline}") from exc
        if option.choices is not None and value not in option.choices:
            raise UsageError(f"invalid value for {option.names[0]}: {inline}")
        if option.action == "append":
            ctx.options.setdefault(option.key, []).append(value)
        else:
            ctx.options[option.key] = value
        return index + 1

    def _parse_positionals(
        self,
        node: CommandNode,
        tokens: list[str],
        ctx: CommandContext,
    ) -> None:
        cursor = 0
        for positional in node.positionals:
            if positional.multiple:
                ctx.positionals[positional.name] = [
                    positional.type(token) for token in tokens[cursor:]
                ]
                cursor = len(tokens)
                continue
            if cursor >= len(tokens):
                if positional.required:
                    raise UsageError(f"missing argument: {positional.name}")
                ctx.positionals[positional.name] = None
                continue
            ctx.positionals[positional.name] = positional.type(tokens[cursor])
            cursor += 1
        if cursor < len(tokens):
            if node.children and not node.positionals:
                token = tokens[cursor]
                raise UsageError(
                    f"unknown command: {token}{self._did_you_mean(token, node.children)}"
                )
            raise UsageError(f"unexpected argument: {tokens[cursor]}")

    @staticmethod
    def _did_you_mean(word: str, candidates: Iterable[str]) -> str:
        """Return a `` (did you mean 'x'?)`` hint for the closest candidate."""
        names = list(candidates)
        matches = difflib.get_close_matches(
            word.lower(), [name.lower() for name in names], n=1, cutoff=0.6
        )
        if not matches:
            return ""
        closest = next(name for name in names if name.lower() == matches[0])
        return f" (did you mean '{closest}'?)"

    @staticmethod
    def _split_option(token: str) -> tuple[str, str | None]:
        if "=" in token:
            name, _, value = token.partition("=")
            return name, value
        return token, None

    @classmethod
    def _option_name(cls, token: str) -> str:
        return cls._split_option(token)[0]
