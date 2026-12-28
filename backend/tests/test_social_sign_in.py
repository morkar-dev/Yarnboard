"""
Signing in with Google, Apple and Microsoft (app/auth/social.py and
providers.py). The providers are faked at the one place we call them, the
token request; everything else is the real flow, cookies included.
"""

import json
import time
from urllib.parse import parse_qs, urlsplit

import jwt
import pytest
import requests
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

from app.auth import providers
from app.extensions import bcrypt, db
from app.models import SignInIdentity, StatEvent, User

SITE = "https://site.test"
PASSWORD = "password123"
MICROSOFT_ISSUER = "https://login.microsoftonline.com/9188040d-6c67-4c5b-b112-36a304b66dad/v2.0"
ISSUERS = {
    "google": "https://accounts.google.com",
    "apple": "https://appleid.apple.com",
    "microsoft": MICROSOFT_ISSUER,
}


@pytest.fixture(autouse=True)
def configured(app, monkeypatch):
    key = ec.generate_private_key(ec.SECP256R1()).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ).decode()
    for name in ("GOOGLE", "MICROSOFT"):
        monkeypatch.setenv(f"{name}_CLIENT_ID", f"{name.lower()}-app")
        monkeypatch.setenv(f"{name}_CLIENT_SECRET", f"{name.lower()}-secret")
    monkeypatch.setenv("APPLE_CLIENT_ID", "apple-app")
    monkeypatch.setenv("APPLE_TEAM_ID", "TEAM")
    monkeypatch.setenv("APPLE_KEY_ID", "KEY")
    # On one line, as someone might paste it.
    monkeypatch.setenv("APPLE_PRIVATE_KEY", key.replace("\n", "\\n"))
    app.config["PUBLIC_APP_URL"] = SITE


@pytest.fixture()
def emails(monkeypatch):
    sent = []
    monkeypatch.setattr("app.auth.social.send_verification_email", lambda *args: sent.append(args))
    return sent


class FakeProvider:
    """Answers the token request with an ID token made of `claims`."""

    def __init__(self):
        self.claims = {}
        self.status = 200
        self.requests = []

    def post(self, url, data, timeout):
        self.requests.append((url, data))
        response = requests.Response()
        response.status_code = self.status
        body = {"id_token": jwt.encode(self.claims, "x" * 32)} if self.status == 200 else {"error": "invalid_client"}
        response._content = json.dumps(body).encode()
        return response


@pytest.fixture()
def provider(monkeypatch):
    fake = FakeProvider()
    monkeypatch.setattr(providers.requests, "post", fake.post)
    return fake


def start(client, name="google", query=""):
    response = client.get(f"/api/auth/{name}/start{query}")
    assert response.status_code == 302
    return {key: value[0] for key, value in parse_qs(urlsplit(response.location).query).items()}


def sign_in(client, provider, name="google", email="jane@gmail.com", subject="1", query="", form=None, **claims):
    """The whole trip to a provider and back. Returns the final redirect."""
    sent = start(client, name, query)
    provider.claims = {
        "iss": ISSUERS[name], "aud": f"{name}-app", "exp": time.time() + 60, "nonce": sent["nonce"],
        "sub": subject, "email": email, "email_verified": True, "name": "Jane Doe",
        "picture": "https://photos.test/jane.jpg", **claims,
    }
    answer = {"state": sent["state"], "code": "the-code", **(form or {})}
    url = f"/api/auth/{name}/callback"
    if name == "apple":
        response = client.post(url, data=answer)
    else:
        response = client.get(url, query_string=answer)
    assert response.status_code == 303
    return response.location


def make_user(email="jane@gmail.com", verified=True, password=PASSWORD, username="existing"):
    user = User(
        username=username, email=email, email_verified=verified,
        password_hash=bcrypt.generate_password_hash(password).decode() if password else "",
    )
    db.session.add(user)
    db.session.commit()
    return user


def logged_in_as(client):
    response = client.get("/api/profile")
    return response.get_json()["username"] if response.status_code == 200 else None


