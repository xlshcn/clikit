# clikit

Build Python command trees with typed options, positional arguments, aliases,
processors, structured help, JSON output and terminal prompts. Requires Python 3.12+.

Install with `uv pip install .` or include this checkout as a uv workspace
member. A checkout named `clikit` also supports the original import style
with its parent directory on the Python search path.

```python
from clikit import CommandApplication, CommandNode, Option


class Echo:
    def run(self, ctx):
        for word in ctx.options.get("word", []):
            print(word)
        return 0


root = CommandNode("example")
root.add_child(
    CommandNode("echo", options=[Option("--word", action="append")], action=Echo()),
    aliases=["e"],
)
raise SystemExit(CommandApplication(root).main())
```

Integer action results are exit codes. Wrap integer payloads in
`CommandResult(data=value)` to emit them as JSON. Use `visible_options()` for
the inherited options and `resolved_options()` to include owner paths and
option groups. Pass extended node parameters such as `option_groups` and
`processor` by keyword to preserve the original positional constructor.

Run `uv run --with pytest pytest -q` for tests and `uv build --wheel` to package.
