"""Tracing test helpers (owner SWE-A). Use with `from trace_helpers import trace_file  # noqa: F401`."""

from __future__ import annotations

import pytest

from remitwatch import tracing


@pytest.fixture
def trace_file(tmp_path, monkeypatch):
    """Tracing on, writing to a fresh JSONL file; flushed and reset after the test."""
    monkeypatch.delenv(tracing.TRACE_ENV, raising=False)
    path = tmp_path / "traces" / "run.jsonl"
    assert tracing.configure_tracing(path) == path
    yield path
    tracing.shutdown_tracing()