def test_only_providers_with_every_setting_are_offered(client, monkeypatch):
    assert client.get("/api/auth/providers").get_json() == {"providers": ["google", "apple", "microsoft"]}
    monkeypatch.delenv("APPLE_KEY_ID")
    monkeypatch.setenv("MICROSOFT_CLIENT_SECRET", " ")
    assert client.get("/api/auth/providers").get_json() == {"providers": ["google"]}
    for name in ("apple", "microsoft", "nobody"):
        assert client.get(f"/api/auth/{name}/start").location == f"{SITE}/login?signin_error=signin_failed"


@pytest.mark.parametrize("name, scope", [
    ("google", "openid email profile"), ("microsoft", "openid email profile"), ("apple", "name email"),
])
def test_asks_for_name_and_email_only(client, name, scope):
    sent = start(client, name)
    assert sent["scope"] == scope
    assert sent["redirect_uri"] == f"{SITE}/api/auth/{name}/callback"


def test_sign_up_then_log_in_again(client, provider, app):
    assert sign_in(client, provider) == f"{SITE}/register/finish"
    # Nothing is saved, and nobody is logged in, before they finish.
    assert User.query.count() == 0
    assert logged_in_as(client) is None

    pending = client.get("/api/auth/pending").get_json()
    assert pending == {
        "provider": "google", "email": "jane@gmail.com", "full_name": "Jane Doe",
        "account_exists": False, "log_in_with": [],
    }
    response = client.post("/api/auth/finish", json={"username": "jane", "full_name": " Jane  D "})
    assert response.status_code == 201
    assert response.get_json()["logged_in"] is True
    assert logged_in_as(client) == "jane"
    user = User.query.one()
    assert (user.email, user.email_verified, user.password_hash) == ("jane@gmail.com", True, "")
    assert SignInIdentity.query.one().full_name == "Jane D"
    # The status page counts it as a sign-up.
    assert StatEvent.query.filter_by(kind="signup").one().count == 1
    # The sign-up can't be finished twice.
    assert client.get("/api/auth/pending").status_code == 400

    # Known by the account id, even with a new email.
    other = app.test_client()
    assert sign_in(other, provider, email="new@gmail.com") == f"{SITE}/"
    assert logged_in_as(other) == "jane"


def test_remember_and_hebrew_are_kept(client, provider):
    assert sign_in(client, provider, query="?lang=he&remember=1") == f"{SITE}/he/register/finish"
    response = client.post("/api/auth/finish", json={"username": "jane"})
    session_cookie = next(c for c in response.headers.getlist("Set-Cookie") if c.startswith("session="))
    assert "Expires=" in session_cookie
    assert sign_in(client, provider, query="?lang=he") == f"{SITE}/he/"


def test_username_rules(client, provider):
    make_user(email="other@test.com", username="taken")
    sign_in(client, provider)
    for username, code in (("", "missing_fields"), ("x" * 31, "username_too_long"), ("taken", "username_taken")):
        assert client.post("/api/auth/finish", json={"username": username}).get_json()["code"] == code


def test_accounts_without_a_password_cant_use_the_login_form(client, provider, app):
    sign_in(client, provider)
    client.post("/api/auth/finish", json={"username": "jane"})
    for password in ("", " ", PASSWORD):
        response = app.test_client().post("/api/login", json={"email": "jane@gmail.com", "password": password})
        assert response.status_code == 401


# --- An account with that email already exists ------------------------------


@pytest.mark.parametrize("name", ["google", "apple", "microsoft"])
def test_a_matching_email_alone_never_opens_an_account(client, provider, name):
    make_user(email="jane@outlook.com")
    assert sign_in(client, provider, name, email="Jane@Outlook.com") == f"{SITE}/register/finish"
    assert client.get("/api/auth/pending").get_json()["account_exists"] is True
    assert client.post("/api/auth/finish", json={"username": "new"}).get_json()["code"] == "account_already_exists"
    assert client.post("/api/auth/connect", json={"password": "wrong"}).status_code == 401
    assert client.post("/api/auth/connect", json={}).status_code == 401
    assert logged_in_as(client) is None
    assert SignInIdentity.query.count() == 0


