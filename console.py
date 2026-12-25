from __future__ import annotations

import os
import sys
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from typing import IO, Any

try:
    from rich.console import Console as RichConsole
    from rich.table import Table
except Exception:  # pragma: no cover - rich is available in this repo, fallback keeps clikit importable.  # noqa: BLE001
    RichConsole = None
    Table = None


class Console:
    def __init__(self, *, stream: IO[str] | None = None, color: bool | None = None, compact: bool = False) -> None:
        self.stream = stream if stream is not None else sys.stderr
        self.color = bool(self.stream.isatty()) and os.environ.get("NO_COLOR") is None if color is None else color
        self.compact = compact
        self._rich = RichConsole(file=self.stream) if RichConsole is not None else None

    def paint(self, code: str, text: str) -> str:
        return f"\x1b[{code}m{text}\x1b[0m" if self.color else text

    def write(self, message: str = "", *, end: str = "\n") -> None:
        self.stream.write(message + end)
        self.stream.flush()

    def print(self, message: str = "") -> None:
        self.write(message)

    def info(self, message: str = "") -> None:
        self.print(message)

    def success(self, message: str) -> None:
        self.print(self.paint("32", f"✓ {message}"))

    def warn(self, message: str) -> None:
        self.print(self.paint("33", f"▫ {message}"))

    def error(self, message: str) -> None:
        self.print(self.paint("1;31", f"✗ {message}"))

    def verbose(self, message: str) -> None:
        self.print(self.paint("90", message))

    def debug(self, message: str) -> None:
        self.print(self.paint("36", f"DEBUG: {message}"))

    def heading(self, message: str) -> None:
        if self._rich is not None:
            self._rich.print(f"[bold cyan]{message}[/bold cyan]")
            return
        self.print(message)

    def key_values(self, fields: dict[str, Any], *, title: str | None = None) -> None:
        if title:
            self.heading(title)
        if self.compact:
            for key, value in fields.items():
                self.print(f"{key}: {'' if value is None else value}")
            return
        rows = [(key, "" if value is None else value) for key, value in fields.items()]
        self.table(["key", "value"], rows)

    def sections(self, sections: Sequence[tuple[str, str]]) -> None:
        for index, (title, body) in enumerate(sections):
            if index:
                self.print()
            self.heading(title)
            self.print(body)

    def table(
        self,
        columns: Sequence[str],
        rows: Sequence[Sequence[object]],
        *,
        title: str = "",
        headers: bool = True,
        box: bool = True,
    ) -> None:
        if self._rich is None or Table is None:
            if title:
                self.print(title)
            if headers:
                self.print("\t".join(columns))
            for row in rows:
                self.print("\t".join(str(item) for item in row))
            return
        table_kwargs: dict[str, Any] = {"title": title or None, "show_header": headers}
        if not box:
            table_kwargs["box"] = None
        table = Table(**table_kwargs)
        for column in columns:
            table.add_column(column, overflow="fold")
        for row in rows:
            table.add_row(*(str(item) for item in row))
        self._rich.print(table)

    @contextmanager
    def spinner(self, message: str) -> Iterator[None]:
        if self.compact:
            self.print(f"{message}...")
            yield
            return
        if self._rich is None:
            self.print(message)
            yield
            return
        with self._rich.status(message):
            yield
