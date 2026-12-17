"""
Product-update newsletter: users opt in from Notification settings (off
by default -- marketing email needs prior consent), an admin writes and
sends it from the admin page, and every email has a one-click
unsubscribe link that works without logging in.

The opt-in lives in User.notification_settings under "newsletter"
({"email": bool}), next to the per-pattern notification toggles, so no
schema change is needed. Each send is stored as a NewsletterIssue and,
once it has gone out, shown to everyone on the public Updates page
(GET /api/updates, the frontend's /updates).
"""

import hmac
import os
from datetime import datetime, timedelta, timezone

import requests
from flask import Blueprint, current_app, jsonify, request
from itsdangerous import BadSignature, URLSafeSerializer

from .. import translation
from ..email import newsletter_html, send_newsletter_batch, send_weekly_draft_for_review
from ..extensions import db, limiter
from ..models import NewsletterIssue, User, WeeklyNewsletterDraft
from .weekly import draft_weekly_update
from ..utils import get_current_user_id

newsletter_bp = Blueprint("newsletter", __name__, url_prefix="/api")

MAX_SUBJECT_LENGTH = 150
MAX_BODY_LENGTH = 20_000


def is_subscribed(user: User) -> bool:
    return bool((user.notification_settings or {}).get("newsletter", {}).get("email", False))


def set_subscribed(user: User, value: bool) -> None:
    settings = dict(user.notification_settings or {})
    settings["newsletter"] = {"email": bool(value)}
    user.notification_settings = settings


def subscribers() -> list[User]:
    """Verified accounts that turned the newsletter on. Filtered in Python:
    the opt-in sits inside a JSON column, and the user table is small."""
    return [u for u in User.query.filter_by(email_verified=True).order_by(User.id) if is_subscribed(u)]


def _serializer() -> URLSafeSerializer:
    return URLSafeSerializer(current_app.config["SECRET_KEY"], salt="newsletter-unsubscribe")


def unsubscribe_token(user: User) -> str:
    return _serializer().dumps({"u": user.id})


def _current_user():
    user_id = get_current_user_id()
    return User.query.get(user_id) if user_id else None


def _require_login():
    user = _current_user()
    if not user:
        return None, (jsonify({"error": "Unauthorized", "code": "unauthorized"}), 401)
    return user, None


def _require_admin():
    user, error = _require_login()
    if error:
        return None, error
    if not user.is_admin:
        return None, (jsonify({"error": "Only admins can send newsletters.", "code": "forbidden"}), 403)
    return user, None


def _read_newsletter():
    """(subject, body, error_response) from the request body."""
    data = request.get_json(silent=True) or {}
    subject = (data.get("subject") or "").strip()
    body = (data.get("body") or "").strip()
    if not subject or not body:
        return None, None, (jsonify({"error": "Write a subject and a message first.", "code": "newsletter_empty"}), 400)
    if len(subject) > MAX_SUBJECT_LENGTH or len(body) > MAX_BODY_LENGTH:
        return None, None, (jsonify({
            "error": f"Keep the subject under {MAX_SUBJECT_LENGTH} characters and the message under {MAX_BODY_LENGTH}.",
            "code": "newsletter_too_long",
        }), 400)
    return subject, body, None


# ---- Subscribers ----------------------------------------------------------

@newsletter_bp.route("/newsletter/subscription", methods=["GET"])
def get_subscription():
    """Whether the logged-in user gets product update emails."""
    user, error = _require_login()
    if error:
        return error
    return jsonify({"subscribed": is_subscribed(user)}), 200


@newsletter_bp.route("/newsletter/subscription", methods=["PUT"])
def update_subscription():
    """Turn product update emails on or off: body {"subscribed": bool}."""
    user, error = _require_login()
    if error:
        return error
    data = request.get_json(silent=True) or {}
    if not isinstance(data.get("subscribed"), bool):
        return jsonify({"error": "subscribed must be true or false.", "code": "missing_fields"}), 400
    set_subscribed(user, data["subscribed"])
    db.session.commit()
    return jsonify({"subscribed": is_subscribed(user)}), 200