def test_the_password_connects_them_once(client, provider, app):
    make_user()
    sign_in(client, provider)
    assert client.post("/api/auth/connect", json={"password": PASSWORD}).status_code == 200
    assert logged_in_as(client) == "existing"
    other = app.test_client()
    assert sign_in(other, provider) == f"{SITE}/"
    assert logged_in_as(other) == "existing"
    # The password keeps working.
    login = app.test_client().post("/api/login", json={"email": "jane@gmail.com", "password": PASSWORD})
    assert login.status_code == 200


def test_an_account_without_a_password_says_how_it_logs_in(client, provider):
    sign_in(client, provider, email="jane@outlook.com")
    client.post("/api/auth/finish", json={"username": "jane"})
    client.post("/api/logout")
    sign_in(client, provider, "microsoft", email="jane@outlook.com")
    assert client.get("/api/auth/pending").get_json()["log_in_with"] == ["google"]
    for password in ("", "anything"):
        assert client.post("/api/auth/connect", json={"password": password}).status_code == 401


def test_whoever_took_the_address_without_confirming_it_is_locked_out(client, provider, app, emails):
    """Someone signs up with Jane's address before she does, both ways they
    could, and never confirms it. Then Jane signs up with Google."""
    attacker = app.test_client()
    sign_in(attacker, provider, "microsoft", email="jane@example.com", subject="attacker")
    attacker.post("/api/auth/finish", json={"username": "attacker"})
    squatter = User.query.one()
    squatter.password_hash = bcrypt.generate_password_hash(PASSWORD).decode()
    db.session.commit()
    old_token = squatter.email_verify_token

    sign_in(client, provider, email="jane@example.com")
    assert client.get("/api/auth/pending").get_json()["account_exists"] is False
    assert client.post("/api/auth/finish", json={"username": "jane"}).status_code == 201
    assert logged_in_as(client) == "jane"

    assert attacker.post("/api/login", json={"email": "jane@example.com", "password": PASSWORD}).status_code == 401
    assert attacker.post("/api/verify-email", json={"token": old_token}).status_code == 400
    assert sign_in(attacker, provider, "microsoft", email="jane@example.com", subject="attacker").endswith("/finish")
    assert logged_in_as(attacker) is None


# --- Emails the provider doesn't vouch for ----------------------------------


@pytest.mark.parametrize("name, email, claims", [
    ("microsoft", "jane@example.com", {}),
    ("google", "jane@example.com", {"email_verified": False}),
])
def test_an_unproven_email_must_be_confirmed_first(client, provider, emails, name, email, claims):
    sign_in(client, provider, name, email=email, **claims)
    response = client.post("/api/auth/finish", json={"username": "jane"})
    assert response.get_json() == {"logged_in": False, "email": email}
    assert logged_in_as(client) is None
    assert len(emails) == 1

    # Trying again too soon doesn't send another email.
    assert sign_in(client, provider, name, email=email, **claims) == f"{SITE}/login?signin_error=signin_verify_email"
    assert len(emails) == 1

    client.post("/api/verify-email", json={"token": emails[0][2]})
    assert sign_in(client, provider, name, email=email, **claims) == f"{SITE}/"
    assert logged_in_as(client) == "jane"


def test_an_unproven_email_never_replaces_an_unconfirmed_account(client, provider):
    """Including one made after they came back from the provider."""
    sign_in(client, provider, "microsoft", email="jane@example.com")
    make_user(email="jane@example.com", verified=False)
    response = client.post("/api/auth/finish", json={"username": "jane"})
    assert response.get_json()["code"] == "account_already_exists"
    user = User.query.one()
    assert user.username == "existing" and user.password_hash


def test_microsofts_own_addresses_need_no_confirmation(client, provider):
    sign_in(client, provider, "microsoft", email="jane@hotmail.com")
    assert client.post("/api/auth/finish", json={"username": "jane"}).get_json()["logged_in"] is True


# --- Apple ------------------------------------------------------------------


