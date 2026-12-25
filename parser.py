from __future__ import annotations

import difflib
from dataclasses import dataclass
from typing import Any

from .command import CommandNode
from .context import CommandContext
from .errors import Suggestion, UsageError
from .help import help_command
from .options import Constraint, Option, ResolvedOption


@dataclass
class ParseResult:
    node: CommandNode
    ctx: CommandContext
    help_requested: bool = False


@dataclass
class CommandPathResult:
    node: CommandNode
    path_nodes: list[CommandNode]
    command_indices: set[int]
    node_indices: list[tuple[CommandNode, int]]


class CommandParser:
    def __init__(self, root: CommandNode, *, prog: str | None = None) -> None:
        self.root = root
        self.prog = prog or root.name

    def parse(self, argv: list[str]) -> ParseResult:
        command_path = self._discover_command_path(argv)
        if self._has_help(argv):
            node = command_path.node
            ctx = self._base_context(argv, node.path)
            self._scan_global_format(argv, ctx)
            return ParseResult(node=node, ctx=ctx, help_requested=True)

        ctx = self._base_context(argv, command_path.node.path)
        positional_tokens: list[str] = []
        option_mode = True
        index = 0
        raw_tail_start = self._raw_tail_start(command_path)

        while index < len(argv):
            if raw_tail_start is not None and index >= raw_tail_start:
                tail = argv[index:]
                # Raw-tail nodes skip option parsing, so a leading `--` is only a separator
                # and is dropped like it is in option mode; the wrapped tool never sees it.
                if tail[:1] == ["--"]:
                    tail = tail[1:]
                positional_tokens.extend(tail)
                break

            token = argv[index]
            if option_mode and token == "--":
                option_mode = False
                index += 1
                continue

            if option_mode and token.startswith("-") and token != "-":
                scope_nodes = self._scope_nodes_for_index(command_path, index)
                option, inline_value = self._resolve_active_option(token, scope_nodes, ctx, command_path.node)
                index = self._consume_option(argv, index, option, inline_value, ctx)
                continue

            if option_mode and index in command_path.command_indices:
                ctx.add_trace("command", token=token, path=list(ctx.path))
                index += 1
                continue

            current_node = self._scope_nodes_for_index(command_path, index)[-1]
            if option_mode and current_node.children and not current_node.positionals:
                suggestion = self._command_suggestion(token, current_node)
                raise UsageError(
                    f"Unknown command: {token}",
                    kind="unknown_command",
                    command=current_node.path,
                    input=token,
                    suggestion=suggestion,
                    help_command=help_command(self.prog, current_node.path),
                    candidates=list(current_node.children),
                )

            positional_tokens.append(token)
            index += 1

        self._apply_defaults_and_required(command_path.path_nodes, ctx)
        self._parse_positionals(command_path.node, positional_tokens, ctx)
        self._run_processors(command_path.path_nodes, ctx)
        self._validate_constraints(command_path.path_nodes, ctx)
        return ParseResult(node=command_path.node, ctx=ctx)

    def _base_context(self, argv: list[str], path: list[str]) -> CommandContext:
        return CommandContext(path=path, raw_tokens=list(argv))

    def _has_help(self, argv: list[str]) -> bool:
        # Everything after `--` is positional by definition, so a wrapped tool's own
        # `--help` (for example `pg -- --help`) reaches it instead of rendering our help.
        for token in argv:
            if token == "--":
                break
            if token in {"--help", "-h"}:
                return True
        return False

    def _discover_command_path(self, argv: list[str]) -> CommandPathResult:
        node = self.root
        path_nodes = [self.root]
        node_indices: list[tuple[CommandNode, int]] = [(self.root, -1)]
        command_indices: set[int] = set()
        option_mode = True
        index = 0
        while index < len(argv):
            token = argv[index]
            if option_mode and token == "--":
                break
            if option_mode and token.startswith("-") and token != "-":
                base, inline_value = self._split_option_token(token)
                resolved = self._active_options(path_nodes).get(base)
                if resolved is not None and resolved.option.takes_value and inline_value is None:
                    index += 2
                    continue
                if resolved is None and inline_value is None and self._should_skip_unknown_option_value(argv, index, node):
                    index += 2
                    continue
                index += 1
                continue
            if option_mode and token in node.children:
                node = node.children[token]
                path_nodes.append(node)
                node_indices.append((node, index))
                command_indices.add(index)
            index += 1
        return CommandPathResult(node=node, path_nodes=path_nodes, command_indices=command_indices, node_indices=node_indices)

    def _should_skip_unknown_option_value(self, argv: list[str], index: int, node: CommandNode) -> bool:
        if index + 1 >= len(argv):
            return False
        next_token = argv[index + 1]
        if next_token.startswith("-") and next_token != "-":
            return False
        return next_token not in node.children

    def _raw_tail_start(self, command_path: CommandPathResult) -> int | None:
        if command_path.node.parse_options:
            return None
        return command_path.node_indices[-1][1] + 1

    def _scope_nodes_for_index(self, command_path: CommandPathResult, index: int) -> list[CommandNode]:
        return [node for node, command_index in command_path.node_indices if command_index < index]

    def _scan_global_format(self, argv: list[str], ctx: CommandContext) -> None:
        for token in argv:
            if token == "--":
                break
            base = token
            if base in {"--json", "-j"}:
                ctx.output_format = "json"
                ctx.options["json"] = True
            elif base in {"--debug", "-D"}:
                ctx.debug = True
                ctx.options["debug"] = True

    def _resolve_active_option(
        self,
        token: str,
        path_nodes: list[CommandNode],
        ctx: CommandContext,
        final_node: CommandNode,
    ) -> tuple[ResolvedOption, str | None]:
        base, inline_value = self._split_option_token(token)
        active = self._active_options(path_nodes)
        if base in active:
            return active[base], inline_value

        candidate = self._option_suggestion(base, final_node)
        valid_after = None
        if candidate is not None:
            owner = candidate.owner_path[-1] if candidate.owner_path else self.root.name
            if candidate.owner_path and candidate.owner_path not in [node.path for node in path_nodes]:
                valid_after = owner
                candidate = ResolvedOption(candidate.option, candidate.owner_path, candidate.group)
        suggestion = None
        if candidate is not None:
            suggestion = Suggestion(candidate.option.names[0], forms=list(candidate.option.names), valid_after=valid_after)
        message = f"Unknown option: {base}"
        if valid_after:
            message += f"; {candidate.option.display} must appear after {valid_after}"
        raise UsageError(
            message,
            kind="unknown_option",
            command=final_node.path,
            input=base,
            suggestion=suggestion,
            help_command=help_command(self.prog, final_node.path),
        )

    def _consume_option(
        self,
        argv: list[str],
        index: int,
        resolved: ResolvedOption,
        inline_value: str | None,
        ctx: CommandContext,
    ) -> int:
        option = resolved.option
        if inline_value is not None and not option.takes_value:
            raise UsageError(
                f"Option {option.names[0]} does not take a value",
                kind="unexpected_option_value",
                command=ctx.path,
                option=option.names[0],
                help_command=help_command(self.prog, ctx.path),
            )
        if option.action == "store_true":
            value: Any = True
            next_index = index + 1
        elif option.action == "store_false":
            value = False
            next_index = index + 1
        else:
            if inline_value is not None:
                raw_value = inline_value
                next_index = index + 1
            else:
                if index + 1 >= len(argv):
                    raise UsageError(
                        f"Option {option.names[0]} requires a value",
                        kind="missing_option_value",
                        command=ctx.path,
                        option=option.names[0],
                        help_command=help_command(self.prog, ctx.path),
                    )
                raw_value = argv[index + 1]
                next_index = index + 2
            value = self._convert_value(option, raw_value, ctx)

        if option.multiple:
            ctx.options.setdefault(option.key, []).append(value)
        else:
            ctx.options[option.key] = value
        if option.key == "json" or "--json" in option.names or "-j" in option.names:
            ctx.output_format = "json" if value else "text"
        if option.key == "debug":
            ctx.debug = bool(value)
        ctx.add_trace("option", option=option.names[0], key=option.key, value=self._trace_value(option, value))
        return next_index

    def _convert_value(self, option: Option, raw_value: str, ctx: CommandContext) -> Any:
        try:
            value = option.type(raw_value)
        except Exception as exc:
            raise UsageError(
                f"Invalid value for {option.names[0]}: {raw_value}",
                kind="invalid_option_value",
                command=ctx.path,
                option=option.names[0],
                value=raw_value,
                help_command=help_command(self.prog, ctx.path),
            ) from exc
        if option.choices is not None and value not in option.choices:
            raise UsageError(
                f"Invalid value for {option.names[0]}: {value}",
                kind="invalid_option_choice",
                command=ctx.path,
                option=option.names[0],
                value=value,
                choices=list(option.choices),
                help_command=help_command(self.prog, ctx.path),
            )
        return value

    def _apply_defaults_and_required(self, path_nodes: list[CommandNode], ctx: CommandContext) -> None:
        for resolved in self._path_options(path_nodes):
            option = resolved.option
            if option.key not in ctx.options and option.default is not None:
                ctx.options[option.key] = [] if option.multiple and option.default == [] else option.default
            if option.required and option.key not in ctx.options:
                raise UsageError(
                    f"Missing required option: {option.names[0]}",
                    kind="missing_required_option",
                    command=ctx.path,
                    option=option.names[0],
                    help_command=help_command(self.prog, ctx.path),
                )

    def _parse_positionals(self, node: CommandNode, tokens: list[str], ctx: CommandContext) -> None:
        positionals = node.positionals
        cursor = 0
        for pos in positionals:
            if pos.multiple:
                try:
                    ctx.positionals[pos.name] = [pos.type(token) for token in tokens[cursor:]]
                except Exception as exc:
                    raise UsageError(f"Invalid value for argument {pos.name}", kind="invalid_argument", command=ctx.path) from exc
                cursor = len(tokens)
                continue
            if cursor >= len(tokens):
                if pos.required:
                    raise UsageError(
                        f"Missing required argument: {pos.name}",
                        kind="missing_required_argument",
                        command=ctx.path,
                        argument=pos.name,
                        help_command=help_command(self.prog, ctx.path),
                    )
                ctx.positionals[pos.name] = None
                continue
            try:
                ctx.positionals[pos.name] = pos.type(tokens[cursor])
            except Exception as exc:
                raise UsageError(f"Invalid value for argument {pos.name}", kind="invalid_argument", command=ctx.path) from exc
            cursor += 1
        if cursor < len(tokens):
            raise UsageError(
                f"Unexpected argument: {tokens[cursor]}",
                kind="unexpected_argument",
                command=ctx.path,
                argument=tokens[cursor],
                help_command=help_command(self.prog, ctx.path),
            )

    def _run_processors(self, path_nodes: list[CommandNode], ctx: CommandContext) -> None:
        for node in path_nodes:
            for name, processor in node.processors():
                ctx.add_trace("processor", name=name, path=node.path)
                processor(ctx)

    def _validate_constraints(self, path_nodes: list[CommandNode], ctx: CommandContext) -> None:
        option_names = {resolved.option.key: list(resolved.option.names) for resolved in self._path_options(path_nodes)}
        for node in path_nodes:
            for constraint in node.constraints:
                present = [key for key in constraint.keys if key in ctx.options and ctx.options[key] not in (None, False, [])]
                if constraint.kind == "mutually_exclusive" and len(present) > 1:
                    self._raise_constraint(constraint, present, option_names, ctx)
                if constraint.kind == "requires" and present:
                    missing = [key for key in constraint.keys[1:] if key not in ctx.options or ctx.options[key] in (None, False, [])]
                    if missing:
                        self._raise_constraint(constraint, present + missing, option_names, ctx)
                if constraint.kind == "conflicts" and len(present) > 1:
                    self._raise_constraint(constraint, present, option_names, ctx)

    def _raise_constraint(self, constraint: Constraint, keys: list[str], option_names: dict[str, list[str]], ctx: CommandContext) -> None:
        options = [option_names.get(key, [key])[0] for key in keys]
        message = constraint.message or f"{options[0]} conflicts with {', '.join(options[1:])}"
        raise UsageError(
            message,
            kind="constraint_error",
            command=ctx.path,
            constraint=constraint.kind,
            group=constraint.group,
            options=options,
            help_command=help_command(self.prog, ctx.path),
        )

    def _active_options(self, path_nodes: list[CommandNode]) -> dict[str, ResolvedOption]:
        out: dict[str, ResolvedOption] = {}
        for resolved in self._path_options(path_nodes):
            for name in resolved.option.names:
                out[name] = resolved
        return out

    def _path_options(self, path_nodes: list[CommandNode]) -> list[ResolvedOption]:
        out: list[ResolvedOption] = []
        for node in path_nodes:
            for option in node.all_options():
                out.append(ResolvedOption(option, node.path, node.group_for_option(option)))
        return out

    def _command_suggestion(self, token: str, node: CommandNode) -> Suggestion | None:
        match = self._best_match(token, list(node.children))
        return Suggestion(match) if match else None

    def _option_suggestion(self, token: str, node: CommandNode) -> ResolvedOption | None:
        path_nodes = self._nodes_to(node)
        options = self._path_options(path_nodes)
        by_name = {name: resolved for resolved in options for name in resolved.option.names}
        match = self._best_match(token, list(by_name))
        return by_name[match] if match else None

    def _nodes_to(self, node: CommandNode) -> list[CommandNode]:
        nodes: list[CommandNode] = []
        current: CommandNode | None = node
        while current is not None:
            nodes.append(current)
            current = current.parent
        return list(reversed(nodes))

    def _best_match(self, value: str, candidates: list[str]) -> str | None:
        if not candidates:
            return None
        cutoff = 0.78 if len(value.strip("-")) <= 3 else 0.66
        matches = difflib.get_close_matches(value, candidates, n=1, cutoff=cutoff)
        return matches[0] if matches else None

    def _split_option_token(self, token: str) -> tuple[str, str | None]:
        if token.startswith("--") and "=" in token:
            base, _, value = token.partition("=")
            return base, value
        if token.startswith("-") and not token.startswith("--") and "=" in token:
            base, _, value = token.partition("=")
            return base, value
        return token, None

    def _option_base(self, token: str) -> str:
        return self._split_option_token(token)[0] if token.startswith("-") and token != "-" else token

    def _trace_value(self, option: Option, value: Any) -> Any:
        return "<redacted>" if option.sensitive else value
