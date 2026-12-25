"""Small helpers shared across blueprints."""

import hashlib
import hmac
import time

from flask import current_app, session

from .extensions import db
from .models import User

# A "Remember me" cookie is re-issued (with a fresh 30-day expiry, see
# PERMANENT_SESSION_LIFETIME in config.py) at most this often.
SESSION_RENEW_AFTER_SECONDS = 24 * 60 * 60
# Renewal stops this long after the login itself, so a stolen cookie can't
# be kept alive forever: the session lives entirely in the cookie, and
# logging out only removes it from the browser that logs out.
SESSION_MAX_AGE_SECONDS = 180 * 24 * 60 * 60


def _password_stamp(user: User) -> str:
    """Changes whenever the user's password does. Keyed with SECRET_KEY
    because the session cookie is signed but readable."""
    key = current_app.config["SECRET_KEY"].encode("utf-8")
    message = b"session-password:" + user.password_hash.encode("utf-8")
    return hmac.new(key, message, hashlib.sha256).hexdigest()[:32]


def start_session(user: User, remember: bool) -> None:
    """Log `user` in. With `remember` the cookie outlives the browser;
    without it, it's a browser-session cookie."""
    now = int(time.time())
    session.clear()
    session["user_id"] = user.id
    session["password_stamp"] = _password_stamp(user)
    session["login_at"] = now
    session["renewed_at"] = now
    session.permanent = remember


def end_session() -> None:
    """Log out. An emptied session makes Flask delete the cookie."""
    session.clear()


def get_current_user_id():
    """
    Return the logged-in user's id from the session cookie, or None.

    Ends the session if the account is gone, its password changed since
    login, or the login is past SESSION_MAX_AGE_SECONDS.
    """
    user_id = session.get("user_id")
    if user_id is None:
        return None

    user = db.session.get(User, user_id)
    if not user:
        end_session()
        return None

    # Cookies from before "Remember me" hold only user_id. They stay valid
    # until they'd have ended anyway, and are never renewed.
    stamp = session.get("password_stamp")
    if stamp is None:
        return user_id

    now = int(time.time())
    if (
        not hmac.compare_digest(stamp, _password_stamp(user))
        or now - session["login_at"] >= SESSION_MAX_AGE_SECONDS
    ):
        end_session()
        return None
    return user_id


def renew_session() -> None:
    """
    Extend a remembered session that hasn't been renewed for a day. Call
    only after get_current_user_id() accepted it.

    Only GET /api/profile (every page load) does this: the frontend never
    runs that call alongside a logout (withSessionLock in api/client.ts), so
    a renewed cookie can't arrive after the logout that should have ended it.
    """
    now = int(time.time())
    if session.permanent and now - session.get("renewed_at", now) >= SESSION_RENEW_AFTER_SECONDS:
        session["renewed_at"] = now
