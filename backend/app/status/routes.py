"""
The admin status page's data (frontend/src/pages/AdminStatusPage.tsx).

Production and dev are separate services with separate databases, and the
page shows both:

- GET /api/admin/status: this site's report. Admins only.
- GET /api/admin/status/other: the other site's report, fetched
  server-to-server so its token never reaches a browser. Admins only.
- GET /api/status/report: what the other site calls. Needs
  `Authorization: Bearer <STATUS_TOKEN>`; off (404) when that isn't set.

A report is counts, timings, true/false settings and error types: never a
setting's value, and nothing about any one user. It costs five short
queries, reused for a minute.
"""

import hmac
import os
import statistics
import time
from datetime import timedelta
from urllib.parse import urlsplit

import requests
from flask import Blueprint, current_app, jsonify, request
from sqlalchemy import case, func, select
from sqlalchemy.exc import DBAPIError, SQLAlchemyError

from ..extensions import db, limiter
from ..models import NewsletterIssue, Pattern, StatEvent, User, WeeklyNewsletterDraft
from ..utils import get_current_user_id
from .recorder import SIGNUP, failure_reason, memory, utcnow

status_bp = Blueprint("status", __name__, url_prefix="/api")

TOKEN_ENV = "STATUS_TOKEN"
PEER_URL_ENV = "STATUS_PEER_URL"
PEER_TOKEN_ENV = "STATUS_PEER_TOKEN"
# Short: the page's request holds a server worker while it waits.
PEER_TIMEOUT_SECONDS = 5

CACHE_SECONDS = 60
LIBRARY_ROUTE = "GET /api/patterns/library"
SLOW_LIBRARY_MS = 3000
SLOW_DATABASE_MS = 1000
MIN_SAMPLES = 3
SLOWEST_ROUTES = 5
MAX_EVENTS = 50
# The noon send ignores a draft older than this (DRAFT_MAX_AGE there).
STALE_DRAFT = timedelta(hours=12)
UNFINISHED_SEND = timedelta(hours=1)

REPORT_KEYS = (
    "level", "problems", "checked_at", "started_at", "database", "counts", "events", "newsletter", "speed", "settings",
    "worker_secret",
)


@status_bp.route("/admin/status", methods=["GET"])
def own_status():
    """This site's report."""
    error = _require_admin()
    return error or (jsonify(build_report()), 200)


@status_bp.route("/admin/status/other", methods=["GET"])
def other_status():
    """The other site's: {"state": "ok", "report": {...}}, or a `state`
    saying why it couldn't be read. Always 200, so one site being down is
    an answer rather than an error."""
    error = _require_admin()
    return error or (jsonify(_fetch_peer()), 200)


@status_bp.route("/status/report", methods=["GET"])
@limiter.limit("60 per minute")
def report_for_peer():
    """This site's report, for the other site's server."""
    expected = os.environ.get(TOKEN_ENV) or ""
    if not expected:
        return jsonify({"error": "Not found", "code": "not_found"}), 404
    given = request.headers.get("Authorization", "").removeprefix("Bearer ").strip()
    if not hmac.compare_digest(given.encode(), expected.encode()):
        return jsonify({"error": "Unauthorized", "code": "unauthorized"}), 401
    return jsonify(build_report()), 200


def _read(query):
    """Run `query()`, once more if the connection turned out to have been
    closed while idle: that's not the database being down."""
    try:
        return query()
    except DBAPIError as exc:
        if not exc.connection_invalidated:
            raise
        db.session.rollback()
        return query()


def _current_user_is_admin():
    """True or False, or None if nobody is logged in."""
    user_id = get_current_user_id()
    if not user_id:
        return None
    # Just the flag: loading the User would load their saved patterns too.
    return db.session.execute(select(User.is_admin).where(User.id == user_id)).scalar()


def _require_admin():
    try:
        is_admin = _read(_current_user_is_admin)
    except SQLAlchemyError:
        # Can't tell who's asking, so nothing is shown -- the other site's
        # page still can.
        db.session.rollback()
        return jsonify({"error": "The database isn't answering.", "code": "database_down"}), 503
    if is_admin is None:
        return jsonify({"error": "Unauthorized", "code": "unauthorized"}), 401
    if not is_admin:
        return jsonify({"error": "Only admins can see the site status.", "code": "forbidden"}), 403
    return None


# ---- The other site -------------------------------------------------------

