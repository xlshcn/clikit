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

## YAML configuration

```python
from clikit.config import load_config_document

document = load_config_document("config.yaml", variables={"STAGE": "local"})
print(document.path)
for override in document.overrides:
    print(override.path)
```

Read the merged mapping from `document.data`. Variables default to the process
environment. An explicit mapping, even an empty one, replaces that environment
for YAML expansion. Supported forms include `$VAR`, `${VAR}`, `${VAR:-default}`
and `${VAR:?error}`.

Use `import` with a relative YAML path or an ordered list of paths. Later
mapping fragments override earlier values. The loader detects cycles, resolves
quoted `"&section.key"` and inline `${&section.key}` references, and validates
quoted `"@file"` paths relative to the declaring file. Pass
`source_sections=("prompts",)` to attach `__config_dir` and `__config_file`
to selected sections.

Catch `ConfigError` (including `ConfigValidationError`) for invalid documents
and `FileNotFoundError` for missing YAML files. For custom validation, use
`load_yaml_with_imports`, `merge_imported_sections` and `resolve_references`
separately.

For credentials or other untrusted strings, parse first with
`load_config_document(path, expand_variables=False)`, apply any overrides,
then call `expand_values(document.data, expand_user=True)`. This expands
variables once in string values, preserving mapping keys and YAML types.
Import paths still support variables. Use `load_yaml_file(path, expand_variables=False)`
for plain manifests without imports or references. `save_yaml_file(path, data)`
writes a mapping of plain YAML values.
Pass `literal_keys=("password",)` to exclude those fields from reference
resolution and file validation, including inside imported documents.

Boolean switches take no value. Use `--all` to enable the switch and omit it
to use its default. For explicit on/off forms use `boolean_option("--all")`
and pass `--all` or `--no-all`. Attached values such as `--all=false` are
rejected with `unexpected_option_value` and exit code 2.
