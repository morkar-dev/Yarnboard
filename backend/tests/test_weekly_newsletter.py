"""The weekly product update: POST /api/newsletter/weekly/draft, /review
and /send, plus the admin routes that change or stop a waiting update,
called by .github/workflows/weekly-newsletter.yml with a Bearer token.
The AI call (translation._call_model) and Resend are faked."""

from datetime import datetime, timezone

import pytest

import app.email as email_module
from app import translation
from app.extensions import db
from app.models import NewsletterIssue, User, WeeklyNewsletterDraft
from app.newsletter import weekly

TOKEN = "weekly-test-token-0123456789"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
CHANGES = {"changes": [{"title": "Show icon rows in updates", "body": "Adds icons to the Updates page."}]}


@pytest.fixture()
def token(monkeypatch):
    monkeypatch.setenv("NEWSLETTER_CRON_TOKEN", TOKEN)


@pytest.fixture()
def sent(monkeypatch):
    calls = []

    class _FakeResponse:
        def raise_for_status(self):
            pass

    def fake_post(url, headers, json, timeout):
        calls.append(json)
        return _FakeResponse()

    monkeypatch.setenv("RESEND_NEWSLETTER", "test-key")
    monkeypatch.setattr(email_module.requests, "post", fake_post)
    return calls


def _answer(monkeypatch, answer):
    prompts = []

    def fake_call_model(prompt, *, images=None, schema=None, for_visitor=True):
        prompts.append(prompt)
        return answer

    monkeypatch.setattr(translation, "_call_model", fake_call_model)
    return prompts


def _subscriber(app, username, subscribed=True):
    with app.app_context():
        db.session.add(User(
            username=username, email=f"{username}@test.com", password_hash="x", email_verified=True,
            notification_settings={"newsletter": {"email": subscribed}},
        ))
        db.session.commit()


# --- Access -------------------------------------------------------------------

def test_the_weekly_routes_are_off_without_a_token_configured(client, monkeypatch):
    monkeypatch.delenv("NEWSLETTER_CRON_TOKEN", raising=False)
    assert client.post("/api/newsletter/weekly/draft", json=CHANGES, headers=AUTH).status_code == 404
    assert client.post("/api/newsletter/weekly/review", json={"subject": "s", "body": "b"}, headers=AUTH).status_code == 404
    assert client.post("/api/newsletter/weekly/send", json={"subject": "s", "body": "b"}, headers=AUTH).status_code == 404


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer wrong"}, {"Authorization": TOKEN + "x"}])
def test_the_weekly_routes_need_the_right_token(client, token, headers):
    assert client.post("/api/newsletter/weekly/draft", json=CHANGES, headers=headers).status_code == 401
    assert client.post("/api/newsletter/weekly/review", json={"subject": "s", "body": "b"}, headers=headers).status_code == 401
    assert client.post("/api/newsletter/weekly/send", json={"subject": "s", "body": "b"}, headers=headers).status_code == 401


# --- Drafting -------------------------------------------------------------------

