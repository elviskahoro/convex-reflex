"""Offline checks for web/sentry.py (no network: a fake transport captures events)."""

import sentry_sdk
from sentry_sdk.transport import Transport

from web import sentry as ws


class _Capture(Transport):
    def __init__(self, options):
        super().__init__(options)
        self.events = []

    def capture_envelope(self, envelope):
        for item in envelope.items:
            if item.type == "event":
                self.events.append(item.payload.json)


def test_disabled_without_dsn(monkeypatch):
    monkeypatch.delenv("SENTRY_DSN", raising=False)
    monkeypatch.delenv("SENTRY_DSN_BROWSER", raising=False)
    assert ws.init_sentry() is False
    assert ws.head_components() == []


def test_head_components_with_dsn(monkeypatch):
    monkeypatch.setenv("SENTRY_DSN", "https://k@o1.ingest.sentry.io/1")
    assert len(ws.head_components()) == 2


def test_backend_handler_reports_and_returns_toast(monkeypatch):
    monkeypatch.setenv("SENTRY_DSN", "https://k@o1.ingest.sentry.io/1")
    sentry_sdk.init(dsn="https://k@o1.ingest.sentry.io/1", transport=_Capture)
    try:
        raise ValueError("boom")
    except ValueError as e:
        result = ws.backend_exception_handler(e)
    sentry_sdk.flush()
    events = sentry_sdk.get_client().transport.events
    assert any(ev["exception"]["values"][0]["value"] == "boom" for ev in events)
    assert result is not None


def _debug_event():
    return {"exception": {"values": [{"value": "sentry-debug: error inside a Reflex event handler"}]}}


def test_debug_events_dropped_by_default(monkeypatch):
    monkeypatch.delenv("SENTRY_KEEP_DEBUG_EVENTS", raising=False)
    assert ws.drop_debug_events(_debug_event(), {}) is None


def test_debug_events_kept_and_tagged_when_flagged(monkeypatch):
    monkeypatch.setenv("SENTRY_KEEP_DEBUG_EVENTS", "1")
    assert ws.drop_debug_events(_debug_event(), {})["tags"] == {"sentry_debug": "true"}


def test_real_errors_pass_through(monkeypatch):
    monkeypatch.delenv("SENTRY_KEEP_DEBUG_EVENTS", raising=False)
    ev = {"exception": {"values": [{"value": "boom"}]}}
    assert ws.drop_debug_events(ev, {}) is ev
