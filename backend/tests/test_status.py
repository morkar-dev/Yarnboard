"""Admin status page: who may read it, what it reports, what it never does."""

import json
from datetime import timedelta

import pytest
import requests
from sqlalchemy import event

import app.email as email_module
import app.status.routes as status_routes
from app import translation
from app.extensions import db
from app.models import NewsletterIssue, Pattern, StatEvent, User, WeeklyNewsletterDraft
from app.status import recorder
from app.status.recorder import utcnow

TOKEN = "status-token-for-tests"
SECRETS = {
    "GROQ_API_KEY": "groq-secret-value",
    "GEMINI_API_KEY": "gemini-secret-value",
    "RESEND_ONBOARDING": "onboarding-secret-value",
    "RESEND_NOTIFICATIONS": "notifications-secret-value",
    "RESEND_NEWSLETTER": "newsletter-secret-value",
    "NEWSLETTER_CRON_TOKEN": "cron-secret-value",
    "STATUS_TOKEN": TOKEN,
    "STATUS_PEER_URL": "https://other.example",
    "STATUS_PEER_TOKEN": "peer-secret-value",
}


@pytest.fixture(autouse=True)
def _settings(monkeypatch):
    for name in SECRETS:
        monkeypatch.delenv(name, raising=False)


def _add_user(username="admin", *, admin=False, verified=True, subscribed=False):
    user = User(
        username=username, email=f"{username}@test.com", password_hash="x", email_verified=verified,
        is_admin=admin, notification_settings={"newsletter": {"email": subscribed}},
    )
    db.session.add(user)
    db.session.commit()
    return user.id


def _login(client, user_id):
    with client.session_transaction() as session:
        session["user_id"] = user_id


@pytest.fixture()
def admin(client):
    _login(client, _add_user(admin=True))
    return client


def _codes(report):
    return {p["code"]: p["level"] for p in report["problems"]}


def _set_all(monkeypatch):
    for name, value in SECRETS.items():
        monkeypatch.setenv(name, value)


# --- Who may read it ---------------------------------------------------------

@pytest.mark.parametrize("path", ["/api/admin/status", "/api/admin/status/other"])
def test_only_admins_can_read_the_status(client, monkeypatch, path):
    monkeypatch.setattr(status_routes.requests, "get", lambda *a, **k: pytest.fail("called the other site"))
    monkeypatch.setenv("STATUS_PEER_URL", "https://other.example")
    monkeypatch.setenv("STATUS_PEER_TOKEN", "peer")

    guest = client.get(path)
    _login(client, _add_user("jane"))
    member = client.get(path)

    assert guest.status_code == 401
    assert member.status_code == 403
    for response in (guest, member):
        assert set(response.get_json()) == {"error", "code"}


def test_peer_report_is_off_without_a_token_setting(client):
    assert client.get("/api/status/report", headers={"Authorization": "Bearer "}).status_code == 404


def test_peer_report_needs_the_right_token(client, monkeypatch):
    monkeypatch.setenv("STATUS_TOKEN", TOKEN)

    assert client.get("/api/status/report").status_code == 401
    assert client.get("/api/status/report", headers={"Authorization": "Bearer nope"}).status_code == 401
    assert client.get("/api/status/report", headers={"Authorization": "Bearer é"}).status_code == 401
    ok = client.get("/api/status/report", headers={"Authorization": f"Bearer {TOKEN}"})
    assert ok.status_code == 200
    assert ok.get_json()["database"]["ok"] is True


def test_admin_login_does_not_open_the_peer_report(admin, monkeypatch):
    monkeypatch.setenv("STATUS_TOKEN", TOKEN)
    assert admin.get("/api/status/report").status_code == 401


# --- No secrets or user data -------------------------------------------------

def test_reports_hold_no_secret_values_or_user_data(admin, monkeypatch):
    _set_all(monkeypatch)
    monkeypatch.setitem(admin.application.config, "PROXY_SHARED_SECRET", "proxy-secret-value")
    _add_user("private_person", subscribed=True)

    class _Peer:
        status_code = 200

        def raise_for_status(self):
            pass

        def json(self):
            return {"level": "ok", "problems": [], "leak": "extra"}

    monkeypatch.setattr(status_routes.requests, "get", lambda *a, **k: _Peer())
    bodies = [
        admin.get("/api/admin/status").get_data(as_text=True),
        admin.get("/api/admin/status/other").get_data(as_text=True),
        admin.get("/api/status/report", headers={"Authorization": f"Bearer {TOKEN}"}).get_data(as_text=True),
    ]

    for body in bodies:
        for secret in (*SECRETS.values(), "proxy-secret-value", admin.application.config["SECRET_KEY"]):
            assert secret not in body
        for private in ("private_person", "@test.com", "sqlite:", "extra"):
            assert private not in body