def _fetch_peer() -> dict:
    url = (os.environ.get(PEER_URL_ENV) or "").strip().rstrip("/")
    token = os.environ.get(PEER_TOKEN_ENV) or ""
    if not url or not token:
        return {"state": "not_configured"}
    parts = urlsplit(url)
    if parts.scheme != "https" and parts.hostname not in ("localhost", "127.0.0.1"):
        # Never send the token unencrypted.
        return {"state": "not_configured"}
    try:
        response = requests.get(
            f"{url}/api/status/report",
            headers={"Authorization": f"Bearer {token}"},
            timeout=PEER_TIMEOUT_SECONDS,
            allow_redirects=False,
        )
        if response.status_code in (401, 404):
            return {"state": "refused"}
        response.raise_for_status()
        report = response.json()
        if not isinstance(report, dict) or "level" not in report:
            raise ValueError("not a status report")
    except requests.RequestException as exc:
        current_app.logger.warning("The other site's status couldn't be read: %s", failure_reason(exc))
        return {"state": "unreachable", "reason": failure_reason(exc)}
    except ValueError:
        return {"state": "unreachable", "reason": "unexpected response"}
    return {"state": "ok", "report": {key: report.get(key) for key in REPORT_KEYS}}


# ---- This site's report ---------------------------------------------------

def build_report() -> dict:
    seen = memory()
    stored = _stored_stats()
    report = {
        **stored,
        "started_at": seen.started_at.isoformat(),
        "speed": _speed(),
        "settings": _settings(),
        "worker_secret": _worker_secret(),
    }
    problems = _problems(report)
    levels = {p["level"] for p in problems}
    report["problems"] = problems
    report["level"] = "bad" if "bad" in levels else "warn" if "warn" in levels else "ok"
    return report


def _stored_stats() -> dict:
    """Everything that comes from the database, reused for CACHE_SECONDS.
    A failure isn't reused, so a recovery shows at once."""
    cache = current_app.extensions.setdefault("yarnboard_status_cache", {})
    if cache.get("until", 0) > time.monotonic():
        return cache["stats"]

    now = utcnow()
    stats = {"checked_at": now.isoformat(), "database": {"ok": False, "ms": None},
             "counts": None, "events": None, "newsletter": None}
    try:
        # A fresh transaction, so the timing is one round trip and no more.
        _read(lambda: db.session.execute(select(1)))
        started = time.perf_counter()
        db.session.execute(select(1))
        ms = round((time.perf_counter() - started) * 1000)
        stats["counts"], stats["newsletter"] = _counts(now)
        stats["database"] = {"ok": True, "ms": ms}
    except SQLAlchemyError as exc:
        db.session.rollback()
        current_app.logger.error("Status check: the database failed: %s", type(exc).__name__)
        return stats

    try:
        stats["events"], stats["counts"]["signups"] = _events(now)
    except SQLAlchemyError as exc:
        # Most likely the table hasn't been added yet (init-db).
        db.session.rollback()
        current_app.logger.warning("Status check: no recorded events: %s", type(exc).__name__)
        return stats

    cache.update(stats=stats, until=time.monotonic() + CACHE_SECONDS)
    return stats


def _count(column, *where):
    return select(func.count(column)).where(*where).scalar_subquery()


def _counts(now) -> tuple[dict, dict]:
    def newest_issue(column):
        return select(column).order_by(NewsletterIssue.id.desc()).limit(1).scalar_subquery()

    row = db.session.execute(select(
        _count(User.id).label("users"),
        _count(User.id, User.email_verified.is_(True)).label("verified_users"),
        _count(Pattern.id).label("patterns"),
        _count(Pattern.id, Pattern.is_public.is_(True)).label("public_patterns"),
        _count(Pattern.id, Pattern.created_at >= now - timedelta(days=7)).label("patterns_7d"),
        _count(Pattern.id, Pattern.created_at >= now - timedelta(days=30)).label("patterns_30d"),
        newest_issue(NewsletterIssue.published).label("issue_published"),
        newest_issue(NewsletterIssue.created_at).label("issue_created_at"),
        select(func.max(NewsletterIssue.sent_at)).scalar_subquery().label("last_sent_at"),
        select(func.max(WeeklyNewsletterDraft.created_at)).scalar_subquery().label("draft_at"),
    )).one()
    # The opt-in is inside a JSON column, read in Python like
    # newsletter/routes.py's subscribers() -- but without loading users.
    opt_ins = db.session.execute(select(User.notification_settings).where(User.email_verified.is_(True))).scalars()
    subscribers = sum(bool(((s or {}).get("newsletter") or {}).get("email")) for s in opt_ins)

    unfinished = (
        row.issue_published is False
        and row.issue_created_at is not None
        and now - row.issue_created_at > UNFINISHED_SEND
    )
    counts = {key: getattr(row, key) for key in
              ("users", "verified_users", "patterns", "public_patterns", "patterns_7d", "patterns_30d")}
    newsletter = {
        "subscribers": subscribers,
        "last_sent_at": row.last_sent_at.isoformat() if row.last_sent_at else None,
        "last_send_unfinished": unfinished,
        "draft_waiting_since": row.draft_at.isoformat() if row.draft_at else None,
        "draft_stale": bool(row.draft_at and now - row.draft_at > STALE_DRAFT),
    }
    return counts, newsletter


