"""How long a login lasts: "Remember me", renewal, and what ends it."""

import time
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

import pytest

from app import create_app
from app.extensions import bcrypt, db
from app.models import User

DAY = 24 * 60 * 60
EMAIL = "jane@test.com"
PASSWORD = "password123"


@pytest.fixture()
def user(app):
    jane = User(
        username="jane",
        email=EMAIL,
        password_hash=bcrypt.generate_password_hash(PASSWORD).decode("utf-8"),
        email_verified=True,
    )
    db.session.add(jane)
    db.session.commit()
    return jane


@pytest.fixture()
def later(monkeypatch):
    """later(days) moves the server's clock to that many days from now."""
    real_time = time.time

    def move(days):
        monkeypatch.setattr(time, "time", lambda: real_time() + days * DAY)

    return move


def log_in(client, **extra):
    response = client.post("/api/login", json={"email": EMAIL, "password": PASSWORD, **extra})
    assert response.status_code == 200
    return response


def session_cookie(response):
    """The session Set-Cookie header, or None if the response sent none."""
    return next((c for c in response.headers.getlist("Set-Cookie") if c.startswith("session=")), None)


def expiry(cookie):
    attributes = dict(part.split("=", 1) for part in cookie.split("; ") if "=" in part)
    return parsedate_to_datetime(attributes["Expires"])


@pytest.mark.parametrize("extra", [{}, {"remember": False}, {"remember": "false"}])
def test_login_without_remember_is_a_browser_session_cookie(client, user, extra):
    cookie = session_cookie(log_in(client, **extra))
    assert "Expires" not in cookie and "Max-Age" not in cookie
    assert "HttpOnly" in cookie


def test_login_with_remember_lasts_30_days(client, user):
    cookie = session_cookie(log_in(client, remember=True))
    remaining = expiry(cookie) - datetime.now(timezone.utc)
    assert timedelta(days=29, hours=23) < remaining <= timedelta(days=30)
    assert "HttpOnly" in cookie


def test_remembered_cookie_is_renewed_at_most_once_a_day(client, user, later):
    log_in(client, remember=True)
    assert session_cookie(client.get("/api/profile")) is None

    later(2)
    assert "Expires" in session_cookie(client.get("/api/profile"))
    assert session_cookie(client.get("/api/profile")) is None


def test_only_the_profile_check_renews(client, user, later):
    """Anything else could still be in flight when the user logs out."""
    log_in(client, remember=True)
    later(2)
    response = client.get("/api/patterns/mine")
    assert response.status_code == 200
    assert session_cookie(response) is None


def test_regular_use_keeps_a_remembered_login_past_30_days(client, user, later):
    log_in(client, remember=True)
    for day in (20, 40, 60):
        later(day)
        assert client.get("/api/profile").status_code == 200


def test_remembered_login_ends_after_30_days_without_a_visit(client, user, later):
    log_in(client, remember=True)
    later(31)
    assert client.get("/api/profile").status_code == 401


def test_renewal_stops_180_days_after_login(client, user, later):
    log_in(client, remember=True)
    for day in range(20, 180, 20):
        later(day)
        assert client.get("/api/profile").status_code == 200
    later(181)
    assert client.get("/api/profile").status_code == 401


def test_unremembered_cookie_is_not_renewed(client, user, later):
    log_in(client)
    later(2)
    response = client.get("/api/profile")
    assert response.status_code == 200
    assert session_cookie(response) is None


@pytest.mark.parametrize("remember", [True, False])
def test_logout_deletes_the_cookie(client, user, remember):
    log_in(client, remember=remember)
    assert expiry(session_cookie(client.post("/api/logout"))) < datetime.now(timezone.utc)
    assert client.get_cookie("session") is None
    assert client.get("/api/profile").status_code == 401


def test_logging_in_again_without_remember_drops_the_long_cookie(client, user):
    log_in(client, remember=True)
    assert "Expires" not in session_cookie(log_in(client))


@pytest.mark.parametrize("path", ["/api/profile", "/api/patterns/mine", "/api/stitch-fiddle/links"])
def test_password_change_ends_existing_sessions(client, user, path):
    log_in(client, remember=True)
    assert client.get(path).status_code == 200
    user.password_hash = bcrypt.generate_password_hash("new-password1").decode("utf-8")
    db.session.commit()
    assert client.get(path).status_code == 401
    assert client.get_cookie("session") is None


@pytest.mark.parametrize("path", ["/api/profile", "/api/patterns/mine", "/api/stitch-fiddle/links"])
def test_deleted_account_ends_existing_sessions(client, user, path):
    log_in(client, remember=True)
    db.session.delete(user)
    db.session.commit()
    assert client.get(path).status_code == 401


def test_cookie_from_before_remember_me_still_works(client, user):
    with client.session_transaction() as session:
        session["user_id"] = user.id
    response = client.get("/api/profile")
    assert response.status_code == 200
    assert session_cookie(response) is None


def test_production_cookies_are_secure_and_cleared_by_logout(monkeypatch, tmp_path):
    monkeypatch.setenv("FLASK_ENV", "production")
    app = create_app(config_overrides={
        "SECRET_KEY": "test-only",
        "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path}/prod.db",
        "RATELIMIT_ENABLED": False,
    })
    client = app.test_client()
    with app.app_context():
        db.create_all()
        db.session.add(User(
            username="jane", email=EMAIL, email_verified=True,
            password_hash=bcrypt.generate_password_hash(PASSWORD).decode("utf-8"),
        ))
        db.session.commit()
        for cookie in (
            session_cookie(log_in(client, remember=True)),
            session_cookie(client.post("/api/logout", base_url="https://localhost")),
        ):
            assert "Secure" in cookie and "SameSite=None" in cookie
        db.session.remove()
        db.engine.dispose()