# --- What it reports ---------------------------------------------------------

def test_counts_users_patterns_and_newsletter(admin):
    uploader = _add_user("jane", subscribed=True)
    _add_user("new", verified=False, subscribed=True)  # unverified: not a subscriber
    now = utcnow()
    for days, public in ((1, True), (20, False), (90, True)):
        db.session.add(Pattern(
            original_url=f"https://x.test/{days}", title="P", instructions={}, uploader_id=uploader,
            is_public=public, created_at=now - timedelta(days=days),
        ))
    db.session.add(NewsletterIssue(subject="s", body="b", published=True, sent_at=now, created_at=now))
    db.session.commit()

    report = admin.get("/api/admin/status").get_json()

    assert report["counts"] == {
        "users": 3, "verified_users": 2, "patterns": 3, "public_patterns": 2, "patterns_7d": 1, "patterns_30d": 2,
        "signups": {"last_7d": 0, "last_30d": 0},
    }
    assert report["newsletter"] == {
        "subscribers": 1, "last_sent_at": now.isoformat(), "last_send_unfinished": False,
        "draft_waiting_since": None, "draft_stale": False,
    }


def test_all_fine_when_everything_is_set_up(admin, monkeypatch):
    _set_all(monkeypatch)
    monkeypatch.setitem(admin.application.config, "PROXY_SHARED_SECRET", "proxy-secret-value")
    admin.get("/api/patterns", headers={"X-Yarnboard-Proxy-Secret": "proxy-secret-value"})

    report = admin.get("/api/admin/status").get_json()

    assert (report["level"], report["problems"], report["worker_secret"]) == ("ok", [], "accepted")


def test_missing_settings_are_problems(admin):
    report = admin.get("/api/admin/status").get_json()

    assert report["level"] == "bad"
    assert _codes(report) == {
        "ai_not_set": "bad", "email_onboarding_not_set": "bad",
        "email_notifications_not_set": "warn", "worker_secret_not_set": "warn",
    }


def test_worker_secret_that_is_never_accepted_is_a_problem(admin, monkeypatch):
    monkeypatch.setitem(admin.application.config, "PROXY_SHARED_SECRET", "proxy-secret-value")
    admin.get("/api/health")
    assert admin.get("/api/admin/status").get_json()["worker_secret"] == "unknown"  # nobody visited yet

    admin.get("/api/patterns", headers={"X-Yarnboard-Proxy-Secret": "wrong"})

    report = admin.get("/api/admin/status").get_json()
    assert report["worker_secret"] == "rejected"
    assert _codes(report)["worker_secret_rejected"] == "warn"


def test_newsletter_problems(admin):
    old = utcnow() - timedelta(hours=13)
    db.session.add(NewsletterIssue(subject="s", body="b", published=False, created_at=old))
    db.session.add(WeeklyNewsletterDraft(subject="s", body="b", created_at=old))
    db.session.commit()

    codes = _codes(admin.get("/api/admin/status").get_json())

    assert codes["newsletter_unfinished"] == codes["draft_stale"] == "warn"


def test_slow_library_is_a_problem(admin):
    samples = admin.application.extensions["yarnboard_status"].durations
    for ms in (3500, 4000, 9000):
        samples.setdefault("GET /api/patterns/library", recorder.deque()).append(ms)

    report = admin.get("/api/admin/status").get_json()

    assert report["speed"]["library"]["typical_ms"] == 4000
    assert _codes(report)["library_slow"] == "warn"


def test_requests_are_timed_by_route(admin):
    admin.get("/api/patterns/library")
    admin.get("/api/patterns/12345")

    routes = {t["route"] for t in admin.get("/api/admin/status").get_json()["speed"]["slowest"]}

    assert routes == {"GET /api/patterns/library", "GET /api/patterns/<int:pattern_id>"}


def test_database_numbers_are_reused_for_a_minute(admin):
    statements = []
    listener = lambda *args: statements.append(args[2])  # noqa: E731
    event.listen(db.engine, "before_cursor_execute", listener)
    admin.get("/api/admin/status")
    first = len(statements)
    admin.get("/api/admin/status")
    event.remove(db.engine, "before_cursor_execute", listener)

    assert first == 8  # three to check who's asking, plus the report's five
    assert len(statements) - first == 3  # only who's asking


