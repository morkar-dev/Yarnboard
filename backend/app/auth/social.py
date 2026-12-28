"""
Signing up and logging in with a Google, Apple or Microsoft account.

1. GET  /api/auth/<provider>/start     sends the browser to the provider.
2. GET or POST .../<provider>/callback the provider sends it back.
   - A provider account we know: logged in.
   - Otherwise nothing is saved yet. Who they are is kept in a signed,
     short-lived cookie, and they go on to /register/finish.
3. That page asks GET /api/auth/pending what to show, then either
   - POST /api/auth/finish   picks a username and creates the account, or
   - POST /api/auth/connect  an account with that email already exists: its
     password, once, connects the two.

A matching email alone never logs anyone in to an existing account. Its
owner has to prove it with the password, so controlling (or faking) an
address at a provider isn't enough to take an account over.

Accounts made this way have an empty password_hash, which login() refuses.
"""

import base64
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode, urlsplit

import requests
from flask import current_app, jsonify, redirect, request
from itsdangerous import BadSignature, URLSafeTimedSerializer
from sqlalchemy.exc import IntegrityError

from ..email import send_verification_email
from ..extensions import bcrypt, db, limiter
from ..models import SignInIdentity, User
from ..utils import start_session
from .providers import PROVIDERS, Profile, ProviderError, authorize_url, clean_name, configured_providers, fetch_profile
from .routes import EMAIL_RE, USERNAME_MAX_LENGTH, _issue_verify_token, _merge_guest_progress, auth_bp

COOKIE_PATH = "/api/auth"
# Between leaving for the provider and coming back.
STATE_COOKIE = "yarnboard_signin"
STATE_MAX_AGE_SECONDS = 15 * 60
# Between coming back and finishing the sign-up form.
PENDING_COOKIE = "yarnboard_signup"
PENDING_MAX_AGE_SECONDS = 30 * 60
EMAIL_MAX_LENGTH = 120  # User.email
# Trying to log in before following the emailed link sends a new link, at
# most this often.
RESEND_AFTER = timedelta(minutes=5)


def _serializer(cookie: str) -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt=cookie)


def _set_cookie(response, cookie: str, value: dict, max_age: int, cross_site: bool = False) -> None:
    secure = current_app.config["SESSION_COOKIE_SECURE"]
    response.set_cookie(
        cookie,
        _serializer(cookie).dumps(value),
        max_age=max_age,
        path=COOKIE_PATH,
        httponly=True,
        secure=secure,
        # Apple comes back with a cross-site POST, which carries only
        # SameSite=None cookies, and browsers accept those only over HTTPS.
        samesite="None" if cross_site and secure else "Lax",
    )


def _read_cookie(cookie: str, max_age: int) -> dict | None:
    try:
        return _serializer(cookie).loads(request.cookies.get(cookie, ""), max_age=max_age)
    except BadSignature:  # missing, changed or expired
        return None


def _site_url() -> str:
    return current_app.config["PUBLIC_APP_URL"]


def _redirect_uri(provider: str) -> str:
    base = current_app.config["SIGN_IN_CALLBACK_BASE_URL"] or _site_url()
    return f"{base}/api/auth/{provider}/callback"


def _to_page(path: str, language: str, **params):
    """Send the browser to one of the site's own pages. 303, so that Apple's
    POST is followed by a GET."""
    prefix = "/he" if language == "he" else ""
    query = f"?{urlencode(params)}" if params else ""
    response = redirect(f"{_site_url()}{prefix}{path}{query}", code=303)
    response.headers["Cache-Control"] = "no-store"
    return response


@auth_bp.route("/auth/providers", methods=["GET"])
def list_providers():
    """
    Which outside accounts this site accepts for signing in.
    ---
    tags: [Auth]
    responses:
      200:
        description: Names of the providers that are set up
    """
    return jsonify({"providers": configured_providers()}), 200


@auth_bp.route("/auth/<name>/start", methods=["GET"])
@limiter.limit("60 per hour")
def start_sign_in(name):
    """
    Send the browser to Google, Apple or Microsoft to sign in.
    ---
    tags: [Auth]
    parameters:
      - {in: path, name: name, type: string, required: true}
      - {in: query, name: lang, type: string}
      - {in: query, name: remember, type: string}
    responses:
      302:
        description: To the provider
    """
    language = "he" if request.args.get("lang") == "he" else "en"
    provider = PROVIDERS.get(name)
    if not provider or not provider.configured:
        return _to_page("/login", language, signin_error="signin_failed")

    # The provider returns to PUBLIC_APP_URL. Started on another address of
    # the site, the cookie set below wouldn't be there, so move first. Once
    # only: "moved" stops a loop if the two never match.
    host = request.headers.get("X-Forwarded-Host", "")
    if host and host != urlsplit(_site_url()).netloc and "moved" not in request.args:
        query = urlencode({**request.args.to_dict(), "moved": "1"})
        return redirect(f"{_site_url()}/api/auth/{name}/start?{query}")

    state, nonce, verifier = (secrets.token_urlsafe(32) for _ in range(3))
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    response = redirect(authorize_url(provider, _redirect_uri(name), state, nonce, challenge))
    response.headers["Cache-Control"] = "no-store"
    _set_cookie(response, STATE_COOKIE, {
        "provider": name,
        "state": state,
        "nonce": nonce,
        "verifier": verifier,
        "language": language,
        "remember": request.args.get("remember") == "1",
    }, STATE_MAX_AGE_SECONDS, cross_site=provider.form_post)
    return response