def _events(now) -> tuple[list[dict], dict]:
    """(problems seen in the last 7 days, latest first; sign-up counts).
    Counts are kept by the hour, so "24 hours" is right to the hour."""
    def since(**ago):
        return func.sum(case((StatEvent.last_seen >= now - timedelta(**ago), StatEvent.count), else_=0))

    last_seen = func.max(StatEvent.last_seen)
    rows = db.session.execute(
        select(
            StatEvent.kind, StatEvent.name, StatEvent.detail,
            since(hours=24).label("last_24h"), since(days=7).label("last_7d"), since(days=30).label("last_30d"),
            last_seen.label("last_seen"),
        )
        .where(StatEvent.last_seen >= now - timedelta(days=30))
        .group_by(StatEvent.kind, StatEvent.name, StatEvent.detail)
        .order_by(last_seen.desc())
    ).all()
    signups = {"last_7d": 0, "last_30d": 0}
    events = []
    for row in rows:
        if row.kind == SIGNUP:
            signups = {"last_7d": int(row.last_7d), "last_30d": int(row.last_30d)}
        elif row.last_7d:
            events.append({
                "kind": row.kind, "name": row.name, "detail": row.detail,
                "last_24h": int(row.last_24h), "last_7d": int(row.last_7d),
                "last_seen": row.last_seen.isoformat(),
            })
    return events[:MAX_EVENTS], signups


def _speed() -> dict:
    seen = memory()
    with seen.lock:
        samples = {route: list(values) for route, values in seen.durations.items()}
    timings = [
        {
            "route": route,
            "typical_ms": round(statistics.median(values)),
            "slow_ms": round(sorted(values)[int(0.95 * (len(values) - 1))]),
            "requests": len(values),
        }
        for route, values in samples.items()
    ]
    timings.sort(key=lambda timing: timing["typical_ms"], reverse=True)
    return {
        "library": next((t for t in timings if t["route"] == LIBRARY_ROUTE), None),
        "slowest": timings[:SLOWEST_ROUTES],
    }


def _settings() -> dict:
    """Which settings are present: true/false, never a value."""
    names = {
        "groq": "GROQ_API_KEY",
        "gemini": "GEMINI_API_KEY",
        "email_onboarding": "RESEND_ONBOARDING",
        "email_notifications": "RESEND_NOTIFICATIONS",
        "email_newsletter": "RESEND_NEWSLETTER",
        "weekly_newsletter": "NEWSLETTER_CRON_TOKEN",
    }
    return {
        **{key: bool(os.environ.get(name)) for key, name in names.items()},
        "proxy_secret": bool(current_app.config.get("PROXY_SHARED_SECRET")),
    }


def _worker_secret() -> str:
    """Whether the Cloudflare Worker's secret matches this server's:
    "accepted", "rejected" (visitors came, none with the right one),
    "unknown" (no visitors since the start) or "not_set"."""
    seen = memory()
    if not current_app.config.get("PROXY_SHARED_SECRET"):
        return "not_set"
    if seen.proxy_verified_at and utcnow() - seen.proxy_verified_at < timedelta(hours=24):
        return "accepted"
    return "rejected" if seen.unverified_requests else "unknown"


def _problems(report: dict) -> list[dict]:
    """What's wrong, worst first. The page words each `code`."""
    found = []

    def add(level, code, **params):
        found.append({"level": level, "code": code, **params})

    if not report["database"]["ok"]:
        add("bad", "database_down")
    elif report["database"]["ms"] > SLOW_DATABASE_MS:
        add("warn", "database_slow", ms=report["database"]["ms"])

    if report["events"] is None:
        if report["database"]["ok"]:
            add("warn", "events_unavailable")
    else:
        for kind, level in (("server_error", "bad"), ("email_failed", "bad"), ("ai_failed", "warn")):
            count = sum(e["last_24h"] for e in report["events"] if e["kind"] == kind)
            if count:
                add(level, kind, count=count)

    settings = report["settings"]
    if not settings["groq"] and not settings["gemini"]:
        add("bad", "ai_not_set")
    if not settings["email_onboarding"]:
        add("bad", "email_onboarding_not_set")
    if not settings["email_notifications"]:
        add("warn", "email_notifications_not_set")
    if report["worker_secret"] in ("rejected", "not_set"):
        add("warn", f"worker_secret_{report['worker_secret']}")

    library = report["speed"]["library"]
    if library and library["requests"] >= MIN_SAMPLES and library["typical_ms"] > SLOW_LIBRARY_MS:
        add("warn", "library_slow", ms=library["typical_ms"])

    newsletter = report["newsletter"]
    if newsletter and newsletter["last_send_unfinished"]:
        add("warn", "newsletter_unfinished")
    if newsletter and newsletter["draft_stale"]:
        add("warn", "draft_stale")
    return sorted(found, key=lambda p: p["level"] != "bad")
