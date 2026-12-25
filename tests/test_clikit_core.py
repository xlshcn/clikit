from __future__ import annotations

import json
from io import StringIO

import pytest

from clikit import (
    CommandAction,
    CommandApplication,
    CommandContext,
    CommandNode,
    CommandResult,
    Constraint,
    Option,
    OptionGroup,
    Positional,
    UsageError,
)


class RecordingAction(CommandAction):
    def __init__(self, payload: object | None = None) -> None:
        self.payload = payload
        self.ctx: CommandContext | None = None

    def run(self, ctx: CommandContext) -> object:
        self.ctx = ctx
        return self.payload if self.payload is not None else {"options": ctx.options, "positionals": ctx.positionals}


def build_demo_app(*, stdout: StringIO | None = None, stderr: StringIO | None = None) -> tuple[CommandApplication, dict[str, RecordingAction]]:
    stdout = stdout or StringIO()
    stderr = stderr or StringIO()
    list_action = RecordingAction()
    echo_action = RecordingAction()
    root_action = RecordingAction({"root": True})

    root = CommandNode(
        name="demo",
        description="Demo command.",
        options=[
            Option("--json", "-j", key="json", action="store_true", help="Emit JSON."),
            Option("--help", "-h", key="help", action="store_true", help="Show help."),
            Option("--debug", key="debug", action="store_true", help="Debug output."),
            Option("--env", "-e", key="env", choices=["dev", "stage"], help="Target env."),
        ],
        processor=process_global_options,
    )
    books = CommandNode(
        name="books",
        description="Book commands.",
        options=[Option("--book-id", "-id", key="book_id", help="Book id.")],
    )
    list_node = CommandNode(
        name="list",
        description="List books.",
        options=[
            pagination_group(),
            Option("--keyword", key="keywords", multiple=True, help="Keyword filter."),
            Option("--order-desc", key="order_desc", action="store_true", help="Descending order."),
            Option("--order-asc", key="order_asc", action="store_true", help="Ascending order."),
        ],
        constraints=[Constraint("mutually_exclusive", ["order_desc", "order_asc"], group="ordering")],
        action=list_action,
    )
    echo_node = CommandNode(
        name="echo",
        description="Echo args.",
        positionals=[Positional("items", multiple=True)],
        action=echo_action,
    )
    books.add_child(list_node)
    books.add_child(echo_node)
    root.add_child(books)
    root.action = root_action
    app = CommandApplication(root, prog="demo", stdout=stdout, stderr=stderr)
    return app, {"root": root_action, "list": list_action, "echo": echo_action}


def process_global_options(ctx: CommandContext) -> None:
    if "env" in ctx.options:
        ctx.options["env_name"] = ctx.options.pop("env")
        ctx.options["env_type"] = "test"


def pagination_group() -> OptionGroup:
    return OptionGroup(
        name="pagination",
        options=[
            Option("--page", key="page", type=int, help="Page number."),
            Option("--page-size", "-s", key="page_size", type=int, default=20, help="Page size."),
        ],
        processor=process_pagination,
    )


def process_pagination(ctx: CommandContext) -> None:
    if "page_size" in ctx.options and ctx.options["page_size"] <= 0:
        raise UsageError("page size must be greater than 0", kind="invalid_option_value", option="--page-size")


def test_nested_command_accepts_layered_options_after_their_declaring_command() -> None:
    app, actions = build_demo_app()

    rc = app.main(["books", "list", "-j", "-id", "bk_1", "-s=30", "--keyword", "fiction", "--keyword", "classic"])

    assert rc == 0
    ctx = actions["list"].ctx
    assert ctx is not None
    assert ctx.path == ["books", "list"]
    assert ctx.output_format == "json"
    assert ctx.options["book_id"] == "bk_1"
    assert ctx.options["page_size"] == 30
    assert ctx.options["keywords"] == ["fiction", "classic"]


