"""Threaded waiting-spinner usable as a context manager.

When the target stream is a TTY a braille-frame spinner is animated; on
non-TTY streams (CI, log files, captured tests) the spinner degrades to a
line for each update so output stays readable.

Typical use::

    from clikit.spinner import Spinner

    console = Console()
    with Spinner("loading data", console=console):
        load_data()
    # on success → console.success("loading data")
    # on error   → console.error("loading data")  and the exception propagates
"""

from __future__ import annotations

import contextlib
import itertools
import sys
import threading
from collections.abc import Iterator
from types import TracebackType
from typing import IO, Self

from .console import Console

FRAMES = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
FRAME_INTERVAL = 0.08

# LIFO stack of active spinners. ``prompt._ask`` pauses the top-most one
# so interactive prompts (e.g. release-difference confirm) are not
# overdrawn by the spinner's redraw loop. Manipulated only from the
# thread that entered/exits the spinner context.
_active_spinners: list[Spinner] = []


def get_active_spinner() -> Spinner | None:
    """Return the most recently entered spinner, or None."""
    return _active_spinners[-1] if _active_spinners else None


class Spinner:
    """Animated waiting indicator.

    Args:
        message:  text shown next to the spinner.
        stream:   output stream; defaults to :data:`sys.stderr`.
        console:  optional :class:`Console` used to print a final
                  success/error line on exit. If omitted, no final line
                  is written.
        enabled:  force on/off. When ``None`` (default), the spinner
                  animates only if ``stream`` is a TTY.
        interval: seconds between frame updates.
    """

    def __init__(
        self,
        message: str = "",
        *,
        stream: IO[str] | None = None,
        console: Console | None = None,
        enabled: bool | None = None,
        interval: float = FRAME_INTERVAL,
    ) -> None:
        self._message = message
        self._stream: IO[str] = stream if stream is not None else sys.stderr
        self._console = console
        self._interval = interval
        if enabled is None:
            try:
                enabled = bool(self._stream.isatty())
            except (AttributeError, ValueError):
                enabled = False
        self._enabled = enabled
        self._stop = threading.Event()
        self._paused = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()

    @property
    def message(self) -> str:
        return self._message

    @property
    def enabled(self) -> bool:
        """True when the spinner animates (TTY) instead of printing lines."""
        return self._enabled

    def update(self, message: str) -> None:
        """Replace the text shown next to the spinner."""
        with self._lock:
            if message == self._message:
                return
            self._message = message
        if not self._enabled:
            self._write(f"{message}\n")

    def write_line(self, text: str) -> None:
        """Print a permanent line without breaking the animation."""
        with self._lock:
            self._draw_prefix()
            self._write(f"{text.rstrip()}\n")

    def start(self) -> None:
        """Begin animating (idempotent)."""
        if self in _active_spinners:
            return
        if self._enabled:
            self._stop.clear()
            self._thread = threading.Thread(target=self._run, daemon=True)
            self._thread.start()
        elif self._message:
            self._write(f"{self._message}\n")

        _active_spinners.append(self)

    def __enter__(self) -> Self:
        self.start()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        self.close()
        if self._console is not None:
            if exc_type is None:
                self._console.success(self._message)
            else:
                self._console.error(self._message)

    @contextlib.contextmanager
    def pause(self) -> Iterator[None]:
        """Suspend the spinner's draw loop for the duration of the block.

        Used by interactive prompts so the prompt text isn't immediately
        overwritten by the next animation frame. Safe to call when the
        spinner is disabled (non-TTY) — degrades to a no-op.
        """
        if not self._enabled or self._thread is None:
            yield
            return
        self._paused.set()
        # Clear the current spinner line so the prompt starts on a clean row.
        self._stream.write("\r\x1b[K")
        self._stream.flush()
        try:
            yield
        finally:
            self._paused.clear()

    def close(self) -> None:
        """Stop animating and erase the spinner line (idempotent)."""
        with contextlib.suppress(ValueError):
            _active_spinners.remove(self)
        self._stop.set()
        thread, self._thread = self._thread, None
        if thread is None:
            return
        thread.join()
        self._write("\r\x1b[K")

    # ------------------------------------------------------------ internals

    def _write(self, text: str) -> None:
        with contextlib.suppress(ValueError, OSError):  # pragma: no cover - closed stream
            self._stream.write(text)
            self._stream.flush()

    def _draw_prefix(self) -> None:
        if self._thread is not None:
            self._stream.write("\r\x1b[K")

    def _run(self) -> None:
        for frame in itertools.cycle(FRAMES):
            if self._stop.is_set():
                return
            with self._lock:
                if not self._paused.is_set():
                    self._write(f"\r{frame} {self._message}\x1b[K")
            self._stop.wait(self._interval)
