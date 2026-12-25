from __future__ import annotations

import sys
from typing import TextIO

from .command import CommandNode
from .context import CommandContext
from .errors import CommandError, ExecutionError, UsageError
from .help import render_json_help, render_text_help
from .output import CommandResult, context_meta, error_envelope, success_envelope, write_json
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
        self._current_argv: list[str] = []
        self._validate_tree()
        self.parser = CommandParser(root, prog=self.prog)

    def main(self, argv: list[str] | None = None) -> int:
        argv = list(sys.argv[1:] if argv is None else argv)
        if self.root.intent_router is not None:
            routed = self.root.intent_router(list(argv), CommandContext(path=[], raw_tokens=list(argv)))
            if routed is not None:
                argv = routed
        self._current_argv = list(argv)
        try:
            result = self.parser.parse(argv)
            ctx = result.ctx
            if result.help_requested:
                return self._render_help(result.node, ctx)

            action = result.node.action or result.node.default_action
            if action is None:
                return self._render_help(result.node, ctx)
            data = action.run(ctx)
            # Plain integers have always been process exit codes.
            if type(data) is int:
                return data
            if isinstance(data, CommandResult):
                if data.output_handled:
                    return data.exit_code
                if ctx.output_format == "json":
                    write_json(self.stdout, success_envelope(ctx.path, data.data, context_meta(ctx)))
                return data.exit_code
            if ctx.output_format == "json":
                write_json(self.stdout, success_envelope(ctx.path, data, context_meta(ctx)))
            return 0
        except UsageError as exc:
            return self._handle_error(exc)
        except CommandError as exc:
            return self._handle_error(exc)
        except KeyboardInterrupt:
            return 130
        except Exception as exc:  # noqa: BLE001
            return self._handle_error(ExecutionError(str(exc)))

    def help_text(self, node: CommandNode) -> str:
        return render_text_help(self.prog, node)

    def _render_help(self, node: CommandNode, ctx: CommandContext) -> int:
        if ctx.output_format == "json":
            meta = context_meta(ctx)
            if ctx.debug:
                meta.setdefault("debug", {})["debug_schema"] = node.to_schema(debug=True).get("debug_schema", {})
            write_json(self.stdout, success_envelope(node.path, render_json_help(node, debug=ctx.debug), meta))
            return 0
        self.stdout.write(self.help_text(node))
        return 0

    def _handle_error(self, error: CommandError) -> int:
        json_mode = self._error_json_mode(error)
        if json_mode:
            write_json(self.stderr, error_envelope(error))
            return error.exit_code
        self._write_human_error(error)
        return error.exit_code

    def _write_human_error(self, error: CommandError) -> None:
        message = self._human_error_message(error)
        if self._stderr_supports_color():
            message = f"\033[31m{message}\033[0m"
        self.stderr.write(message)

    def _human_error_message(self, error: CommandError) -> str:
        first_line = f"error: {error.message}"
        suggestion = error.details.get("suggestion")
        if suggestion is not None:
            forms = self._suggestion_forms(suggestion)
            if error.kind == "unknown_option":
                target = error.details.get("input") or getattr(suggestion, "replacement", "")
                first_line = f"error: unknown options {target}, do you mean {'/'.join(forms)}?"
            else:
                target = error.details.get("input") or error.message
                first_line = f"error: unknown command {target}, do you mean {'/'.join(forms)}?"
        help_cmd = error.details.get("help_command")
        if help_cmd:
            return f"{first_line}\n       You can use '{help_cmd}' for more details.\n"
        return f"{first_line}\n"

    def _suggestion_forms(self, suggestion: object) -> list[str]:
        forms = list(getattr(suggestion, "forms", None) or [getattr(suggestion, "replacement", "")])
        long_forms = [item for item in forms if item.startswith("--")]
        short_forms = [item for item in forms if item.startswith("-") and not item.startswith("--")]
        other_forms = [item for item in forms if not item.startswith("-")]
        return [*long_forms, *short_forms, *other_forms]

    def _stderr_supports_color(self) -> bool:
        isatty = getattr(self.stderr, "isatty", None)
        return bool(isatty and isatty())

    def _error_json_mode(self, error: CommandError) -> bool:
        return self._argv_has_json(self._current_argv)

    def _argv_has_json(self, argv: list[str]) -> bool:
        for token in argv:
            if token == "--":
                break
            if token in {"--json", "-j"}:
                return True
        return False

    def _validate_tree(self) -> None:
        self._validate_node(self.root, [], {}, {}, {})

    def _validate_node(
        self,
        node: CommandNode,
        path: list[str],
        long_names: dict[str, str],
        short_names: dict[str, str],
        keys: dict[str, tuple[str, set[str]]],
    ) -> None:
        current_path = [*path, node.name] if node.parent is not None else []
        local_long = dict(long_names)
        local_short = dict(short_names)
        local_keys = {key: (path_label, set(actions)) for key, (path_label, actions) in keys.items()}
        for option in node.all_options():
            for name in option.long_names:
                if name in local_long:
                    raise ValueError(f"duplicate option `{name}` on path `{self._path_label(current_path)}`")
                local_long[name] = self._path_label(current_path)
            for name in option.short_names:
                if name in local_short:
                    raise ValueError(f"duplicate option `{name}` on path `{self._path_label(current_path)}`")
                local_short[name] = self._path_label(current_path)
            if option.key in local_keys:
                _existing_path, actions = local_keys[option.key]
                if actions | {option.action} == {"store_true", "store_false"}:
                    actions.add(option.action)
                    continue
                raise ValueError(f"duplicate option key `{option.key}` on path `{self._path_label(current_path)}`")
            local_keys[option.key] = (self._path_label(current_path), {option.action})
        for child in node.primary_children():
            self._validate_node(child, current_path, local_long, local_short, local_keys)

    def _path_label(self, path: list[str]) -> str:
        return " ".join([self.prog, *path])