def test_options_before_command_path_are_resolved_after_path_discovery() -> None:
    app, actions = build_demo_app()

    rc = app.main(["-j", "books", "-id", "bk_1", "list", "-s", "30"])

    assert rc == 0
    ctx = actions["list"].ctx
    assert ctx is not None
    assert ctx.path == ["books", "list"]
    assert ctx.output_format == "json"
    assert ctx.options["book_id"] == "bk_1"
    assert ctx.options["page_size"] == 30


def test_child_option_is_not_valid_before_declaring_command_even_after_path_discovery() -> None:
    stdout = StringIO()
    stderr = StringIO()
    app, _ = build_demo_app(stdout=stdout, stderr=stderr)

    rc = app.main(["-s", "20", "books", "list", "-j"])

    assert rc == 2
    assert stdout.getvalue() == ""
    payload = json.loads(stderr.getvalue())
    assert payload["error"]["kind"] == "unknown_option"
    assert payload["error"]["input"] == "-s"
    assert payload["error"]["suggestion"]["forms"] == ["--page-size", "-s"]
    assert payload["error"]["suggestion"]["valid_after"] == "list"


def test_child_option_before_child_command_is_usage_error_with_help() -> None:
    stdout = StringIO()
    stderr = StringIO()
    app, _ = build_demo_app(stdout=stdout, stderr=stderr)

    rc = app.main(["--page-sze", "20", "books", "list"])

    assert rc == 2
    assert stdout.getvalue() == ""
    assert stderr.getvalue() == (
        "error: unknown options --page-sze, do you mean --page-size/-s?\n       You can use 'demo books list --help' for more details.\n"
    )


def test_json_help_is_valid_json_and_includes_debug_schema() -> None:
    stdout = StringIO()
    stderr = StringIO()
    app, _ = build_demo_app(stdout=stdout, stderr=stderr)

    rc = app.main(["books", "--help", "-j", "--debug"])

    assert rc == 0
    assert stderr.getvalue() == ""
    payload = json.loads(stdout.getvalue())
    assert payload["ok"] is True
    assert payload["command"] == ["books"]
    assert payload["data"]["command"]["name"] == "books"
    assert "list" in [item["name"] for item in payload["data"]["subcommands"]]
    assert "debug_schema" in payload["meta"]["debug"]


def test_help_target_uses_command_path_regardless_of_help_position() -> None:
    for argv in (["--help", "books", "list"], ["books", "--help", "list"], ["books", "list", "--help"]):
        stdout = StringIO()
        stderr = StringIO()
        app, _ = build_demo_app(stdout=stdout, stderr=stderr)

        rc = app.main(argv)

        assert rc == 0
        assert stderr.getvalue() == ""
        assert "Usage: demo books list" in stdout.getvalue()
        assert "--page-size" in stdout.getvalue()


def test_help_includes_options_from_each_command_layer() -> None:
    stdout = StringIO()
    stderr = StringIO()
    app, _ = build_demo_app(stdout=stdout, stderr=stderr)

    rc = app.main(["books", "list", "--help"])

    assert rc == 0
    output = stdout.getvalue()
    assert "--json, -j" in output
    assert "--env, -e ENV" in output
    assert "--book-id, -id BOOK_ID" in output
    assert "--page-size, -s PAGE_SIZE" in output
    assert "--keyword KEYWORDS" in output


def test_help_target_skips_known_option_values() -> None:
    stdout = StringIO()
    stderr = StringIO()
    app, _ = build_demo_app(stdout=stdout, stderr=stderr)

    rc = app.main(["--env", "books", "--help"])

    assert rc == 0
    assert stderr.getvalue() == ""
    assert "Usage: demo <command> [options]" in stdout.getvalue()


def test_json_usage_error_writes_only_json_to_stderr() -> None:
    stdout = StringIO()
    stderr = StringIO()
    app, _ = build_demo_app(stdout=stdout, stderr=stderr)

    rc = app.main(["books", "lst", "-j"])

    assert rc == 2
    assert stdout.getvalue() == ""
    payload = json.loads(stderr.getvalue())
    assert payload["ok"] is False
    assert payload["error"]["kind"] == "unknown_command"
    assert payload["error"]["suggestion"]["replacement"] == "list"
    assert payload["error"]["help_command"] == "demo books --help"


