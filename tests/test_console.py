from __future__ import annotations

from io import StringIO

from clikit.console import Console


def test_console_heading_key_values_and_spinner_write_to_configured_stream() -> None:
    stream = StringIO()
    console = Console(stream=stream)
    console._rich = None

    console.heading("Book")
    console.key_values({"id": "bk_1", "title": "Example"})
    with console.spinner("loading"):
        pass

    assert stream.getvalue() == "Book\nkey\tvalue\nid\tbk_1\ntitle\tExample\nloading\n"


def test_console_table_can_render_without_headers_or_box() -> None:
    stream = StringIO()
    console = Console(stream=stream)
    console._rich = None

    console.table(["key", "value"], [("total", 5), ("updated", 5)], headers=False, box=False)

    assert stream.getvalue() == "total\t5\nupdated\t5\n"


def test_console_statuses_use_consistent_colored_prefixes() -> None:
    stream = StringIO()
    console = Console(stream=stream, color=True)

    console.success("done")
    console.warn("review this")
    console.error("failed")

    assert stream.getvalue() == "\x1b[32m✓ done\x1b[0m\n\x1b[33m▫ review this\x1b[0m\n\x1b[1;31m✗ failed\x1b[0m\n"


def test_console_status_prefixes_are_preserved_without_color() -> None:
    stream = StringIO()
    console = Console(stream=stream, color=False)

    console.success("done")
    console.warn("review this")
    console.error("failed")

    assert stream.getvalue() == "✓ done\n▫ review this\n✗ failed\n"


def test_console_verbose_and_debug_styles() -> None:
    stream = StringIO()
    console = Console(stream=stream, color=True)

    console.verbose("details")
    console.debug("request")

    assert stream.getvalue() == "\x1b[90mdetails\x1b[0m\n\x1b[36mDEBUG: request\x1b[0m\n"
