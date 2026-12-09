"""The weekly product update: POST /api/newsletter/weekly/draft and /send,
called by .github/workflows/weekly-newsletter.yml with a Bearer token.
The AI call (translation._call_model) and Resend are faked."""

from datetime import datetime, timezone

import pytest

import app.email as email_module
from app import translation
from app.extensions import db
from app.models import NewsletterIssue, User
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

    def fake_call_model(prompt, *, images=None, schema=None):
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
    assert client.post("/api/newsletter/weekly/send", json={"subject": "s", "body": "b"}, headers=AUTH).status_code == 404


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer wrong"}, {"Authorization": TOKEN + "x"}])
def test_the_weekly_routes_need_the_right_token(client, token, headers):
    assert client.post("/api/newsletter/weekly/draft", json=CHANGES, headers=headers).status_code == 401
    assert client.post("/api/newsletter/weekly/send", json={"subject": "s", "body": "b"}, headers=headers).status_code == 401


# --- Drafting -------------------------------------------------------------------

def test_the_draft_has_a_dated_title_and_english_then_hebrew_icon_lines(client, token, monkeypatch):
    prompts = _answer(monkeypatch, {
        "title": "Icons on the Updates page",
        "items_en": [{"icon": "bell", "text": "Updates now show icons."}, {"icon": "unicorn", "text": "Something else."}],
        "items_he": [{"icon": "bell", "text": "בעדכונים יש עכשיו אייקונים."}, {"icon": "unicorn", "text": "משהו אחר."}],
    })

    resp = client.post("/api/newsletter/weekly/draft", json=CHANGES, headers=AUTH)

    assert resp.status_code == 200
    draft = resp.get_json()["draft"]
    assert draft["subject"] == f"{datetime.now(timezone.utc).strftime('%d/%m/%y')} · Icons on the Updates page"
    # unknown icons fall back to a known one, so the page still draws every row
    assert draft["body"] == (
        "[bell] Updates now show icons.\n[note] Something else.\n\n"
        "[bell] בעדכונים יש עכשיו אייקונים.\n[note] משהו אחר."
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
    def failing(prompt, *, images=None, schema=None):
        raise translation.TranslationError("busy")

    monkeypatch.setattr(translation, "_call_model", failing)
    resp = client.post("/api/newsletter/weekly/draft", json=CHANGES, headers=AUTH)
    assert resp.status_code == 502
    assert resp.get_json()["code"] == "draft_failed"


def test_changes_must_be_a_list(client, token):
    resp = client.post("/api/newsletter/weekly/draft", json={"changes": "nope"}, headers=AUTH)
    assert resp.status_code == 400


def test_at_most_six_lines(monkeypatch):
    _answer(monkeypatch, {
        "title": "Lots",
        "items_en": [{"icon": "bell", "text": f"Change {i}."} for i in range(9)],
        "items_he": [],
    })
    draft = weekly.draft_weekly_update(CHANGES["changes"])
    assert draft["body"].count("\n") == weekly.MAX_ITEMS - 1


# --- Sending --------------------------------------------------------------------

def test_send_publishes_the_update_and_emails_subscribers(client, app, token, sent):
    _subscriber(app, "jane")
    _subscriber(app, "sam", subscribed=False)

    resp = client.post("/api/newsletter/weekly/send", json={"subject": "07/12/26 · Icons", "body": "[bell] Hi."}, headers=AUTH)

    assert resp.status_code == 200
    assert resp.get_json()["sent"] == 1
    assert [e["to"][0] for call in sent for e in call] == ["jane@test.com"]
    updates = client.get("/api/updates").get_json()["updates"]
    assert updates[0]["subject"] == "07/12/26 · Icons"


def test_send_with_no_subscribers_still_publishes_the_update(client, token, sent):
    resp = client.post("/api/newsletter/weekly/send", json={"subject": "07/12/26 · Icons", "body": "[bell] Hi."}, headers=AUTH)

    assert resp.status_code == 200
    assert resp.get_json()["sent"] == 0
    assert sent == []
    assert client.get("/api/updates").get_json()["updates"][0]["subject"] == "07/12/26 · Icons"