def test_apple_sends_the_name_separately_and_may_hide_the_email(client, provider):
    form = {"user": json.dumps({"name": {"firstName": "Jane\n", "lastName": "Doe\u202e"}})}
    sign_in(client, provider, "apple", email="abc@privaterelay.appleid.com", form=form, email_verified="true")
    pending = client.get("/api/auth/pending").get_json()
    assert (pending["full_name"], pending["email"]) == ("Jane Doe", "abc@privaterelay.appleid.com")
    assert client.post("/api/auth/finish", json={"username": "jane"}).get_json()["logged_in"] is True

    _, data = provider.requests[0]
    secret = jwt.decode(data["client_secret"], options={"verify_signature": False})
    assert (secret["iss"], secret["sub"]) == ("TEAM", "apple-app")


@pytest.mark.parametrize("user", ["", "not json", "[]", '{"name": null}', '{"name": {"firstName": null}}'])
def test_apple_without_a_usable_name(client, provider, user):
    assert sign_in(client, provider, "apple", form={"user": user}).endswith("/register/finish")
    assert client.get("/api/auth/pending").get_json()["full_name"] == ""


def test_apples_cookie_survives_its_cross_site_post_in_production(app, client):
    app.config["SESSION_COOKIE_SECURE"] = True
    cookie = client.get("/api/auth/apple/start").headers["Set-Cookie"]
    assert "SameSite=None" in cookie and "Secure" in cookie and "HttpOnly" in cookie
    assert "SameSite=Lax" in client.get("/api/auth/google/start").headers["Set-Cookie"]


# --- Answers that must be refused -------------------------------------------


@pytest.mark.parametrize("claims", [
    {"aud": "another-app"}, {"iss": "https://evil.test"}, {"nonce": "old"}, {"exp": 1}, {"exp": None}, {"sub": ""},
])
def test_a_token_that_isnt_for_this_sign_in_is_refused(client, provider, claims):
    assert sign_in(client, provider, **claims) == f"{SITE}/login?signin_error=signin_failed"
    assert client.get("/api/auth/pending").status_code == 400


def test_work_accounts_are_refused(client, provider):
    issuer = "https://login.microsoftonline.com/11111111-1111-1111-1111-111111111111/v2.0"
    assert sign_in(client, provider, "microsoft", iss=issuer).endswith("signin_error=signin_failed")


def test_a_callback_this_browser_didnt_start_is_refused(client, provider, app):
    sent = start(app.test_client())
    expired = f"{SITE}/login?signin_error=signin_expired"
    url = "/api/auth/google/callback"
    assert client.get(url, query_string={"state": sent["state"], "code": "c"}).location == expired
    start(client)
    assert client.get(url, query_string={"state": sent["state"], "code": "c"}).location == expired
    sent = start(client)
    # Another provider's answer, or the same one twice.
    assert client.get("/api/auth/microsoft/callback", query_string={"state": sent["state"]}).location == expired
    assert client.get(url, query_string={"state": sent["state"], "code": "c"}).location == expired
    assert provider.requests == []


def test_cancelling_goes_back_to_the_login_page(client, provider):
    sent = start(client, query="?lang=he")
    response = client.get(
        "/api/auth/google/callback", query_string={"state": sent["state"], "error": "access_denied"}
    )
    assert response.location == f"{SITE}/he/login"


def test_no_email_from_the_provider(client, provider):
    assert sign_in(client, provider, email="") == f"{SITE}/login?signin_error=signin_no_email"


def test_a_refused_token_request_logs_the_reason_but_no_secret(client, provider, caplog):
    provider.status = 401
    assert sign_in(client, provider).endswith("signin_failed")
    assert "invalid_client" in caplog.text
    assert "google-secret" not in caplog.text and "the-code" not in caplog.text


def test_starting_on_another_address_of_the_site_moves_to_the_main_one(client):
    headers = {"X-Forwarded-Host": "site-preview.test"}
    response = client.get("/api/auth/google/start?lang=he", headers=headers)
    assert response.location == f"{SITE}/api/auth/google/start?lang=he&moved=1"
    # Never in a loop.
    response = client.get("/api/auth/google/start?moved=1", headers=headers)
    assert response.location.startswith("https://accounts.google.com/")
