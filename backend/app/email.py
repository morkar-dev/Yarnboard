"""
Outbound email, via Resend's plain HTTP API (https://resend.com/docs/api-reference/emails/send-email).

Uses `requests` directly rather than the `resend` PyPI package -- it's a
single POST with a JSON body and a bearer token, not worth a whole new
dependency for.

Each email category uses its own Resend API key, matching how the
Resend account itself is organized (separate keys per sending purpose,
so each can be revoked/rate-limited/monitored independently):
  - RESEND_ONBOARDING: account-lifecycle emails (send_verification_email).
  - RESEND_NOTIFICATIONS: activity emails about a pattern
    (send_pattern_updated_email, send_pattern_shared_email,
    send_patterns_offered_email).
  - RESEND_NEWSLETTER: product-update newsletters an admin sends to
    opted-in users (send_newsletter_batch; see newsletter/routes.py).
If a given category's key isn't set, sends in that category are logged
instead of actually delivered -- the same graceful-fallback spirit as
DATABASE_URL defaulting to local SQLite when unset, so local dev/testing
never needs real Resend keys.
"""

import html
import os
import re

import requests
from flask import current_app

from .status import recorder

RESEND_API_URL = "https://api.resend.com/emails"
RESEND_BATCH_URL = "https://api.resend.com/emails/batch"
# Resend's batch endpoint takes at most 100 emails per call.
RESEND_BATCH_SIZE = 100
REQUEST_TIMEOUT_SECONDS = 10


def _post(api_key_env_var: str, url: str, **kwargs) -> None:
    """POST to Resend, counting a failure for the admin status page (the
    email category and status code only) before letting it propagate."""
    try:
        response = requests.post(url, timeout=REQUEST_TIMEOUT_SECONDS, **kwargs)
        response.raise_for_status()
    except requests.RequestException as exc:
        recorder.record("email_failed", api_key_env_var.removeprefix("RESEND_").lower(), recorder.failure_reason(exc))
        raise


def _deliver(api_key_env_var: str, to_email: str, subject: str, html_body: str) -> None:
    """
    Shared send-or-log core for every email category below. Looks up
    `api_key_env_var` (e.g. "RESEND_ONBOARDING") at call time (not
    import time) so tests can monkeypatch it per-test. Raises
    requests.RequestException on delivery failure -- every caller here
    treats that as non-fatal (see each public function's docstring for
    why), so this never raises for a *missing* key, only for a failed
    HTTP call once a key is present.
    """
    api_key = os.environ.get(api_key_env_var)
    from_email = os.environ.get("RESEND_FROM_EMAIL", "Yarnboard <notifications@yarnboard.app>")

    if not api_key:
        # current_app.logger (not a bare module logger) so this is
        # actually visible without extra logging config -- Flask attaches
        # a handler to it by default even outside debug mode, whereas a
        # plain `logging.getLogger(__name__).info(...)` here would
        # silently vanish (no handler, default WARNING level).
        current_app.logger.warning(
            "%s not set -- would send email to %s: %s", api_key_env_var, to_email, subject
        )
        return

    _post(
        api_key_env_var,
        RESEND_API_URL,
        headers={"Authorization": f"Bearer {api_key}"},
        json={"from": from_email, "to": [to_email], "subject": subject, "html": html_body},
    )


def send_verification_email(to_email: str, username: str, token: str) -> None:
    """
    Mail the one-time verification link for a just-registered account.
    Raises requests.RequestException on delivery failure -- the caller
    (auth/routes.py's register()/resend_verification()) treats that as
    non-fatal, since a Resend outage shouldn't fail registration outright
    when the user can always ask for the link again.
    """
    app_url = os.environ.get("PUBLIC_APP_URL", "http://localhost:5173")
    verify_url = f"{app_url}/verify-email?token={token}"

    subject = "Verify your Yarnboard email"
    html_body = (
        f"<p>Welcome to Yarnboard, <strong>{html.escape(username)}</strong>!</p>"
        f"<p>Please verify your email address to activate your account.</p>"
        f'<p><a href="{verify_url}">Verify your email</a></p>'
        f"<p>This link expires in 24 hours.</p>"
    )

    _deliver("RESEND_ONBOARDING", to_email, subject, html_body)