@auth_bp.route("/auth/<name>/callback", methods=["GET", "POST"])
@limiter.limit("60 per hour")
def finish_sign_in(name):
    """
    Where Google, Apple or Microsoft sends the browser back to.
    ---
    tags: [Auth]
    parameters:
      - {in: path, name: name, type: string, required: true}
    responses:
      303:
        description: To the site, logged in, or to the page that finishes the sign-up
    """
    saved = _read_cookie(STATE_COOKIE, STATE_MAX_AGE_SECONDS)
    response = _handle_callback(name, saved)
    response.delete_cookie(STATE_COOKIE, path=COOKIE_PATH)
    return response


def _handle_callback(name: str, saved: dict | None):
    answer = request.form if request.method == "POST" else request.args
    provider = PROVIDERS.get(name)
    language = saved["language"] if saved else "en"
    # Without a matching state, this isn't the end of a sign-in that this
    # browser started.
    if (
        not provider
        or not provider.configured
        or not saved
        or saved["provider"] != name
        or not hmac.compare_digest(saved["state"].encode(), answer.get("state", "").encode())
    ):
        return _to_page("/login", language, signin_error="signin_expired")

    if answer.get("error") or not answer.get("code"):
        if answer.get("error") in ("access_denied", "user_cancelled_authorize"):
            return _to_page("/login", language)  # they pressed Cancel
        current_app.logger.warning("%s sign-in came back with an error: %r", name, answer.get("error", "")[:60])
        return _to_page("/login", language, signin_error="signin_failed")

    try:
        profile = fetch_profile(
            provider, answer["code"], _redirect_uri(name), saved["nonce"], saved["verifier"], answer.get("user", "")
        )
    except ProviderError as exc:
        current_app.logger.error("%s sign-in failed: %s", name, exc)
        return _to_page("/login", language, signin_error="signin_failed")

    identity = SignInIdentity.query.filter_by(provider=name, subject=profile.subject).first()
    if identity:
        user = db.session.get(User, identity.user_id)
        if not user.email_verified:
            _resend_verification(user)
            return _to_page("/login", language, signin_error="signin_verify_email")
        start_session(user, remember=saved["remember"])
        return _to_page("/", language)

    if not EMAIL_RE.match(profile.email) or len(profile.email) > EMAIL_MAX_LENGTH:
        return _to_page("/login", language, signin_error="signin_no_email")

    response = _to_page("/register/finish", language)
    _set_cookie(response, PENDING_COOKIE, {
        "provider": profile.provider,
        "subject": profile.subject,
        "email": profile.email,
        "email_verified": profile.email_verified,
        "full_name": profile.full_name,
        "remember": saved["remember"],
    }, PENDING_MAX_AGE_SECONDS)
    return response


def _resend_verification(user: User) -> None:
    issued_at = user.email_verify_token_created_at
    now = datetime.now(timezone.utc)
    if issued_at and now - issued_at.replace(tzinfo=timezone.utc) < RESEND_AFTER:
        return
    _issue_verify_token(user)
    db.session.commit()
    _send_verification(user)


def _send_verification(user: User) -> None:
    try:
        send_verification_email(user.email, user.username, user.email_verify_token)
    except requests.RequestException:
        # As in register(): the account exists, and a new link can be sent.
        current_app.logger.exception("Failed to send a verification email to user %s", user.id)


def _read_pending() -> tuple[Profile, bool] | tuple[None, None]:
    """The sign-up in progress and whether to remember the login."""
    pending = _read_cookie(PENDING_COOKIE, PENDING_MAX_AGE_SECONDS)
    if not pending:
        return None, None
    remember = pending.pop("remember")
    return Profile(**pending), remember


def _expired():
    return jsonify({
        "error": "This sign-in took too long. Please start again.",
        "code": "signin_expired",
    }), 400


def _must_connect(user: User, profile: Profile) -> bool:
    """Whether this person must prove that `user`, which has their email, is
    theirs.

    An account whose email nobody ever confirmed doesn't count once the
    provider vouches for the address: whoever made it never showed that it
    was theirs. finish() takes it over.
    """
    return user.email_verified or not profile.email_verified


def _account_to_connect(profile: Profile) -> User | None:
    user = User.query.filter_by(email=profile.email).first()
    return user if user and _must_connect(user, profile) else None


