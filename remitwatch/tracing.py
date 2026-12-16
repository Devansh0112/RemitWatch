"""Tracing (PLAN section 3.4; owner SWE-A).

WP-0 contract body: no-op tracing that works without OpenTelemetry installed. A's final version uses the
OTel SDK with its own TracerProvider (never the global one) and a JSONL exporter.
Rule: attribute values are scalars only; never page text, prompts, replies or tool results.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

TRACE_ENV = "REMITWATCH_TRACE_FILE"
AttrValue = str | int | float | bool


class SpanHandle:
    def set(self, **attrs: AttrValue) -> None:
        return None  # contract body: no-op

    def fail(self, exc: BaseException, status: str = "error") -> None:
        """Records the redacted exception type + message."""
        return None  # contract body: no-op


def configure_tracing(path: Path | None = None) -> Path | None:
    """arg > $REMITWATCH_TRACE_FILE > None (disabled)."""
    return None  # contract body: tracing disabled


def shutdown_tracing() -> None:
    """Flush + reset."""
    return None  # contract body


@contextmanager
def span(name: str, **attrs: AttrValue) -> Iterator[SpanHandle]:
    yield SpanHandle()  # contract body: no-op handle


def read_trace(path: Path) -> list[dict]:
    """One dict per JSONL line."""
    raise NotImplementedError("WP-A")


def install_log_redaction() -> None:
    """logging.Filter on the root logger."""
    return None  # contract body