@newsletter_bp.route("/newsletter/unsubscribe", methods=["POST"])
@limiter.limit("30/hour")
def unsubscribe():
    """
    Unsubscribe with the token from a newsletter email, no login needed.
    The token comes in the query string (mail apps' one-click
    List-Unsubscribe POST) or the JSON body (the /unsubscribe page).
    """
    token = request.args.get("token") or (request.get_json(silent=True) or {}).get("token") or ""
    try:
        user_id = _serializer().loads(token)["u"]
    except (BadSignature, KeyError, TypeError):
        return jsonify({
            "error": "This unsubscribe link isn't valid. Log in and turn off product updates in Notification settings.",
            "code": "invalid_unsubscribe_token",
        }), 400
    user = User.query.get(user_id)
    if user:
        set_subscribed(user, False)
        db.session.commit()
    return jsonify({"unsubscribed": True}), 200


# ---- Admin ----------------------------------------------------------------

@newsletter_bp.route("/admin/newsletter", methods=["GET"])
def newsletter_status():
    """How many people a send would reach right now."""
    _, error = _require_admin()
    if error:
        return error
    return jsonify({"subscriber_count": len(subscribers())}), 200


@newsletter_bp.route("/admin/newsletter/preview", methods=["POST"])
def preview_newsletter():
    """The email body exactly as subscribers will get it (minus their
    personal unsubscribe link)."""
    _, error = _require_admin()
    if error:
        return error
    subject, body, error = _read_newsletter()
    if error:
        return error
    return jsonify({"subject": subject, "html": newsletter_html(body, "#unsubscribe")}), 200


@newsletter_bp.route("/admin/newsletter/test", methods=["POST"])
def send_test_newsletter():
    """Send the newsletter only to the admin who's writing it."""
    admin, error = _require_admin()
    if error:
        return error
    subject, body, error = _read_newsletter()
    if error:
        return error
    try:
        send_newsletter_batch(f"[Test] {subject}", body, [(admin.email, unsubscribe_token(admin))])
    except requests.RequestException as exc:
        current_app.logger.error("Newsletter test send failed: %s", exc)
        return jsonify({"error": "The test email couldn't be sent. Try again in a moment.", "code": "newsletter_send_failed"}), 502
    return jsonify({"sent_to": admin.email}), 200


@newsletter_bp.route("/admin/newsletter/send", methods=["POST"])
def send_newsletter():
    """
    Send to every subscriber. `expected_count` must match the current
    subscriber count -- the number the admin confirmed on the page -- so
    a send never reaches a different audience than the one confirmed.
    """
    admin, error = _require_admin()
    if error:
        return error
    subject, body, error = _read_newsletter()
    if error:
        return error

    recipients = subscribers()
    expected = (request.get_json(silent=True) or {}).get("expected_count")
    if expected != len(recipients):
        return jsonify({
            "error": "The number of subscribers changed. Check the new number and confirm again.",
            "code": "subscriber_count_changed",
            "subscriber_count": len(recipients),
        }), 409
    if not recipients:
        return jsonify({"error": "Nobody has turned on product updates yet.", "code": "no_subscribers"}), 400

    result, error = _store_and_send(subject, body, recipients, admin)
    if error:
        return error
    current_app.logger.info("Newsletter %r sent to %d subscriber(s) by %s", subject, result["sent"], admin.username)
    return jsonify(result), 200


@newsletter_bp.route("/admin/newsletter/weekly-draft", methods=["GET"])
def get_weekly_draft():
    """This week's drafted update waiting to go out at noon, or null."""
    _, error = _require_admin()
    if error:
        return error
    draft = WeeklyNewsletterDraft.query.first()
    return jsonify({"draft": draft.to_dict() if draft else None}), 200