def test_the_draft_is_a_letter_with_a_section_per_change_in_english_then_hebrew(client, token, monkeypatch):
    prompts = _answer(monkeypatch, {
        "title": "Icons on the Updates page",
        "items_en": [
            {"icon": "bell", "heading": "Icons in updates.", "text": "Updates now show icons."},
            {"icon": "unicorn", "heading": "", "text": "Something else."},
        ],
        "items_he": [
            {"icon": "bell", "heading": "אייקונים בעדכונים", "text": "בעדכונים יש עכשיו אייקונים."},
            {"icon": "unicorn", "heading": "", "text": "משהו אחר."},
        ],
    })

    resp = client.post("/api/newsletter/weekly/draft", json=CHANGES, headers=AUTH)

    assert resp.status_code == 200
    draft = resp.get_json()["draft"]
    assert draft["subject"] == "What's new on Yarnboard: Icons on the Updates page 🧶"
    # unknown icons fall back to a known one, so every section gets its icon;
    # a heading's full stop is dropped; no heading leaves a one-line section
    assert draft["body"] == (
        "Hi lovely crafters,\n\nHere's what's new on Yarnboard this week:\n\n"
        "[bell] Icons in updates\nUpdates now show icons.\n\n"
        "[note] Something else.\n\n"
        "Is there something you'd like to see on the site? I'd love to hear from you, just write to me 💛\n\n"
        "היי סורגות יקרות,\n\nהנה מה שנוסף ל-Yarnboard השבוע:\n\n"
        "[bell] אייקונים בעדכונים\nבעדכונים יש עכשיו אייקונים.\n\n"
        "[note] משהו אחר.\n\n"
        "יש משהו שהייתן רוצות לראות באתר? אשמח לשמוע, פשוט תכתבו לי 💛\n\n"
        "מור / Mor\nyarnboard.net"
    )
    assert "Show icon rows in updates" in prompts[0]
    assert NewsletterIssue.query.count() == 0  # drafting saves nothing


def test_nothing_users_would_notice_means_no_draft(client, token, monkeypatch):
    _answer(monkeypatch, {"title": "", "items_en": [], "items_he": []})
    assert client.post("/api/newsletter/weekly/draft", json=CHANGES, headers=AUTH).get_json() == {"draft": None}


def test_no_changes_means_no_draft_and_no_ai_call(client, token, monkeypatch):
    prompts = _answer(monkeypatch, {})
    assert client.post("/api/newsletter/weekly/draft", json={"changes": []}, headers=AUTH).get_json() == {"draft": None}
    assert prompts == []


def test_an_ai_failure_is_a_clean_502(client, token, monkeypatch):
    def failing(prompt, *, images=None, schema=None, for_visitor=True):
        raise translation.TranslationError("busy")

    monkeypatch.setattr(translation, "_call_model", failing)
    resp = client.post("/api/newsletter/weekly/draft", json=CHANGES, headers=AUTH)
    assert resp.status_code == 502
    assert resp.get_json()["code"] == "draft_failed"


def test_changes_must_be_a_list(client, token):
    resp = client.post("/api/newsletter/weekly/draft", json={"changes": "nope"}, headers=AUTH)
    assert resp.status_code == 400


def test_changes_marked_internal_get_no_section_whether_numbered_as_numbers_or_text(monkeypatch):
    _answer(monkeypatch, {
        "internal": [2, "3."],
        "title": "Charts",
        "items_en": [
            {"change": 1, "icon": "grid", "heading": "Mark charts", "text": "Tap to mark."},
            {"change": 2, "icon": "bell", "heading": "Review email", "text": "Admins get a draft."},
            {"change": "3", "icon": "wrench", "heading": "CI", "text": "Faster tests."},
        ],
        "items_he": [],
    })
    body = weekly.draft_weekly_update(CHANGES["changes"])["body"]
    assert "Mark charts" in body
    assert "Review email" not in body and "CI" not in body


def test_at_most_six_sections(monkeypatch):
    _answer(monkeypatch, {
        "title": "Lots",
        "items_en": [{"icon": "bell", "heading": f"Change {i}", "text": "Better."} for i in range(9)],
        "items_he": [],
    })
    draft = weekly.draft_weekly_update(CHANGES["changes"])
    assert draft["body"].count("[bell] Change") == weekly.MAX_ITEMS
    assert "Change 6" not in draft["body"]
    assert "היי" not in draft["body"]  # no Hebrew items, no Hebrew letter


# --- Review, then send -----------------------------------------------------------

DRAFT = {"subject": "07/12/26 · Icons", "body": "[bell] Hi."}


def _emails(calls):
    """Every email handed to Resend: single sends are a dict, batches a list."""
    return [e for call in calls for e in (call if isinstance(call, list) else [call])]


