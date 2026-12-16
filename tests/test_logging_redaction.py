"""P1-1 AC4: log records are redacted before any handler formats them."""

from __future__ import annotations

import logging

import pytest

from phi_fixtures import CANARY, canary_text, canary_values
from remitwatch import redact, tracing


@pytest.fixture
def log_redaction():
    tracing.install_log_redaction()
    yield
    tracing.uninstall_log_redaction()


def test_root_filter_redacts(log_redaction, caplog):
    caplog.set_level(logging.DEBUG)
    logging.getLogger("remitwatch.some.child").debug("record %s", {"name": "Plain", "note": canary_text()})
    logging.getLogger().warning("patient %s, member %s", CANARY["name"], CANARY["member_id"])
    try:
        raise ValueError(f"bad page for {CANARY['name']}")
    except ValueError:
        logging.getLogger("x").exception("failed %s", CANARY["phone"])
    text = caplog.text + "".join(r.getMessage() for r in caplog.records)
    for value in canary_values():
        assert value not in text, value
    assert "[NAME]" in text and "[MEMBER_ID]" in text and "[PHONE]" in text
    assert any(isinstance(f, tracing.RedactingLogFilter) for f in logging.getLogger().filters)


def test_install_is_idempotent_and_uninstall_restores(caplog):
    factory = logging.getLogRecordFactory()
    tracing.install_log_redaction()
    tracing.install_log_redaction()
    assert sum(isinstance(f, tracing.RedactingLogFilter) for f in logging.getLogger().filters) == 1
    tracing.uninstall_log_redaction()
    assert logging.getLogRecordFactory() is factory
    assert not any(isinstance(f, tracing.RedactingLogFilter) for f in logging.getLogger().filters)


def test_redactor_failure_drops_message(log_redaction, caplog, monkeypatch):
    def boom(text):
        raise redact.RedactionError("x")

    monkeypatch.setattr(redact, "redact_text", boom)
    logging.getLogger("y").warning("patient %s", CANARY["name"])
    monkeypatch.undo()
    assert CANARY["name"] not in caplog.text
    assert "[log record dropped: redaction failed]" in caplog.text