@newsletter_bp.route("/admin/newsletter/weekly-draft", methods=["PUT"])
def update_weekly_draft():
    """Change the waiting update: JSON body {subject, body}."""
    _, error = _require_admin()
    if error:
        return error
    draft = WeeklyNewsletterDraft.query.first()
    if not draft:
        return jsonify({"error": "There's no update waiting to go out.", "code": "no_weekly_draft"}), 404
    subject, body, error = _read_newsletter()
    if error:
        return error
    draft.subject, draft.body = subject, body
    draft.updated_at = datetime.now(timezone.utc).replace(tzinfo=None)
    db.session.commit()
    return jsonify({"draft": draft.to_dict()}), 200


@newsletter_bp.route("/admin/newsletter/weekly-draft", methods=["DELETE"])
def cancel_weekly_draft():
    """Stop the waiting update: nothing goes out this week."""
    admin, error = _require_admin()
    if error:
        return error
    deleted = WeeklyNewsletterDraft.query.delete()
    db.session.commit()
    if deleted:
        current_app.logger.info("This week's update was stopped by %s", admin.username)
    return jsonify({"cancelled": bool(deleted)}), 200


def _store_and_send(subject: str, body: str, recipients: list[User], sent_by: User | None):
    """Save the issue, email it, then publish it on the Updates page.
    ({sent, update_id}, None) or (None, error_response)."""
    # Stored first (unpublished): if the table is missing or the write
    # fails, nothing has been emailed yet.
    issue = NewsletterIssue(subject=subject, body=body, sent_by_id=sent_by.id if sent_by else None)
    db.session.add(issue)
    db.session.commit()

    try:
        sent = send_newsletter_batch(subject, body, [(u.email, unsubscribe_token(u)) for u in recipients])
    except requests.RequestException as exc:
        current_app.logger.error("Newsletter %r (issue %d) failed partway: %s", subject, issue.id, exc)
        return None, (jsonify({
            "error": "Sending stopped partway. Check the server log before sending again, so nobody gets it twice.",
            "code": "newsletter_send_failed",
        }), 502)

    issue.published = True
    issue.recipient_count = sent
    issue.sent_at = datetime.now(timezone.utc).replace(tzinfo=None)
    db.session.commit()
    return {"sent": sent, "update_id": issue.id}, None


# ---- Weekly update (scheduled job) ------------------------------------------
# Called by .github/workflows/weekly-newsletter.yml, not by people: these
# routes need `Authorization: Bearer <NEWSLETTER_CRON_TOKEN>` and are off
# (404) on a deployment that doesn't set that variable.

CRON_TOKEN_ENV = "NEWSLETTER_CRON_TOKEN"


def _require_cron_token():
    expected = os.environ.get(CRON_TOKEN_ENV) or ""
    if not expected:
        return jsonify({"error": "Not found", "code": "not_found"}), 404
    given = request.headers.get("Authorization", "").removeprefix("Bearer ").strip()
    if not hmac.compare_digest(given.encode(), expected.encode()):
        return jsonify({"error": "Unauthorized", "code": "unauthorized"}), 401
    return None


@newsletter_bp.route("/newsletter/weekly/draft", methods=["POST"])
@limiter.limit("10 per hour")
def draft_weekly_newsletter():
    """
    Draft this week's update from the changes that reached production:
    JSON body {changes: [{title, body}]}. Returns {draft: {subject, body}},
    or {draft: null} when nothing in them is worth telling users about.
    Nothing is saved or sent.
    """
    error = _require_cron_token()
    if error:
        return error
    changes = (request.get_json(silent=True) or {}).get("changes")
    if not isinstance(changes, list) or not all(isinstance(c, dict) for c in changes):
        return jsonify({"error": "changes must be a list of {title, body}.", "code": "invalid_changes"}), 400
    try:
        draft = draft_weekly_update(changes)
    except translation.TranslationError as exc:
        current_app.logger.error("Drafting the weekly update failed: %s", exc)
        return jsonify({"error": "The update couldn't be written right now.", "code": "draft_failed"}), 502
    return jsonify({"draft": draft}), 200


