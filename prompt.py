"""Interactive prompt helpers: confirm, free-text, password, choice.

All prompts write to :data:`sys.stderr` so they do not pollute piped stdout,
and read from :data:`sys.stdin` via :func:`input` (or :func:`getpass.getpass`
for passwords). A non-interactive stdin (EOF) falls back to the supplied
``default`` when one is given, otherwise raises :class:`EOFError`.
"""

from __future__ import annotations

import getpass
import sys
from collections.abc import Sequence


def _ask(prompt: str, *, prefill: str = "") -> str:
    if prefill and sys.stdin.isatty() and sys.stderr.isatty():
        from prompt_toolkit import PromptSession
        from prompt_toolkit.output import create_output

        return PromptSession(output=create_output(stdout=sys.stderr)).prompt(prompt, default=prefill)
    sys.stderr.write(prompt)
    sys.stderr.flush()
    return input()


def confirm(question: str, *, default: bool = True) -> bool:
    """Yes/no prompt.

    Show the default explicitly and prefill it in supported interactive
    terminals. Empty input or EOF keeps the caller's default unchanged.
    """
    default_answer = "Y" if default else "N"
    suffix = f" [Y/N] (default: {default_answer}): "
    while True:
        try:
            answer = _ask(question + suffix, prefill=default_answer).strip().lower()
        except EOFError:
            return default
        if not answer:
            return default
        if answer in ("y", "yes"):
            return True
        if answer in ("n", "no"):
            return False
        sys.stderr.write("Please answer Y or N.\n")


def ask(question: str, *, default: str | None = None, default_display: str | None = None) -> str:
    """Free-text prompt.

    If ``default`` is provided it is shown as ``[default]`` and returned on
    empty input or EOF. With no default, EOF re-raises.
    """
    display = default if default_display is None else default_display
    suffix = f" [{display}] " if default is not None else " "
    try:
        answer = _ask(question + suffix).strip()
    except EOFError:
        if default is None:
            raise
        return default
    return answer or (default or "")


def ask_password(question: str = "password: ") -> str:
    """Password prompt with no echo (delegates to :func:`getpass.getpass`)."""
    return getpass.getpass(question)


def choose(
    question: str,
    options: Sequence[str],
    *,
    default: int | None = None,
) -> str:
    """Numbered single-choice prompt; returns the chosen option string.

    ``default`` is the index of the pre-selected option, used on empty input
    or EOF. Without a default, EOF re-raises and empty input re-prompts.
    """
    if not options:
        raise ValueError("options must not be empty")
    if default is not None and not 0 <= default < len(options):
        raise ValueError(f"default index {default} out of range")

    sys.stderr.write(question + "\n")
    for i, opt in enumerate(options, 1):
        marker = "*" if default is not None and i - 1 == default else " "
        sys.stderr.write(f" {marker} {i}) {opt}\n")
    sys.stderr.flush()

    while True:
        try:
            answer = _ask("> ").strip()
        except EOFError:
            if default is not None:
                return options[default]
            raise
        if not answer:
            if default is not None:
                return options[default]
            continue
        if answer.isdigit():
            idx = int(answer) - 1
            if 0 <= idx < len(options):
                return options[idx]
        sys.stderr.write("invalid choice\n")
