"""
Gemini is never sent content from the EEA, UK or Switzerland, or from a
country we can't be sure of (app/ai_region.py). The privacy policy promises
this. requests.post is faked: no test talks to a real provider.
"""

import io

import pytest
from PIL import Image

from app import translation
from app.extensions import db, visitor_country
from app.models import User
from tests.test_ai_providers import GEMINI_KEY, GROQ_KEY, FakeResponse, Recorder, gemini_answer, groq_answer

SECRET = "worker-secret"
ANSWER = {"text": "Hat\n1. Cast on."}


@pytest.fixture(autouse=True)
def setup(app, monkeypatch):
    app.config["PROXY_SHARED_SECRET"] = SECRET
    monkeypatch.setenv("GROQ_API_KEY", GROQ_KEY)
    monkeypatch.setenv("GEMINI_API_KEY", GEMINI_KEY)
    monkeypatch.setattr(translation, "RETRY_BACKOFF_SECONDS", 0)


def headers(country, secret=SECRET):
    sent = {"X-Yarnboard-Client-Country": country, "X-Yarnboard-Proxy-Secret": secret}
    return {name: value for name, value in sent.items() if value is not None}


def fake_ai(monkeypatch, *responses):
    recorder = Recorder(*responses)
    monkeypatch.setattr(translation.requests, "post", recorder)
    return recorder


def call(app, sent, **kwargs):
    with app.test_request_context(headers=sent):
        return translation._call_model("x", schema={"type": "OBJECT", "properties": {}}, **kwargs)


@pytest.mark.parametrize("country", ["DE", "FR", "IE", "NO", "IS", "LI", "GB", "CH", "RE", "de"])
def test_restricted_countries_never_reach_gemini(app, monkeypatch, country):
    ai = fake_ai(monkeypatch, FakeResponse(413))
    with pytest.raises(translation.TranslationError):
        call(app, headers(country))
    assert ai.providers() == ["groq"]


@pytest.mark.parametrize(
    "sent",
    [
        {},
        headers("XX"),  # Cloudflare doesn't know
        headers("T1"),  # Tor
        headers("nonsense"),
        headers(None),
        headers("IL", secret=None),  # sent straight to Render
        headers("IL", secret="wrong"),
    ],
)
def test_unknown_or_unproven_country_never_reaches_gemini(app, monkeypatch, sent):
    ai = fake_ai(monkeypatch, FakeResponse(413))
    with pytest.raises(translation.TranslationError):
        call(app, sent)
    assert ai.providers() == ["groq"]


@pytest.mark.parametrize("country", ["IL", "US"])
def test_other_countries_fall_back_to_gemini(app, monkeypatch, country):
    ai = fake_ai(monkeypatch, FakeResponse(413), gemini_answer({"ok": 1}))
    assert call(app, headers(country)) == {"ok": 1}
    assert ai.providers() == ["groq", "gemini"]


def test_setting_turns_the_rule_off(app, monkeypatch):
    monkeypatch.setenv("GEMINI_ALL_COUNTRIES", "true")
    ai = fake_ai(monkeypatch, FakeResponse(413), gemini_answer({"ok": 1}))
    call(app, headers("DE"))
    assert ai.providers() == ["groq", "gemini"]


def test_work_without_user_content_is_not_restricted(app, monkeypatch):
    ai = fake_ai(monkeypatch, FakeResponse(413), gemini_answer({"ok": 1}))
    call(app, {}, for_visitor=False)
    assert ai.providers() == ["groq", "gemini"]


def test_gemini_only_setup_sends_nothing_for_a_restricted_visitor(app, monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY")
    ai = fake_ai(monkeypatch)
    with pytest.raises(translation.TranslationError, match="isn't allowed"):
        call(app, headers("DE"))
    assert ai.calls == []


def test_country_needs_a_configured_secret(app):
    app.config["PROXY_SHARED_SECRET"] = ""
    with app.test_request_context(headers=headers("IL", secret="")):
        assert visitor_country() is None


# --- What the visitor sees ---


@pytest.fixture()
def maker(client):
    details = {"username": "maker", "email": "maker@test.com", "password": "password123"}
    client.post("/api/register", json=details)
    with client.application.app_context():
        User.query.filter_by(email=details["email"]).one().email_verified = True
        db.session.commit()
    client.post("/api/login", json=details)
    return client


def send_photos(client, count, country):
    buffer = io.BytesIO()
    Image.new("RGB", (40, 30)).save(buffer, format="JPEG")
    photos = [(io.BytesIO(buffer.getvalue()), f"{i}.jpg") for i in range(count)]
    return client.post("/api/patterns/preview-photos", data={"photos": photos}, headers=headers(country))


def test_photo_limit_is_groqs_where_only_groq_is_used(maker, monkeypatch):
    ai = fake_ai(monkeypatch, groq_answer(ANSWER), gemini_answer(ANSWER))

    refused = send_photos(maker, 4, "DE")
    assert refused.status_code == 400
    assert (refused.json["code"], refused.json["max_photos"]) == ("too_many_photos_here", 3)
    assert ai.calls == []

    assert send_photos(maker, 3, "DE").status_code == 200
    assert send_photos(maker, 4, "IL").status_code == 200
    assert ai.providers() == ["groq", "gemini"]


def test_too_much_in_photos_says_so(maker, monkeypatch):
    fake_ai(monkeypatch, FakeResponse(413))
    response = send_photos(maker, 1, "DE")
    assert (response.status_code, response.json["code"]) == (422, "photos_too_long")


def test_too_long_pattern_says_so(maker, monkeypatch):
    created = maker.post(
        "/api/patterns/submit",
        json={
            "original_url": "https://example.com/pattern",
            "title": "Hat",
            "materials": "Yarn",
            "abbreviations": "k: knit",
            "instructions": {"Body": ["Knit."]},
        },
    )
    pattern_id = created.json["pattern"]["id"]
    ai = fake_ai(monkeypatch, FakeResponse(413))
    response = maker.post(f"/api/patterns/{pattern_id}/translate", headers=headers("GB"))
    assert (response.status_code, response.json["code"]) == (422, "translation_too_long")
    assert ai.providers() == ["groq"]