@auth_bp.route("/auth/pending", methods=["GET"])
def pending_sign_up():
    """
    The sign-up waiting to be finished in this browser.
    ---
    tags: [Auth]
    responses:
      200:
        description: Provider, email, full name, and how to go on
      400:
        description: Nothing is waiting, or it took too long
    """
    profile, _ = _read_pending()
    if not profile:
        return _expired()
    existing = _account_to_connect(profile)
    return jsonify({
        "provider": profile.provider,
        "email": profile.email,
        "full_name": profile.full_name,
        # An account with this email exists: connect it with its password...
        "account_exists": existing is not None,
        # ...or, if it has none, log in the way it was made.
        "log_in_with": (
            sorted({i.provider for i in SignInIdentity.query.filter_by(user_id=existing.id)})
            if existing and not existing.password_hash else []
        ),
    }), 200


@auth_bp.route("/auth/finish", methods=["POST"])
@limiter.limit("10 per hour")
def finish_sign_up():
    """
    Create the account, with the username its owner picked.
    ---
    tags: [Auth]
    parameters:
      - in: body
        name: body
        required: true
        schema:
          type: object
          required: [username]
          properties:
            username: {type: string}
            full_name: {type: string}
    responses:
      201:
        description: Account created. logged_in is false if the email must be verified first
      400:
        description: Bad username, or the sign-in took too long
      409:
        description: That username or email is taken
    """
    profile, remember = _read_pending()
    if not profile:
        return _expired()
    data = request.get_json(silent=True) or {}
    username = str(data.get("username") or "").strip()
    if not username:
        return jsonify({"error": "username is required", "code": "missing_fields"}), 400
    if len(username) > USERNAME_MAX_LENGTH:
        return jsonify({
            "error": f"Username must be at most {USERNAME_MAX_LENGTH} characters.",
            "code": "username_too_long",
            "max": USERNAME_MAX_LENGTH,
        }), 400

    # Looked up once: a second look could find an account made in between,
    # and replace it without this check.
    user = User.query.filter_by(email=profile.email).first()
    if user and _must_connect(user, profile):
        return jsonify({
            "error": "A user with that email or username already exists",
            "code": "account_already_exists",
        }), 409
    if User.query.filter(User.username == username, User.id != (user.id if user else None)).first():
        return _username_taken()

    if not user:
        user = User(email=profile.email)
        db.session.add(user)
    user.username = username
    # If the address was taken by an account nobody ever confirmed, whoever
    # made it must be left with no way in: not its password, not the emailed
    # link, and not another provider account.
    if user.id:
        SignInIdentity.query.filter_by(user_id=user.id).delete()
    user.password_hash = ""
    user.email_verified = profile.email_verified
    user.email_verify_token = None
    user.email_verify_token_created_at = None
    if not profile.email_verified:
        _issue_verify_token(user)
    try:
        db.session.flush()
        _add_identity(user, profile, clean_name(data.get("full_name")))
        _merge_guest_progress(user, data.get("guest_progress"))
        db.session.commit()
    except IntegrityError:  # the same name or sign-in, a moment earlier
        db.session.rollback()
        return _username_taken()

    if user.email_verified:
        start_session(user, remember=remember)
    else:
        _send_verification(user)
    response = jsonify({"logged_in": user.email_verified, "email": user.email})
    response.delete_cookie(PENDING_COOKIE, path=COOKIE_PATH)
    return response, 201


def _username_taken():
    return jsonify({"error": "That username is taken. Try another one.", "code": "username_taken"}), 409


def _add_identity(user: User, profile: Profile, full_name: str) -> None:
    db.session.add(SignInIdentity(
        user_id=user.id, provider=profile.provider, subject=profile.subject, full_name=full_name or None,
    ))


@auth_bp.route("/auth/connect", methods=["POST"])
@limiter.limit("10 per hour")
def connect_account():
    """
    Connect this sign-in to the account that already has its email.
    ---
    tags: [Auth]
    parameters:
      - in: body
        name: body
        required: true
        schema:
          type: object
          required: [password]
          properties:
            password: {type: string}
    responses:
      200:
        description: Connected and logged in
      400:
        description: The sign-in took too long
      401:
        description: Wrong password
      403:
        description: Email not verified yet
    """
    profile, remember = _read_pending()
    if not profile:
        return _expired()
    data = request.get_json(silent=True) or {}
    user = _account_to_connect(profile)
    if not user or not user.password_hash or not bcrypt.check_password_hash(
        user.password_hash, str(data.get("password") or "")
    ):
        return jsonify({"error": "That's not the right password.", "code": "wrong_password"}), 401
    if not user.email_verified:
        return jsonify({
            "error": "Please verify your email before logging in. Check your inbox for the link.",
            "code": "email_not_verified",
        }), 403

    _add_identity(user, profile, profile.full_name)
    try:
        db.session.commit()
    except IntegrityError:  # already connected, by a double click
        db.session.rollback()
    start_session(user, remember=remember)
    response = jsonify({"logged_in": True, "email": user.email})
    response.delete_cookie(PENDING_COOKIE, path=COOKIE_PATH)
    return response, 200
