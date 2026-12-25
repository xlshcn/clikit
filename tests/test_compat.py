"""Contracts supported by the original flat-layout clikit package."""

from io import StringIO

import pytest

from clikit import CommandApplication, CommandNode, Option, Positional, Spinner, flag
from clikit.parser import CommandParser
from clikit.spinner import get_active_spinner


def test_alias_and_original_positional_constructor():
    class Action:
        def run(self, ctx):
            assert ctx.path == ["run"]
            assert ctx.positionals == {"file": "f"}
            assert ctx.options == {"tag": [1, 2], "quiet": False}
            return 7

    quiet = flag("-q", "--quiet")
    tag = Option("-t", "--tag", type=int, action="append")
    root = CommandNode("tool", options=[quiet])
    leaf = CommandNode("run", "Run", [tag], {}, Action(), None, [Positional("file")])
    root.add_child(leaf, aliases=["r"])
    assert root.children["r"] is leaf
    assert leaf.visible_options() == [quiet, tag]
    assert CommandParser(root).parse(["r", "f"]).node is leaf
    app = CommandApplication(root)
    assert app.main(["r", "-t", "1", "--tag=2", "f"]) == 7
    assert app.help_text(root).count("Run") == 1
    with pytest.raises(ValueError):
        root.add_child(CommandNode("fail"), aliases=["r"])
    assert "fail" not in root.children


def test_manual_spinner_and_context_manager():
    stream = StringIO()
    spinner = Spinner("start", stream=stream, enabled=False)
    assert not spinner.enabled
    spinner.start()
    spinner.start()
    spinner.update("working")
    spinner.update("working")
    spinner.write_line("done")
    spinner.close()
    spinner.close()
    assert stream.getvalue().splitlines() == ["start", "working", "done"]
    with spinner, spinner.pause():
        assert get_active_spinner() is spinner
    assert get_active_spinner() is None
