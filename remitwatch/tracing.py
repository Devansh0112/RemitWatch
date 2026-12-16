"""Tracing (PLAN section 3.4; owner SWE-A).

OpenTelemetry SDK with this module's OWN TracerProvider (never the global one) and a custom JSONL exporter;
no third-party exporter, no network. Disabled (every call a no-op, nothing written) until configure_tracing
gets a path or $REMITWATCH_TRACE_FILE is set.

Rule: attribute values are scalars only; never page text, prompts, replies or tool results. Every str goes
through redact.redact_text twice: in SpanHandle.set and again in the exporter. Fail-closed: if either pass
raises, the span is dropped, never written raw.

Line format: {"trace_id","span_id","parent_id"|null,"name","start_ns","end_ns","status","attributes"};
status is "ok", or the status given to SpanHandle.fail ("error" by default).
"""

from __future__ import annotations

import json
import logging
import os
import threading
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path

from opentelemetry import context as otel_context
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor, SpanExporter, SpanExportResult
from opentelemetry.trace import Span, Status, StatusCode

from remitwatch import redact

TRACE_ENV = "REMITWATCH_TRACE_FILE"
AttrValue = str | int | float | bool

_DROP = "remitwatch.drop"  # internal marker: a redaction pass failed, the exporter must not write the span
_MAX_MESSAGE = 500

_provider: TracerProvider | None = None
_tracer = None


class _JsonlExporter(SpanExporter):
    """The only writer of trace files. Re-redacts every str; drops any span it cannot redact."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = threading.Lock()
        self.dropped = 0

    def _line(self, s: ReadableSpan) -> str:
        attrs = dict(s.attributes or {})
        if attrs.pop(_DROP, False):
            raise redact.RedactionError("span marked for drop")
        clean = {k: (redact.placeholder_for_key(k) if redact.is_phi_key(k)
                     else redact.redact_text(v) if isinstance(v, str) else v) for k, v in attrs.items()}
        if s.status.status_code is StatusCode.ERROR:
            status = redact.redact_text(s.status.description or "error")
        else:
            status = "ok"
        ctx = s.get_span_context()
        return json.dumps({
            "trace_id": format(ctx.trace_id, "032x"),
            "span_id": format(ctx.span_id, "016x"),
            "parent_id": format(s.parent.span_id, "016x") if s.parent else None,
            "name": redact.redact_text(s.name),
            "start_ns": s.start_time,
            "end_ns": s.end_time,
            "status": status,
            "attributes": clean,
        }, sort_keys=False)

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        lines = []
        for s in spans:
            try:
                lines.append(self._line(s))
            except Exception:  # fail-closed: never write a span we could not redact
                self.dropped += 1
        if lines:
            with self._lock, self._path.open("a", encoding="utf-8") as fh:
                fh.write("".join(line + "\n" for line in lines))
        return SpanExportResult.SUCCESS

    def shutdown(self) -> None:
        return None


class SpanHandle:
    """What `span()` yields. A handle without an OTel span (tracing disabled) does nothing."""

    def __init__(self, otel_span: Span | None = None) -> None:
        self._span = otel_span
        self.failed = False

    def _drop(self) -> None:
        if self._span is not None:
            self._span.set_attribute(_DROP, True)

    def set(self, **attrs: AttrValue) -> None:
        """Scalars only (None is skipped). str values are redacted before they enter the span."""
        for key, value in attrs.items():
            if value is None:
                continue
            if not isinstance(value, (str, int, float, bool)):
                raise TypeError(f"span attribute {key!r} must be a scalar, got {type(value).__name__}")
            if self._span is None:
                continue
            if redact.is_phi_key(key):  # the key is the label: e.g. a bare DOB under `dob`
                value = redact.placeholder_for_key(key)
            if isinstance(value, str):
                try:
                    value = redact.redact_text(value)
                except Exception:
                    self._drop()
                    continue
            self._span.set_attribute(key, value)

    def fail(self, exc: BaseException, status: str = "error") -> None:
        """Records the redacted exception type + message and marks the span with `status`."""
        self.failed = True
        if self._span is None:
            return
        try:
            message = redact.redact_text(str(exc))[:_MAX_MESSAGE]
        except Exception:
            self._drop()
            message = ""
        self.set(**{"error.type": type(exc).__name__, "error.message": message})
        self._span.set_status(Status(StatusCode.ERROR, status))


def _install(path: Path) -> None:
    global _provider, _tracer
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch()
    provider = TracerProvider(shutdown_on_exit=False)
    provider.add_span_processor(SimpleSpanProcessor(_JsonlExporter(path)))
    _provider, _tracer = provider, provider.get_tracer("remitwatch")


def configure_tracing(path: Path | None = None) -> Path | None:
    """arg > $REMITWATCH_TRACE_FILE > None (disabled). Replaces any earlier configuration."""
    shutdown_tracing()
    if path is None:
        env = os.environ.get(TRACE_ENV)
        path = Path(env) if env else None
    if path is None:
        return None
    path = Path(path)
    _install(path)
    return path


def shutdown_tracing() -> None:
    """Flush + reset (tracing is disabled afterwards)."""
    global _provider, _tracer
    if _provider is not None:
        _provider.shutdown()
    _provider, _tracer = None, None


@contextmanager
def isolated_tracing(path: Path) -> Iterator[Path]:
    """Trace into `path` as a separate trace for the duration, then restore the previous configuration.

    Used by the #8 eval (phi_eval) so its probe spans never land in, or reparent under, a run's trace.
    """
    global _provider, _tracer
    saved = (_provider, _tracer)
    token = otel_context.attach(otel_context.Context())
    _install(Path(path))
    try:
        yield Path(path)
    finally:
        _provider.shutdown()
        _provider, _tracer = saved
        otel_context.detach(token)


@contextmanager
def span(name: str, **attrs: AttrValue) -> Iterator[SpanHandle]:
    """Child of the current span (if any). An exception escaping the block is recorded, redacted, and
    re-raised. OTel's own exception recording is off: it would store the raw message."""
    if _tracer is None:
        handle = SpanHandle()
        handle.set(**attrs)  # same type rules when disabled
        yield handle
        return
    with _tracer.start_as_current_span(name, record_exception=False, set_status_on_exception=False) as s:
        handle = SpanHandle(s)
        handle.set(**attrs)
        try:
            yield handle
        except GeneratorExit:
            raise
        except BaseException as exc:
            if not handle.failed:
                handle.fail(exc)
            raise