def send_pattern_updated_email(to_email: str, pattern) -> None:
    """
    Notify `to_email` that `pattern` (a Pattern model instance) has been
    edited. Raises requests.RequestException on delivery failure -- the
    caller (patterns/routes.py's _notify_progress_users) is responsible for
    catching that per-recipient so one failed send doesn't stop the others
    or affect the edit that triggered it.
    """
    app_url = os.environ.get("PUBLIC_APP_URL", "http://localhost:5173")
    pattern_url = f"{app_url}/pattern/{pattern.id}"

    # pattern.title is attacker-controlled (set by whoever uploaded the
    # pattern, not by `to_email`'s recipient) and gets interpolated into
    # HTML sent to a third party -- escape it (for the HTML body only;
    # `subject` is plain text, not markup, so it's left as-is) so it can't
    # inject markup into the notification, e.g. a fake link disguised as
    # the pattern name.
    subject = f'"{pattern.title}" has been updated'
    html_body = (
        f"<p>A pattern you've been tracking on Yarnboard, "
        f"<strong>{html.escape(pattern.title)}</strong>, has just been edited.</p>"
        f"<p>Since the instructions changed, your saved checklist progress "
        f"on it has been reset.</p>"
        f'<p><a href="{pattern_url}">View the updated pattern</a></p>'
    )

    _deliver("RESEND_NOTIFICATIONS", to_email, subject, html_body)


def send_pattern_shared_email(to_email: str, sharer_username: str, pattern) -> None:
    """
    Notify `to_email` that `sharer_username` gave them access to `pattern`.
    Raises requests.RequestException on delivery failure -- the caller
    (patterns/routes.py's share_pattern) treats that the same way every
    other best-effort notification email here does: log and move on,
    since the share itself already succeeded regardless of the email.
    """
    app_url = os.environ.get("PUBLIC_APP_URL", "http://localhost:5173")
    pattern_url = f"{app_url}/pattern/{pattern.id}"

    # Both sharer_username and pattern.title are attacker-controlled (the
    # sharer picks their own username; pattern.title is set by whoever
    # uploaded it, not necessarily sharer_username) -- escape both before
    # interpolating into HTML sent to a third party, same reasoning as
    # send_pattern_updated_email above. `subject` is plain text, left as-is.
    subject = f'{sharer_username} shared "{pattern.title}" with you'
    html_body = (
        f"<p><strong>{html.escape(sharer_username)}</strong> shared a pattern with you on "
        f"Yarnboard: <strong>{html.escape(pattern.title)}</strong>.</p>"
        f'<p><a href="{pattern_url}">View the pattern</a></p>'
    )

    _deliver("RESEND_NOTIFICATIONS", to_email, subject, html_body)


def send_patterns_offered_email(to_email: str, patterns: list[tuple[int, str]], days: int) -> None:
    """
    Tell `to_email` that `patterns` ((id, title) pairs) lost their owner and
    can be kept for `days` more days. One email however many there are, and
    it doesn't name the person who left. Raises requests.RequestException on
    delivery failure.
    """
    from .offers import offer_link

    app_url = os.environ.get("PUBLIC_APP_URL", "http://localhost:5173")
    # Titles are attacker-controlled, as in the emails above.
    items = "".join(
        f'<li><a href="{app_url}{offer_link(pattern_id)}">{html.escape(title)}</a></li>'
        for pattern_id, title in patterns
    )
    subject = "Patterns you can keep on Yarnboard"
    html_body = (
        "<p>A Yarnboard user deleted their account. You can keep these patterns of theirs:</p>"
        f"<ul>{items}</ul>"
        f"<p>Open each one to keep it. After {days} days, the ones nobody kept are deleted.</p>"
    )

    _deliver("RESEND_NOTIFICATIONS", to_email, subject, html_body)


_URL_RE = re.compile(r"https?://[^\s<>\"']+")


# The icon tags an update's lines may start with ("[camera] Photos work
# again.") and the emoji the email shows for each -- the Updates page draws
# the site's own icon instead (frontend/src/utils/updateBody.tsx's
# UPDATE_ICONS; keep the two lists in step). Unknown tags stay as written.
UPDATE_ICON_EMOJI = {
    "bell": "🔔", "bolt": "⚡", "camera": "📷", "checklist": "✅", "file": "📄",
    "globe": "🌐", "grid": "🧶", "heart": "❤️", "link": "🔗", "lock": "🔒",
    "monitor": "🖥️", "note": "📝", "pencil": "✏️", "phone": "📱", "search": "🔍",
    "share": "📤", "shield": "🛡️", "text": "📋", "wrench": "🔧",
}
_ICON_TAG_RE = re.compile(r"^\[([a-z]+)\]\s+", re.M)


def _icon_tags_to_emoji(body: str) -> str:
    return _ICON_TAG_RE.sub(
        lambda m: f"{UPDATE_ICON_EMOJI[m.group(1)]} " if m.group(1) in UPDATE_ICON_EMOJI else m.group(0),
        body,
    )


def _is_section(paragraph: str) -> bool:
    """A section of the weekly update: an icon-tagged heading line and
    plain text below it ("[grid] Chart marking\nYou can now...")."""
    first, *rest = paragraph.split("\n")
    tagged = _ICON_TAG_RE.match(first)
    return bool(rest and tagged and tagged.group(1) in UPDATE_ICON_EMOJI
                and not any(_ICON_TAG_RE.match(line) for line in rest))