def test_help_ignores_invalid_tail_after_reaching_valid_node() -> None:
    stdout = StringIO()
    stderr = StringIO()
    app, _ = build_demo_app(stdout=stdout, stderr=stderr)

    rc = app.main(["books", "list", "--bad", "--help"])

    assert rc == 0
    assert stderr.getvalue() == ""
    assert "Usage: demo books list" in stdout.getvalue()
    assert "--page-size" in stdout.getvalue()


def test_option_constraints_are_usage_errors_with_structured_json() -> None:
    stdout = StringIO()
    stderr = StringIO()
    app, _ = build_demo_app(stdout=stdout, stderr=stderr)

    rc = app.main(["books", "list", "--order-desc", "--order-asc", "-j"])

    assert rc == 2
    assert stdout.getvalue() == ""
    payload = json.loads(stderr.getvalue())
    assert payload["error"]["kind"] == "constraint_error"
    assert payload["error"]["constraint"] == "mutually_exclusive"
    assert payload["error"]["group"] == "ordering"
    assert payload["error"]["options"] == ["--order-desc", "--order-asc"]


def test_end_of_options_sends_tail_to_leaf_varargs() -> None:
    app, actions = build_demo_app()

    rc = app.main(["books", "echo", "--", "--not-an-option", "value"])

    assert rc == 0
    ctx = actions["echo"].ctx
    assert ctx is not None
    assert ctx.positionals["items"] == ["--not-an-option", "value"]


def test_registration_rejects_duplicate_option_names_on_same_path() -> None:
    root = CommandNode(name="demo", options=[Option("--debug", key="debug", action="store_true")])
    child = CommandNode(name="child", options=[Option("--debug", key="child_debug", action="store_true")], action=RecordingAction())
    root.add_child(child)

    with pytest.raises(ValueError, match="duplicate option"):
        CommandApplication(root)


def test_group_without_default_action_shows_help() -> None:
    stdout = StringIO()
    stderr = StringIO()
    app, _ = build_demo_app(stdout=stdout, stderr=stderr)

    rc = app.main(["books"])

    assert rc == 0
    assert stderr.getvalue() == ""
    assert "Usage: demo books <command> [options]" in stdout.getvalue()
    assert "list" in stdout.getvalue()


def test_single_command_app_runs_root_action() -> None:
    action = RecordingAction()
    root = CommandNode(
        name="single",
        options=[Option("--name", key="name", required=True), Option("--mode", key="mode", choices=["fast", "safe"])],
        action=action,
    )
    app = CommandApplication(root, prog="single")

    rc = app.main(["--name", "task", "--mode=safe"])

    assert rc == 0
    assert action.ctx is not None
    assert action.ctx.options == {"name": "task", "mode": "safe"}


def test_default_action_runs_when_group_has_explicit_default() -> None:
    action = RecordingAction()
    root = CommandNode(name="demo", default_action=action)
    root.add_child(CommandNode(name="child", action=RecordingAction()))
    app = CommandApplication(root, prog="demo")

    rc = app.main([])

    assert rc == 0
    assert action.ctx is not None
    assert action.ctx.path == []


def test_parent_positional_remains_available_when_parent_has_children() -> None:
    parent_action = RecordingAction()
    child_action = RecordingAction()
    root = CommandNode(name="demo")
    parent = CommandNode(
        name="items",
        positionals=[Positional("item_id", required=False)],
        action=parent_action,
    )
    parent.add_child(CommandNode(name="create", action=child_action))
    root.add_child(parent)
    app = CommandApplication(root, prog="demo")

    rc = app.main(["items", "item_1"])

    assert rc == 0
    assert parent_action.ctx is not None
    assert parent_action.ctx.positionals["item_id"] == "item_1"
    assert child_action.ctx is None