def test_database_down_is_reported_to_the_other_site(client, monkeypatch):
    monkeypatch.setenv("STATUS_TOKEN", TOKEN)

    def fail(*args, **kwargs):
        raise status_routes.SQLAlchemyError("password=hunter2")

    monkeypatch.setattr(status_routes, "_counts", fail)
    response = client.get("/api/status/report", headers={"Authorization": f"Bearer {TOKEN}"})

    report = response.get_json()
    assert response.status_code == 200
    assert report["level"] == "bad"
    assert _codes(report)["database_down"] == "bad"
    assert "hunter2" not in response.get_data(as_text=True)


def test_database_down_shows_nothing_to_an_unchecked_visitor(admin):
    def fail(*args):
        raise status_routes.SQLAlchemyError("down")

    # At the driver, so it covers every way of querying, the login check's too.
    event.listen(db.engine, "before_cursor_execute", fail)
    try:
        response = admin.get("/api/admin/status")
    finally:
        event.remove(db.engine, "before_cursor_execute", fail)

    assert response.status_code == 503
    assert response.get_json()["code"] == "database_down"


def test_a_connection_closed_while_idle_is_not_the_database_being_down(client, monkeypatch):
    monkeypatch.setenv("STATUS_TOKEN", TOKEN)
    execute = db.session.execute
    failures = [status_routes.DBAPIError("SELECT 1", {}, Exception("closed"), connection_invalidated=True)]

    def fail_once(*args, **kwargs):
        if failures:
            raise failures.pop()
        return execute(*args, **kwargs)

    monkeypatch.setattr(status_routes.db.session, "execute", fail_once, raising=False)
    report = client.get("/api/status/report", headers={"Authorization": f"Bearer {TOKEN}"}).get_json()

    assert not failures
    assert report["database"]["ok"] is True


def test_works_before_the_new_table_exists(admin):
    StatEvent.__table__.drop(db.engine)

    report = admin.get("/api/admin/status").get_json()

    assert report["counts"]["users"] == 1
    assert report["events"] is None
    assert _codes(report)["events_unavailable"] == "warn"


# --- Recording ---------------------------------------------------------------

@pytest.fixture()
def crashing(app, client):
    """The library route fails with a message full of private details, and
    errors become 500s like on the real site."""
    app.config["PROPAGATE_EXCEPTIONS"] = False
    app.testing = False

    def crash():
        raise RuntimeError("jane@test.com sent password=hunter2")

    app.view_functions["patterns.library_patterns"] = crash
    return client


def test_server_errors_are_counted_without_their_details(crashing):
    for _ in range(3):
        assert crashing.get("/api/patterns/library?q=private-search").status_code == 500

    row = StatEvent.query.one()
    assert (row.kind, row.name, row.count) == ("server_error", "GET /api/patterns/library", 3)
    # The test's own function isn't app code, so there's no file to point at.
    assert row.detail == "RuntimeError"

    _login(crashing, _add_user(admin=True))
    report = crashing.get("/api/admin/status").get_json()
    assert _codes(report)["server_error"] == "bad"
    assert report["events"][0]["last_24h"] == 3
    for private in ("hunter2", "jane@", "private-search"):
        assert private not in json.dumps(report)


def test_an_error_in_app_code_names_the_file_and_line(app, client, monkeypatch):
    app.config["PROPAGATE_EXCEPTIONS"] = False
    app.testing = False
    monkeypatch.setattr("app.patterns.routes._library_scope", None)

    client.get("/api/patterns/library")

    assert StatEvent.query.one().detail.startswith("TypeError at patterns/routes.py:")


def test_a_failed_write_never_breaks_the_request_and_is_not_repeated(crashing, monkeypatch):
    attempts = []

    class _Down:
        dialect = db.engine.dialect

        def begin(self):
            attempts.append(1)
            raise RuntimeError("down")

    monkeypatch.setattr(type(db), "engine", _Down())
    assert crashing.get("/api/patterns/library").status_code == 500
    assert crashing.get("/api/patterns/library").status_code == 500
    monkeypatch.undo()

    assert len(attempts) == 1


def test_healthy_requests_write_nothing(client):
    client.get("/api/patterns/library")
    client.get("/api/patterns/999")  # a 404 isn't a server error
    assert StatEvent.query.count() == 0


def test_old_errors_are_deleted_but_sign_ups_kept(crashing):
    old = utcnow() - timedelta(days=40)
    for kind in ("server_error", "signup"):
        db.session.add(StatEvent(hour=old, kind=kind, name="", detail="", count=1, first_seen=old, last_seen=old))
    db.session.commit()

    crashing.get("/api/patterns/library")

    assert sorted((e.kind, e.hour == old) for e in StatEvent.query) == [("server_error", False), ("signup", True)]