def _html_text(text: str) -> str:
    escaped = html.escape(text)
    return _URL_RE.sub(lambda m: f'<a href="{m.group(0)}">{m.group(0)}</a>', escaped).replace("\n", "<br>")


def render_newsletter_body(body: str) -> str:
    """The admin's plain-text newsletter as safe HTML: everything escaped,
    blank lines start a new paragraph, single line breaks stay, and
    http(s) links become clickable, and icon tags become emoji (see
    UPDATE_ICON_EMOJI); a section's heading line (see _is_section) is
    bold. The same function renders the admin page's preview, so what
    they see is what subscribers get."""
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", body.strip()) if p.strip()]
    rendered = []
    for paragraph in paragraphs:
        if _is_section(paragraph):
            heading, text = _icon_tags_to_emoji(paragraph).split("\n", 1)
            rendered.append(f"<p><strong>{_html_text(heading)}</strong><br>{_html_text(text)}</p>")
        else:
            rendered.append("<p>" + _html_text(_icon_tags_to_emoji(paragraph)) + "</p>")
    return "\n".join(rendered)


def newsletter_html(body: str, unsubscribe_url: str) -> str:
    updates_url = os.environ.get("PUBLIC_APP_URL", "http://localhost:5173") + "/updates"
    return (
        render_newsletter_body(body)
        + '<hr style="border:none;border-top:1px solid #ddd;margin:24px 0">'
        + '<p style="color:#777;font-size:12px">You get this because you turned on '
        + "product update emails in your Yarnboard notification settings. "
        + f'<a href="{html.escape(updates_url)}">All updates</a> · '
        + f'<a href="{html.escape(unsubscribe_url)}">Unsubscribe</a></p>'
    )


def send_weekly_draft_for_review(to_email: str, subject: str, body: str) -> None:
    """
    Email this week's drafted update to the person who reviews it before
    it goes out, marked [Draft], with a link to change or stop it. Uses
    the newsletter key. Raises requests.RequestException on failure.
    """
    admin_url = os.environ.get("PUBLIC_APP_URL", "http://localhost:5173") + "/admin/newsletter"
    note = (
        '<p style="background:#fff3cd;padding:12px;border-radius:6px">'
        "<strong>Draft for review.</strong> This update goes out to every subscriber "
        "today at 12:00 (Israel time) and is posted on the Updates page. "
        f'To change it or stop it, open <a href="{html.escape(admin_url)}">the newsletter page</a> before then.</p>'
    )
    _deliver("RESEND_NEWSLETTER", to_email, f"[Draft] {subject}", note + render_newsletter_body(body))


def newsletter_unsubscribe_urls(token: str) -> tuple[str, str]:
    """(page link for the footer, API link for the List-Unsubscribe
    header). Mail apps' one-click unsubscribe POSTs straight to the
    header link, so it must be the API; a person clicking the footer
    link gets the page, which confirms and calls the same API."""
    app_url = os.environ.get("PUBLIC_APP_URL", "http://localhost:5173")
    return (
        f"{app_url}/unsubscribe?token={token}",
        f"{app_url}/api/newsletter/unsubscribe?token={token}",
    )


def send_newsletter_batch(subject: str, body: str, recipients: list[tuple[str, str]]) -> int:
    """
    Send one newsletter to `recipients`, a list of (email, unsubscribe
    token). Each email carries its own unsubscribe link, in the footer and
    as a List-Unsubscribe header (one-click unsubscribe in mail apps). Sent
    through Resend's batch endpoint, 100 per call. Returns how many were
    handed to Resend (or logged, when RESEND_NEWSLETTER isn't set). Raises
    requests.RequestException if a batch call fails; batches before it
    were already sent.
    """
    api_key = os.environ.get("RESEND_NEWSLETTER")
    from_email = os.environ.get("RESEND_FROM_EMAIL", "Yarnboard <notifications@yarnboard.app>")

    if not api_key:
        current_app.logger.warning(
            "RESEND_NEWSLETTER not set -- would send newsletter %r to %d recipient(s)",
            subject, len(recipients),
        )
        return len(recipients)

    sent = 0
    for start in range(0, len(recipients), RESEND_BATCH_SIZE):
        chunk = recipients[start:start + RESEND_BATCH_SIZE]
        _post(
            "RESEND_NEWSLETTER",
            RESEND_BATCH_URL,
            headers={"Authorization": f"Bearer {api_key}"},
            json=[
                {
                    "from": from_email,
                    "to": [email],
                    "subject": subject,
                    "html": newsletter_html(body, page_url),
                    "headers": {
                        "List-Unsubscribe": f"<{api_url}>",
                        "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
                    },
                }
                for email, (page_url, api_url) in (
                    (email, newsletter_unsubscribe_urls(token)) for email, token in chunk
                )
            ],
        )
        sent += len(chunk)
    return sent