def test_intent_router_can_select_default_child() -> None:
    exec_action = RecordingAction()
    repl_action = RecordingAction()

    def route(argv: list[str], ctx: CommandContext) -> list[str] | None:
        return ["exec", *argv] if "-c" in argv else ["repl", *argv]

    root = CommandNode(name="shell", intent_router=route)
    root.add_child(CommandNode(name="exec", options=[Option("-c", "--command", key="command")], action=exec_action))
    root.add_child(CommandNode(name="repl", action=repl_action))
    app = CommandApplication(root, prog="shell")

    rc = app.main(["-c", "echo(1)"])

    assert rc == 0
    assert exec_action.ctx is not None
    assert exec_action.ctx.path == ["exec"]
    assert exec_action.ctx.options["command"] == "echo(1)"
    assert repl_action.ctx is None


def test_sensitive_values_are_redacted_in_json_debug_trace() -> None:
    stdout = StringIO()
    stderr = StringIO()
    action = RecordingAction({"done": True})
    root = CommandNode(
        name="login",
        options=[
            Option("--json", "-j", key="json", action="store_true"),
            Option("--debug", key="debug", action="store_true"),
            Option("--password", key="password", sensitive=True),
        ],
        action=action,
    )
    app = CommandApplication(root, prog="login", stdout=stdout, stderr=stderr)

    rc = app.main(["--password", "secret", "-j", "--debug"])

    assert rc == 0
    payload = json.loads(stdout.getvalue())
    assert payload["meta"]["debug"]["parse_trace"][0]["value"] == "<redacted>"
    assert "secret" not in stdout.getvalue()


def test_invalid_choice_returns_usage_error() -> None:
    stdout = StringIO()
    stderr = StringIO()
    root = CommandNode(
        name="single",
        options=[Option("--mode", key="mode", choices=["fast", "safe"])],
        action=RecordingAction(),
    )
    app = CommandApplication(root, prog="single", stdout=stdout, stderr=stderr)

    rc = app.main(["--mode", "slow"])

    assert rc == 2
    assert stderr.getvalue() == ("error: Invalid value for --mode: slow\n       You can use 'single --help' for more details.\n")


def test_leaf_can_capture_raw_tail_without_parsing_options() -> None:
    action = RecordingAction()
    root = CommandNode(name="demo")
    root.add_child(
        CommandNode(
            name="plugin",
            positionals=[Positional("plugin_args", multiple=True)],
            parse_options=False,
            action=action,
        )
    )
    app = CommandApplication(root, prog="demo")

    rc = app.main(["plugin", "query", "--json", "--unknown", "value"])

    assert rc == 0
    assert action.ctx is not None
    assert action.ctx.positionals["plugin_args"] == ["query", "--json", "--unknown", "value"]


def test_action_can_handle_its_own_json_output() -> None:
    class HandledAction(CommandAction):
        def run(self, ctx: CommandContext) -> CommandResult:
            return CommandResult(exit_code=7, output_handled=True)

    stdout = StringIO()
    stderr = StringIO()
    root = CommandNode(
        name="demo",
        options=[Option("--json", "-j", key="json", action="store_true")],
        action=HandledAction(),
    )
    app = CommandApplication(root, prog="demo", stdout=stdout, stderr=stderr)

    rc = app.main(["-j"])

    assert rc == 7
    assert stdout.getvalue() == ""
    assert stderr.getvalue() == ""


def test_json_option_name_sets_output_format_even_with_custom_key() -> None:
    action = RecordingAction()
    root = CommandNode(
        name="demo",
        options=[Option("--json", "-j", key="as_json", action="store_true")],
        action=action,
    )
    app = CommandApplication(root, prog="demo")

    rc = app.main(["--json"])

    assert rc == 0
    assert action.ctx is not None
    assert action.ctx.output_format == "json"
    assert action.ctx.options["as_json"] is True


def test_human_error_is_red_on_tty() -> None:
    class TTYStringIO(StringIO):
        def isatty(self) -> bool:
            return True

    stdout = StringIO()
    stderr = TTYStringIO()
    app, _ = build_demo_app(stdout=stdout, stderr=stderr)

    rc = app.main(["books", "lst"])

    assert rc == 2
    assert stderr.getvalue().startswith("\033[31merror: unknown command lst, do you mean list?")
    assert stderr.getvalue().endswith("for more details.\n\033[0m")
