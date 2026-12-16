"""Thread-safe console capture for the bridge's GUI log pane.

The bridge is packaged as a windowed application, so there is no console
window.  Flask/Werkzeug still write their startup and request messages to
``sys.stdout``/``sys.stderr``, and the bridge's logging handler writes its
live console blocks to stderr.  ``capture_console`` temporarily replaces both
streams with objects that feed a shared :class:`UiLogBus`.  The Tk main thread
drains that bus into the dark, colored log pane at the bottom of the control
panel.  ANSI SGR color codes are kept for the Tk renderer; other terminal
control sequences are dropped.
"""

from __future__ import annotations

import io
import re
import sys
import threading
from contextlib import contextmanager
from typing import Iterator, List

_ANSI_RE = re.compile(
    r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07]*(?:\x07|\x1b\\))"
)
_SGR_RE = re.compile(r"\x1b\[[0-9;]*m")
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

#: Bound startup/API output that accumulates before Tk can drain it.
MAX_PENDING_CHARS = 1_000_000


def _sanitize(text: str) -> str:
    """Normalize newlines, keep SGR colors, and escape other control bytes."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    parts: List[str] = []
    last = 0
    for match in _ANSI_RE.finditer(text):
        parts.append(
            _CONTROL_RE.sub(
                lambda control: f"\\x{ord(control.group(0)):02x}",
                text[last : match.start()],
            )
        )
        token = match.group(0)
        if _SGR_RE.fullmatch(token):
            parts.append(token)
        last = match.end()
    parts.append(
        _CONTROL_RE.sub(
            lambda control: f"\\x{ord(control.group(0)):02x}", text[last:]
        )
    )
    return "".join(parts)


class UiLogBus:
    """A bounded, thread-safe text queue consumed by the Tk log pane."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._chunks: List[str] = []
        self._pending_chars = 0

    def write(self, text: str) -> int:
        if not isinstance(text, str):
            text = str(text)
        if not text:
            return 0
        cleaned = _sanitize(text)
        if not cleaned:
            return len(text)
        with self._lock:
            self._chunks.append(cleaned)
            self._pending_chars += len(cleaned)
            if self._pending_chars > MAX_PENDING_CHARS:
                combined = "".join(self._chunks)[-MAX_PENDING_CHARS:]
                self._chunks = [combined]
                self._pending_chars = len(combined)
        return len(text)

    def drain(self) -> str:
        with self._lock:
            if not self._chunks:
                return ""
            text = "".join(self._chunks)
            self._chunks.clear()
            self._pending_chars = 0
            return text

    def clear(self) -> None:
        with self._lock:
            self._chunks.clear()
            self._pending_chars = 0

    @property
    def pending_chars(self) -> int:
        with self._lock:
            return self._pending_chars


class UiStream:
    """Minimal text stream that forwards writes to a :class:`UiLogBus`."""

    encoding = "utf-8"
    errors = "replace"

    def __init__(self, bus: UiLogBus, name: str) -> None:
        self._bus = bus
        self.name = f"<ui-{name}>"

    def write(self, text: str) -> int:
        return self._bus.write(text)

    def writelines(self, lines: List[str]) -> None:
        for line in lines:
            self.write(line)

    def flush(self) -> None:
        return None

    def close(self) -> None:
        return None

    def isatty(self) -> bool:
        return False

    def fileno(self) -> int:
        raise io.UnsupportedOperation("fileno")

    def reconfigure(self, **kwargs: object) -> None:
        return None

    def readable(self) -> bool:
        return False

    def writable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return False

    @property
    def closed(self) -> bool:
        return False


_BUS = UiLogBus()


def get_log_bus() -> UiLogBus:
    """Return the process-wide log bus drained by the GUI."""
    return _BUS


@contextmanager
def capture_console() -> Iterator[UiLogBus]:
    """Redirect stdout/stderr into the GUI log bus for the duration."""
    previous_stdout, previous_stderr = sys.stdout, sys.stderr
    _BUS.clear()
    sys.stdout = UiStream(_BUS, "stdout")
    sys.stderr = UiStream(_BUS, "stderr")
    try:
        yield _BUS
    finally:
        sys.stdout, sys.stderr = previous_stdout, previous_stderr
