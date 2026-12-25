from __future__ import annotations

from .command import CommandNode
from .options import Option


def help_command(prog: str, path: list[str]) -> str:
    return " ".join([prog, *path, "--help"])


def render_text_help(prog: str, node: CommandNode) -> str:
    usage_parts = [prog, *node.path]
    options = node.visible_options()
    if node.children:
        usage_parts.append("<command>")
    if options:
        usage_parts.append("[options]")
    if node.positionals:
        for pos in node.positionals:
            name = pos.name.upper() + ("..." if pos.multiple else "")
            usage_parts.append(name if pos.required else f"[{name}]")
    lines = [f"Usage: {' '.join(usage_parts)}", ""]
    if node.description:
        lines.extend([node.description, ""])
    if node.children:
        lines.append("Commands:")
        children = node.primary_children()
        width = max((len(child.name) for child in children), default=0)
        for child in children:
            lines.append(f"  {child.name.ljust(width)}  {child.description}")
        lines.append("")
    if options:
        lines.append("Options:")
        for option in options:
            lines.append(f"  {format_option(option).ljust(24)} {option.help}")
        lines.append("")
    if node.positionals:
        lines.append("Arguments:")
        for positional in node.positionals:
            lines.append(f"  {positional.name.ljust(24)} {positional.help}")
        lines.append("")
    if node.examples:
        lines.append("Examples:")
        lines.extend(f"  {example}" for example in node.examples)
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def render_json_help(node: CommandNode, *, debug: bool = False) -> dict[str, object]:
    data: dict[str, object] = {
        "command": node.to_schema(debug=debug),
        "subcommands": [
            {"name": child.name, "description": child.description, "has_default": child.default_action is not None}
            for child in node.primary_children()
        ],
        "options": node.to_schema(debug=debug)["options"],
        "positionals": node.to_schema(debug=debug)["positionals"],
        "examples": node.examples,
    }
    return data


def format_option(option: Option) -> str:
    label = ", ".join(option.names)
    if option.takes_value:
        label += f" {option.metavar or option.key.upper()}"
    return label
