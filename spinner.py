"""Threaded waiting spinner usable as a context manager.

A TTY stream gets an animated braille spinner that redraws in place; on
non-TTY streams (CI, captured output, log files) every update degrades to a
plain line so nothing is lost and the output stays readable.

Typical use::

    from clikit import Spinner

    with Spinner("fetching data") as spinner:
        for page in pages:
            spinner.update(f"fetching data: page {page}")
    # the animated line is cleared on exit; call spinner.write_line() for
    # lines that should stay above the spinner while it runs.
"""

from __future__ import annotations

import contextlib
import itertools
import sys
import threading
import time
from types import TracebackType
from typing import IO

FRAMES = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
FRAME_INTERVAL = 0.08


def _isatty(stream: IO[str]) -> bool:
    try:
        return bool(stream.isatty())
    except (AttributeError, ValueError):  # pragma: no cover - exotic streams
        return False


class Spinner:
    """Animated waiting indicator.

    Args:
        message:  text shown next to the spinner.
        stream:   output stream; defaults to :data:`sys.stderr`.
        enabled:  force on/off. ``None`` (default) animates only when
                  ``stream`` is a TTY; when disabled every ``update()``
                  prints its own line instead.
        interval: seconds between animation frames.
    """

    def __init__(
        self,
        message: str = "",
        *,
        stream: IO[str] | None = None,
        enabled: bool | None = None,
        interval: float = FRAME_INTERVAL,
    ) -> None:
        self._message = message
        self._stream: IO[str] = sys.stderr if stream is None else stream
        self._interval = interval
        self._enabled = _isatty(self._stream) if enabled is None else enabled
        self._stop = threading.Event()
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
        if self._thread is not None:
            return
        if self._enabled:
            self._stop.clear()
            self._thread = threading.Thread(target=self._run, daemon=True)
            self._thread.start()
        elif self._message:
            self._write(f"{self._message}\n")

    def __enter__(self) -> Spinner:
        self.start()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        self.close()

    def close(self) -> None:
        """Stop animating and erase the spinner line (idempotent)."""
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
                message = self._message
                self._stream.write(f"\r{frame} {message}\x1b[K")
                self._stream.flush()
            time.sleep(self._interval)
