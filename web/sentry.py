"""Optional Sentry error monitoring for the Reflex backend and the browser.

Everything is a no-op unless `SENTRY_DSN` is set, so the template runs unchanged without Sentry.

- `init_sentry()`: initialises `sentry-sdk` (call once at import time, before `rx.App`).
- `head_components()`: a browser SDK loader + init script for `rx.App(head_components=...)`.

Env vars: `SENTRY_DSN` (required to enable), `SENTRY_ENVIRONMENT`, `SENTRY_RELEASE`,
`SENTRY_TRACES_SAMPLE_RATE` (default 0.1). `SENTRY_DSN_BROWSER` overrides the DSN used in the browser.
"""

from __future__ import annotations

import json
import os

import reflex as rx

BROWSER_SDK_URL = "https://browser.sentry-cdn.com/8.55.0/bundle.tracing.min.js"


def _dsn() -> str:
    return os.environ.get("SENTRY_DSN", "").strip()


def _common() -> dict[str, object]:
    return {
        "environment": os.environ.get("SENTRY_ENVIRONMENT", "development"),
        "release": os.environ.get("SENTRY_RELEASE") or None,
        "traces_sample_rate": float(os.environ.get("SENTRY_TRACES_SAMPLE_RATE", "0.1")),
    }


def init_sentry() -> bool:
    """Initialise the Python SDK. Returns True if Sentry was enabled."""
    dsn = _dsn()
    if not dsn:
        return False
    import sentry_sdk

    sentry_sdk.init(dsn=dsn, **_common())
    return True


def head_components() -> list[rx.Component]:
    """Browser-side Sentry (errors + tracing). Empty when no DSN is configured."""
    dsn = os.environ.get("SENTRY_DSN_BROWSER", "").strip() or _dsn()
    if not dsn:
        return []
    c = _common()
    cfg = {
        "dsn": dsn,
        "environment": c["environment"],
        "release": c["release"],
        "tracesSampleRate": c["traces_sample_rate"],
    }
    return [
        rx.el.script(src=BROWSER_SDK_URL, cross_origin="anonymous"),
        rx.el.script(f"window.Sentry && Sentry.init({json.dumps(cfg)});"),
    ]