REVIEW_EMAIL_ENV = "NEWSLETTER_REVIEW_EMAIL"
# The noon send only takes a draft made that morning.
DRAFT_MAX_AGE = timedelta(hours=12)


def _review_addresses() -> list[str]:
    """Who gets the draft: NEWSLETTER_REVIEW_EMAIL (comma-separated), or
    every admin when it isn't set."""
    configured = [a.strip() for a in (os.environ.get(REVIEW_EMAIL_ENV) or "").split(",") if a.strip()]
    return configured or [u.email for u in User.query.filter_by(is_admin=True).order_by(User.id) if u.email]


@newsletter_bp.route("/newsletter/weekly/review", methods=["POST"])
@limiter.limit("10 per hour")
def review_weekly_newsletter():
    """
    Hold a drafted update until it's sent at noon, and email it for
    review: JSON body {subject, body}. Replaces any earlier waiting draft.
    Returns {review_sent_to}.
    """
    error = _require_cron_token()
    if error:
        return error
    subject, body, error = _read_newsletter()
    if error:
        return error
    WeeklyNewsletterDraft.query.delete()
    db.session.add(WeeklyNewsletterDraft(
        subject=subject, body=body, created_at=datetime.now(timezone.utc).replace(tzinfo=None),
    ))
    db.session.commit()

    sent_to = []
    for address in _review_addresses():
        try:
            send_weekly_draft_for_review(address, subject, body)
            sent_to.append(address)
        except requests.RequestException as exc:
            current_app.logger.error("The weekly draft couldn't be emailed for review: %s", exc)
    if not sent_to:
        # Saved, but nobody saw it: the noon run would send it unreviewed.
        return jsonify({"error": "The draft was saved but couldn't be emailed for review.", "code": "review_send_failed"}), 502
    current_app.logger.info("Weekly draft %r emailed to %d reviewer(s)", subject, len(sent_to))
    return jsonify({"review_sent_to": len(sent_to)}), 200


@newsletter_bp.route("/newsletter/weekly/send", methods=["POST"])
@limiter.limit("10 per hour")
def send_weekly_newsletter():
    """
    Send the update waiting since the morning (as reviewed, and changed
    on the admin page if it was): publish it on the Updates page and
    email every subscriber. With no subscribers it's still published.
    Returns {sent, update_id}, or {sent: 0, update_id: null} when there's
    no waiting update (none this week, or it was stopped).
    """
    error = _require_cron_token()
    if error:
        return error
    draft = WeeklyNewsletterDraft.query.first()
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    if draft and draft.created_at and now - draft.created_at > DRAFT_MAX_AGE:
        # Left over from an earlier Sunday whose send failed: never reviewed
        # for this week, so it doesn't go out now.
        current_app.logger.warning("Dropping a stale weekly draft %r from %s", draft.subject, draft.created_at)
        db.session.delete(draft)
        db.session.commit()
        draft = None
    if not draft:
        current_app.logger.info("No weekly update waiting; nothing sent")
        return jsonify({"sent": 0, "update_id": None}), 200
    subject, body = draft.subject, draft.body
    db.session.delete(draft)
    db.session.commit()
    result, error = _store_and_send(subject, body, subscribers(), None)
    if error:
        return error
    current_app.logger.info("Weekly update %r sent to %d subscriber(s)", subject, result["sent"])
    return jsonify(result), 200


@newsletter_bp.route("/updates", methods=["GET"])
def list_updates():
    """
    The public Updates page: every newsletter that went out, newest first.
    No login needed.
    ---
    tags: [Newsletter]
    responses:
      200:
        description: "{updates: [{id, subject, body, sent_at}]}"
    """
    issues = (
        NewsletterIssue.query.filter_by(published=True)
        .order_by(NewsletterIssue.sent_at.desc(), NewsletterIssue.id.desc())
        .all()
    )
    return jsonify({"updates": [issue.to_public_dict() for issue in issues]}), 200
