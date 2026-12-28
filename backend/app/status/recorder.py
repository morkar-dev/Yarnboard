"""
Records what the admin status page reports (see routes.py here):

- In the database (StatEvent, hourly counts): unhandled server errors, AI
  provider and email failures, and sign-ups. Counted during a request and
  written once it has finished, so a healthy request costs no query.
- In memory: how long recent API requests took, and whether the Cloudflare
  Worker's secret is being accepted. Lost on restart and separate per
  worker process, which is fine for a quick look.

Nothing here may break or change a request: every failure to record is
swallowed. And nothing may identify a person or leak a secret, so callers
pass route patterns, provider names and exception types -- never messages,
real URLs or request contents.
"""

import threading
import time
import traceback
from collections import deque
from datetime import datetime, timedelta, timezone
from pathlib import Path

from flask import Flask, current_app, g, got_request_exception, has_request_context, request
from sqlalchemy.dialects import postgresql, sqlite

from ..extensions import db, proxy_secret_matches
from ..log_redaction import redact

KEEP_DAYS = 30
SIGNUP = "signup"
# After a failed write (database down, table missing), leave it alone for a
# while instead of adding a slow attempt to every failing request.
RETRY_WRITES_AFTER_SECONDS = 60
CLEANUP_EVERY_SECONDS = 24 * 60 * 60
SAMPLES_PER_ROUTE = 100
MAX_TEXT = 150

APP_DIR = Path(__file__).resolve().parent.parent


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Memory:
    """What this process has seen since it started."""

    def __init__(self):
        self.lock = threading.Lock()
        self.started_at = utcnow()
        self.durations: dict[str, deque] = {}
        self.proxy_verified_at: datetime | None = None
        self.unverified_requests = 0
        self.writes_paused_until = 0.0
        self.next_cleanup = 0.0


def memory() -> Memory:
    return current_app.extensions["yarnboard_status"]


def failure_reason(exc: Exception) -> str:
    """A failed HTTP call as its status code, or the exception's type."""
    response = getattr(exc, "response", None)
    return f"HTTP {response.status_code}" if response is not None else type(exc).__name__


def record(kind: str, name: str = "", detail: str = "") -> None:
    """Count one event. Only inside a request: CLI commands and scripts
    aren't the site's health."""
    if has_request_context():
        g.setdefault("status_events", []).append((kind, redact(name)[:MAX_TEXT], redact(detail)[:MAX_TEXT]))


def _where(exc: BaseException) -> str:
    """"patterns/routes.py:120": the innermost line of our own code."""
    for frame in reversed(traceback.extract_tb(exc.__traceback__)):
        path = Path(frame.filename)
        if path.is_relative_to(APP_DIR):
            return f"{path.relative_to(APP_DIR)}:{frame.lineno}"
    return ""


def _route() -> str:
    return f"{request.method} {request.url_rule.rule}" if request.url_rule else "(no route)"


def _on_exception(_app, exception, **_extra):
    where = _where(exception)
    record("server_error", _route(), type(exception).__name__ + (f" at {where}" if where else ""))


def _before_request():
    g.status_started = time.perf_counter()


def _is_site_traffic() -> bool:
    """API requests that visitors make through the Worker -- not health
    checks or the other site asking for this one's status."""
    path = request.path
    return path.startswith("/api/") and path not in ("/api/health", "/api/status/report")


def _after_request(response):
    if not _is_site_traffic():
        return response
    seen = memory()
    verified = proxy_secret_matches()
    started = g.get("status_started")
    with seen.lock:
        if verified:
            seen.proxy_verified_at = utcnow()
        else:
            seen.unverified_requests += 1
        if started is not None and request.url_rule and not request.path.startswith("/api/admin/status"):
            samples = seen.durations.setdefault(_route(), deque(maxlen=SAMPLES_PER_ROUTE))
            samples.append((time.perf_counter() - started) * 1000)
    # Counted here, so the sign-up code needn't know about it.
    if request.endpoint in ("auth.register", "auth.finish_sign_up") and response.status_code == 201:
        record(SIGNUP)
    return response


def _teardown_request(_exc=None):
    events = g.pop("status_events", None)
    if not events:
        return
    try:
        # The request is over: let go of its transaction first, or on
        # SQLite our own connection could wait on its lock.
        db.session.rollback()
        _write(events)
    except Exception as exc:
        memory().writes_paused_until = time.monotonic() + RETRY_WRITES_AFTER_SECONDS
        current_app.logger.warning("Couldn't record status events: %s", type(exc).__name__)


def _write(events) -> None:
    from ..models import StatEvent

    seen = memory()
    if time.monotonic() < seen.writes_paused_until:
        return
    now = utcnow()
    hour = now.replace(minute=0, second=0, microsecond=0)
    table = StatEvent.__table__
    insert = postgresql.insert if db.engine.dialect.name == "postgresql" else sqlite.insert
    with db.engine.begin() as connection:
        for kind, name, detail in events:
            connection.execute(
                insert(table)
                .values(hour=hour, kind=kind, name=name, detail=detail, count=1, first_seen=now, last_seen=now)
                .on_conflict_do_update(
                    index_elements=["hour", "kind", "name", "detail"],
                    set_={"count": table.c.count + 1, "last_seen": now},
                )
            )
        if time.monotonic() >= seen.next_cleanup:
            # Sign-ups hold no detail and are the only growth history.
            connection.execute(
                table.delete().where(table.c.hour < now - timedelta(days=KEEP_DAYS), table.c.kind != SIGNUP)
            )
            seen.next_cleanup = time.monotonic() + CLEANUP_EVERY_SECONDS


def install(app: Flask) -> None:
    app.extensions["yarnboard_status"] = Memory()
    got_request_exception.connect(_on_exception, app)
    app.before_request(_before_request)
    app.after_request(_after_request)
    app.teardown_request(_teardown_request)