def test_sign_ups_are_counted_without_who(admin):
    response = admin.post("/api/register", json={
        "username": "newbie", "email": "newbie@test.com", "password": "Str0ng-Passw0rd!",
    })
    assert response.status_code == 201
    admin.post("/api/register", json={"username": "newbie"})  # refused: not counted

    row = StatEvent.query.one()
    assert (row.kind, row.name, row.detail, row.count) == ("signup", "", "", 1)
    report = admin.get("/api/admin/status").get_json()
    assert report["counts"]["signups"] == {"last_7d": 1, "last_30d": 1}
    assert report["events"] == []


def _http_error(status):
    response = requests.Response()
    response.status_code = status
    return requests.HTTPError("https://api.test/?key=secret", response=response)


def test_email_failures_are_counted_without_the_address(app, monkeypatch):
    monkeypatch.setenv("RESEND_ONBOARDING", "onboarding-key")

    def fail(*args, **kwargs):
        raise _http_error(403)

    monkeypatch.setattr(email_module.requests, "post", fail)
    with app.test_request_context("/"):
        with pytest.raises(requests.RequestException):
            email_module.send_verification_email("jane@test.com", "jane", "tok")

    row = StatEvent.query.one()
    assert (row.kind, row.name, row.detail) == ("email_failed", "onboarding", "HTTP 403")


def test_ai_failures_and_handovers_are_counted(app, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "groq-key-value")
    monkeypatch.setenv("GEMINI_API_KEY", "gemini-key-value")
    monkeypatch.setenv("GEMINI_ALL_COUNTRIES", "true")
    monkeypatch.setattr(translation.time, "sleep", lambda _s: None)

    def fail(url, **kwargs):
        raise _http_error(429 if "groq" in url else 400)

    monkeypatch.setattr(translation.requests, "post", fail)
    with app.test_request_context("/"):
        with pytest.raises(translation.TranslationError):
            translation._call_model("private pattern text")

    rows = {(e.kind, e.name, e.detail) for e in StatEvent.query}
    assert rows == {("ai_fallback", "groq", "HTTP 429"), ("ai_failed", "gemini", "HTTP 400")}


# --- The other site ----------------------------------------------------------

def test_other_site_not_set_up(admin):
    assert admin.get("/api/admin/status/other").get_json() == {"state": "not_configured"}


def test_token_is_never_sent_unencrypted(admin, monkeypatch):
    monkeypatch.setenv("STATUS_PEER_URL", "http://other.example")
    monkeypatch.setenv("STATUS_PEER_TOKEN", "peer")
    monkeypatch.setattr(status_routes.requests, "get", lambda *a, **k: pytest.fail("sent the token over http"))
    assert admin.get("/api/admin/status/other").get_json() == {"state": "not_configured"}


def test_other_site_report_is_fetched_with_the_token(admin, monkeypatch):
    monkeypatch.setenv("STATUS_PEER_URL", "https://other.example/")
    monkeypatch.setenv("STATUS_PEER_TOKEN", "peer")
    calls = []

    class _Peer:
        status_code = 200

        def raise_for_status(self):
            pass

        def json(self):
            return {"level": "warn", "problems": [{"level": "warn", "code": "library_slow"}]}

    def fake_get(url, **kwargs):
        calls.append((url, kwargs))
        return _Peer()

    monkeypatch.setattr(status_routes.requests, "get", fake_get)
    body = admin.get("/api/admin/status/other").get_json()

    assert (body["state"], body["report"]["level"]) == ("ok", "warn")
    url, kwargs = calls[0]
    assert url == "https://other.example/api/status/report"
    assert kwargs == {"headers": {"Authorization": "Bearer peer"}, "timeout": 5, "allow_redirects": False}


@pytest.mark.parametrize("status, expected", [
    (401, {"state": "refused"}),
    (404, {"state": "refused"}),
    (502, {"state": "unreachable", "reason": "HTTP 502"}),
    (None, {"state": "unreachable", "reason": "ConnectTimeout"}),
])
def test_other_site_down_or_refusing_is_an_answer(admin, monkeypatch, status, expected):
    monkeypatch.setenv("STATUS_PEER_URL", "https://other.example")
    monkeypatch.setenv("STATUS_PEER_TOKEN", "peer")

    def fake_get(*args, **kwargs):
        if status is None:
            raise requests.ConnectTimeout("timed out")
        response = requests.Response()
        response.status_code = status
        return response

    monkeypatch.setattr(status_routes.requests, "get", fake_get)
    response = admin.get("/api/admin/status/other")

    assert response.status_code == 200
    assert response.get_json() == expected