def read_trace(path: Path) -> list[dict]:
    """One dict per JSONL line."""
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


_DROPPED_LOG = "[log record dropped: redaction failed]"
_saved_factory = None


def _redact_record(record: logging.LogRecord) -> None:
    """Format the message now, redacted, so no handler ever sees raw args or a raw traceback."""
    if getattr(record, "_phi_redacted", False):
        return
    try:
        msg = redact.redact_text(record.getMessage())
        exc_text = record.exc_text
        if record.exc_info:
            exc_text = logging.Formatter().formatException(record.exc_info)
        exc_text = redact.redact_text(exc_text) if exc_text else None
        stack = redact.redact_text(record.stack_info) if record.stack_info else None
    except Exception:  # fail-closed: keep the record's existence, drop its content
        msg, exc_text, stack = _DROPPED_LOG, None, None
    record.msg, record.args = msg, None
    record.exc_info, record.exc_text, record.stack_info = None, exc_text, stack
    record._phi_redacted = True


class RedactingLogFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        _redact_record(record)
        return True


def log_redaction_installed() -> bool:
    return _saved_factory is not None


def install_log_redaction() -> None:
    """logging.Filter on the root logger, plus a record-factory hook.

    A filter on the root logger alone does not see records that child loggers propagate to root handlers
    (logging runs logger filters only on the logger a record was created on), so every record is also
    redacted when it is created. Idempotent.
    """
    global _saved_factory
    root = logging.getLogger()
    if not any(isinstance(f, RedactingLogFilter) for f in root.filters):
        root.addFilter(RedactingLogFilter())
    if _saved_factory is None:
        previous = logging.getLogRecordFactory()

        def factory(*args, **kwargs):
            record = previous(*args, **kwargs)
            _redact_record(record)
            return record

        _saved_factory = previous
        logging.setLogRecordFactory(factory)


def uninstall_log_redaction() -> None:
    """Undo install_log_redaction (tests and the #8 eval's isolated probe)."""
    global _saved_factory
    root = logging.getLogger()
    for f in [f for f in root.filters if isinstance(f, RedactingLogFilter)]:
        root.removeFilter(f)
    if _saved_factory is not None:
        logging.setLogRecordFactory(_saved_factory)
        _saved_factory = None