def _admin(app, client=None, username="boss"):
    with app.app_context():
        user = User(username=username, email=f"{username}@test.com", password_hash="x",
                    email_verified=True, is_admin=True)
        db.session.add(user)
        db.session.commit()
        user_id = user.id
    if client is not None:
        with client.session_transaction() as session:
            session["user_id"] = user_id
    return user_id


def test_review_holds_the_draft_and_emails_it_marked_draft(client, app, token, sent, monkeypatch):
    monkeypatch.setenv("NEWSLETTER_REVIEW_EMAIL", "reviewer@test.com")
    _subscriber(app, "jane")

    resp = client.post("/api/newsletter/weekly/review", json=DRAFT, headers=AUTH)

    assert resp.status_code == 200
    assert resp.get_json() == {"review_sent_to": 1}
    [email] = _emails(sent)
    assert email["to"] == ["reviewer@test.com"]  # not the subscribers
    assert email["subject"] == "[Draft] 07/12/26 · Icons"
    assert "12:00" in email["html"] and "/admin/newsletter" in email["html"]
    with app.app_context():
        assert WeeklyNewsletterDraft.query.one().subject == DRAFT["subject"]
        assert NewsletterIssue.query.count() == 0  # nothing published yet
    assert client.get("/api/updates").get_json()["updates"] == []


def test_review_goes_to_the_admins_when_no_reviewer_is_set(client, app, token, sent, monkeypatch):
    monkeypatch.delenv("NEWSLETTER_REVIEW_EMAIL", raising=False)
    _admin(app)

    client.post("/api/newsletter/weekly/review", json=DRAFT, headers=AUTH)

    assert [e["to"][0] for e in _emails(sent)] == ["boss@test.com"]


def test_a_new_draft_replaces_the_waiting_one(client, app, token, sent, monkeypatch):
    monkeypatch.setenv("NEWSLETTER_REVIEW_EMAIL", "reviewer@test.com")
    client.post("/api/newsletter/weekly/review", json=DRAFT, headers=AUTH)
    client.post("/api/newsletter/weekly/review", json={"subject": "Second", "body": "Two."}, headers=AUTH)

    with app.app_context():
        assert [d.subject for d in WeeklyNewsletterDraft.query.all()] == ["Second"]


def test_review_that_cant_be_emailed_is_a_502(client, app, token, monkeypatch):
    monkeypatch.setenv("NEWSLETTER_REVIEW_EMAIL", "reviewer@test.com")
    monkeypatch.setenv("RESEND_NEWSLETTER", "test-key")

    def failing_post(*args, **kwargs):
        raise email_module.requests.ConnectionError("down")

    monkeypatch.setattr(email_module.requests, "post", failing_post)

    resp = client.post("/api/newsletter/weekly/review", json=DRAFT, headers=AUTH)

    assert resp.status_code == 502
    assert resp.get_json()["code"] == "review_send_failed"


def test_send_publishes_the_waiting_update_and_emails_subscribers(client, app, token, sent, monkeypatch):
    monkeypatch.setenv("NEWSLETTER_REVIEW_EMAIL", "reviewer@test.com")
    _subscriber(app, "jane")
    _subscriber(app, "sam", subscribed=False)
    client.post("/api/newsletter/weekly/review", json=DRAFT, headers=AUTH)
    sent.clear()

    resp = client.post("/api/newsletter/weekly/send", headers=AUTH)

    assert resp.status_code == 200
    assert resp.get_json()["sent"] == 1
    assert [e["to"][0] for e in _emails(sent)] == ["jane@test.com"]
    assert client.get("/api/updates").get_json()["updates"][0]["subject"] == DRAFT["subject"]
    with app.app_context():
        assert WeeklyNewsletterDraft.query.count() == 0  # sent once, not again next week


def test_send_with_no_subscribers_still_publishes_the_update(client, token, sent, monkeypatch):
    monkeypatch.setenv("NEWSLETTER_REVIEW_EMAIL", "reviewer@test.com")
    client.post("/api/newsletter/weekly/review", json=DRAFT, headers=AUTH)
    sent.clear()

    resp = client.post("/api/newsletter/weekly/send", headers=AUTH)

    assert resp.status_code == 200
    assert resp.get_json()["sent"] == 0
    assert sent == []
    assert client.get("/api/updates").get_json()["updates"][0]["subject"] == DRAFT["subject"]


def test_send_with_nothing_waiting_sends_nothing(client, app, token, sent):
    _subscriber(app, "jane")

    resp = client.post("/api/newsletter/weekly/send", headers=AUTH)

    assert resp.get_json() == {"sent": 0, "update_id": None}
    assert sent == []
    assert client.get("/api/updates").get_json()["updates"] == []


def test_a_draft_left_from_an_earlier_week_is_not_sent(client, app, token, sent):
    _subscriber(app, "jane")
    with app.app_context():
        db.session.add(WeeklyNewsletterDraft(subject="Old", body="Old.", created_at=datetime(2026, 1, 4, 7, 0)))
        db.session.commit()

    assert client.post("/api/newsletter/weekly/send", headers=AUTH).get_json()["sent"] == 0
    assert sent == []
    with app.app_context():
        assert WeeklyNewsletterDraft.query.count() == 0


def test_an_admin_sees_changes_and_the_change_is_what_goes_out(client, app, token, sent, monkeypatch):
    monkeypatch.setenv("NEWSLETTER_REVIEW_EMAIL", "reviewer@test.com")
    _subscriber(app, "jane")
    client.post("/api/newsletter/weekly/review", json=DRAFT, headers=AUTH)
    _admin(app, client)

    assert client.get("/api/admin/newsletter/weekly-draft").get_json()["draft"]["subject"] == DRAFT["subject"]
    resp = client.put("/api/admin/newsletter/weekly-draft", json={"subject": "Better title", "body": "[bell] Better."})
    assert resp.status_code == 200
    assert resp.get_json()["draft"]["updated_at"]

    client.post("/api/newsletter/weekly/send", headers=AUTH)
    update = client.get("/api/updates").get_json()["updates"][0]
    assert (update["subject"], update["body"]) == ("Better title", "[bell] Better.")


def test_an_admin_can_stop_the_waiting_update(client, app, token, sent, monkeypatch):
    monkeypatch.setenv("NEWSLETTER_REVIEW_EMAIL", "reviewer@test.com")
    _subscriber(app, "jane")
    client.post("/api/newsletter/weekly/review", json=DRAFT, headers=AUTH)
    _admin(app, client)
    sent.clear()

    assert client.delete("/api/admin/newsletter/weekly-draft").get_json() == {"cancelled": True}
    assert client.get("/api/admin/newsletter/weekly-draft").get_json() == {"draft": None}
    assert client.post("/api/newsletter/weekly/send", headers=AUTH).get_json()["sent"] == 0
    assert sent == []


def test_changing_with_nothing_waiting_is_a_404(client, app):
    _admin(app, client)
    resp = client.put("/api/admin/newsletter/weekly-draft", json=DRAFT)
    assert resp.status_code == 404
    assert resp.get_json()["code"] == "no_weekly_draft"


def test_only_admins_see_or_change_the_waiting_update(client, app):
    with app.app_context():
        user = User(username="jane", email="jane@test.com", password_hash="x", email_verified=True)
        db.session.add(user)
        db.session.commit()
        user_id = user.id
    assert client.get("/api/admin/newsletter/weekly-draft").status_code == 401
    with client.session_transaction() as session:
        session["user_id"] = user_id
    assert client.get("/api/admin/newsletter/weekly-draft").status_code == 403
    assert client.put("/api/admin/newsletter/weekly-draft", json=DRAFT).status_code == 403
    assert client.delete("/api/admin/newsletter/weekly-draft").status_code == 403
