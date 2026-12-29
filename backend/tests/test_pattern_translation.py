"""
Tests for Hebrew pattern translation: POST /<id>/translate and PATCH
/<id>'s optional Hebrew-content editing (backend/app/patterns/routes.py,
backend/app/translation.py). translation.translate_pattern_to_hebrew is
monkeypatched throughout -- it's a real Gemini API call, same boundary
test_stitch_fiddle_routes.py draws around stitchfiddle.fetch_chart.
"""

import json

import pytest

from app import translation
from app.extensions import db
from app.models import Pattern, User

INSTRUCTIONS = {
    "Part 1: Cast On": ["Cast on 10.", "Knit 1 row."],
    "Part 2: Body": ["Knit 5 rows.", "Purl 5 rows.", "Bind off."],
}


def _register(client, username):
    email = f"{username}@test.com"
    resp = client.post(
        "/api/register",
        json={"username": username, "email": email, "password": "password123"},
    )
    assert resp.status_code == 201
    with client.application.app_context():
        user = User.query.filter_by(email=email).first()
        user.email_verified = True
        db.session.commit()
    return email


def _login(client, email):
    resp = client.post("/api/login", json={"email": email, "password": "password123"})
    assert resp.status_code == 200


def _submit_pattern(client, instructions=None):
    resp = client.post(
        "/api/patterns/submit",
        json={
            "original_url": "https://example.com/pattern",
            "title": "Test Pattern",
            "materials": "Yarn",
            "abbreviations": "k: knit",
            "instructions": instructions if instructions is not None else INSTRUCTIONS,
        },
    )
    assert resp.status_code == 201
    return resp.get_json()["pattern"]


def _fake_translate(title, materials, abbreviations, instructions):
    """Deterministic stand-in for translation.translate_pattern_to_hebrew --
    prefixes every string with a marker so tests can assert it actually
    ran, and mirrors the real function's key-preserving contract."""
    instructions_he = {
        part: {"heading_he": f"HE:{part}", "steps_he": [f"HE:{s}" for s in steps]}
        for part, steps in instructions.items()
    }
    return f"HE:{title}", f"HE:{materials}", f"HE:{abbreviations}", instructions_he


def test_translate_populates_hebrew_fields_unreviewed(client, monkeypatch):
    monkeypatch.setattr(translation, "translate_pattern_to_hebrew", _fake_translate)
    _login(client, _register(client, "owner"))
    pattern = _submit_pattern(client)

    resp = client.post(f"/api/patterns/{pattern['id']}/translate")
    assert resp.status_code == 200
    translated = resp.get_json()["pattern"]["translations"]["he"]
    assert translated["title"] == "HE:Test Pattern"
    assert translated["materials"] == "HE:Yarn"
    assert translated["reviewed"] is False
    assert translated["instructions"]["Part 1: Cast On"]["steps_he"] == [
        "HE:Cast on 10.", "HE:Knit 1 row.",
    ]
    # Keys stay the English part names -- never translated -- so checklist
    # progress (keyed the same way) has something to attach to.
    assert set(translated["instructions"].keys()) == set(INSTRUCTIONS.keys())


def test_translate_is_noop_once_a_translation_exists(client, monkeypatch):
    calls = []

    def counting_translate(*args, **kwargs):
        calls.append(1)
        return _fake_translate(*args, **kwargs)

    monkeypatch.setattr(translation, "translate_pattern_to_hebrew", counting_translate)
    _login(client, _register(client, "owner"))
    pattern = _submit_pattern(client)

    client.post(f"/api/patterns/{pattern['id']}/translate")
    resp = client.post(f"/api/patterns/{pattern['id']}/translate")

    assert resp.status_code == 200
    assert len(calls) == 1
    assert "already has a Hebrew translation" in resp.get_json()["message"]


def test_translate_requires_login(client):
    resp = client.post("/api/patterns/1/translate")
    assert resp.status_code == 401


def test_translate_any_logged_in_user_can_trigger_it(client, monkeypatch):
    """Unlike editing, translating isn't gated by _can_edit -- it doesn't
    change the pattern's authoritative English content. It's still gated
    by _can_view though, so the pattern needs to actually be visible to
    "any" user -- published here, for exactly that reason."""
    monkeypatch.setattr(translation, "translate_pattern_to_hebrew", _fake_translate)
    owner_email = _register(client, "owner")
    _login(client, owner_email)
    pattern = _submit_pattern(client)
    client.post(f"/api/patterns/{pattern['id']}/publish")

    other_email = _register(client, "other")
    _login(client, other_email)
    resp = client.post(f"/api/patterns/{pattern['id']}/translate")
    assert resp.status_code == 200
    assert resp.get_json()["pattern"]["translations"]["he"]["title"] == "HE:Test Pattern"


def test_translate_surfaces_translation_error_as_502(client, monkeypatch):
    def failing_translate(*args, **kwargs):
        raise translation.TranslationError("GEMINI_API_KEY is not set")

    monkeypatch.setattr(translation, "translate_pattern_to_hebrew", failing_translate)
    _login(client, _register(client, "owner"))
    pattern = _submit_pattern(client)

    resp = client.post(f"/api/patterns/{pattern['id']}/translate")
    assert resp.status_code == 502
    body = resp.get_json()
    assert body["code"] == "translation_error"
    # Upstream error text stays in the server log, never in the response.
    assert "GEMINI_API_KEY" not in body["error"]


def test_edit_with_matching_instructions_he_marks_reviewed(client):
    _login(client, _register(client, "owner"))
    pattern = _submit_pattern(client)

    instructions_he = {
        part: {"heading_he": f"HE:{part}", "steps_he": [f"HE:{s}" for s in steps]}
        for part, steps in INSTRUCTIONS.items()
    }
    resp = client.patch(
        f"/api/patterns/{pattern['id']}",
        json={
            "title": pattern["title"],
            "materials": pattern["materials"],
            "abbreviations": pattern["abbreviations"],
            "instructions": INSTRUCTIONS,
            "title_he": "HE:Test Pattern",
            "materials_he": "HE:Yarn",
            "abbreviations_he": "HE:k: knit",
            "instructions_he": instructions_he,
        },
    )
    assert resp.status_code == 200
    translated = resp.get_json()["pattern"]["translations"]["he"]
    assert translated["reviewed"] is True
    assert translated["title"] == "HE:Test Pattern"


def test_edit_rejects_instructions_he_with_wrong_part_names(client):
    _login(client, _register(client, "owner"))
    pattern = _submit_pattern(client)

    resp = client.patch(
        f"/api/patterns/{pattern['id']}",
        json={
            "title": pattern["title"],
            "instructions": INSTRUCTIONS,
            "instructions_he": {"Some Other Part": {"heading_he": "x", "steps_he": ["a"]}},
        },
    )
    assert resp.status_code == 400
    assert "part names" in resp.get_json()["error"]


def test_edit_rejects_instructions_he_with_wrong_step_count(client):
    _login(client, _register(client, "owner"))
    pattern = _submit_pattern(client)

    bad_instructions_he = {
        "Part 1: Cast On": {"heading_he": "x", "steps_he": ["only one step"]},
        "Part 2: Body": {"heading_he": "y", "steps_he": ["a", "b", "c"]},
    }
    resp = client.patch(
        f"/api/patterns/{pattern['id']}",
        json={
            "title": pattern["title"],
            "instructions": INSTRUCTIONS,
            "instructions_he": bad_instructions_he,
        },
    )
    assert resp.status_code == 400
    assert "Part 1: Cast On" in resp.get_json()["error"]


def test_editing_translation_does_not_bump_instructions_version_or_notify(client, monkeypatch):
    sent = []
    monkeypatch.setattr(
        "app.patterns.routes.send_pattern_updated_email",
        lambda *a, **k: sent.append(1),
    )
    _login(client, _register(client, "owner"))
    pattern = _submit_pattern(client)

    with client.application.app_context():
        version_before = Pattern.query.get(pattern["id"]).instructions_version

    instructions_he = {
        part: {"heading_he": f"HE:{part}", "steps_he": [f"HE:{s}" for s in steps]}
        for part, steps in INSTRUCTIONS.items()
    }
    client.patch(
        f"/api/patterns/{pattern['id']}",
        json={
            "title": pattern["title"],
            "instructions": INSTRUCTIONS,
            "instructions_he": instructions_he,
        },
    )

    with client.application.app_context():
        version_after = Pattern.query.get(pattern["id"]).instructions_version
    assert version_after == version_before
    assert sent == []


def test_edit_translation_requires_same_permission_as_english_edit(client):
    owner_email = _register(client, "owner")
    _login(client, owner_email)
    pattern = _submit_pattern(client)

    other_email = _register(client, "other")
    _login(client, other_email)

    instructions_he = {
        part: {"heading_he": f"HE:{part}", "steps_he": [f"HE:{s}" for s in steps]}
        for part, steps in INSTRUCTIONS.items()
    }
    resp = client.patch(
        f"/api/patterns/{pattern['id']}",
        json={
            "title": pattern["title"],
            "instructions": INSTRUCTIONS,
            "instructions_he": instructions_he,
        },
    )
    assert resp.status_code == 403


class _FakeGeminiResponse:
    """Stand-in for requests.Response, just enough for
    translate_pattern_to_hebrew's raise_for_status()/json() calls."""

    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        pass

    def json(self):
        return self._payload


def _gemini_payload(instructions, materials=("HE:materials",), abbreviations=("HE:abbrev",)):
    return {
        "candidates": [
            {
                "content": {
                    "parts": [
                        {
                            "text": json.dumps(
                                {
                                    "title": "HE:title",
                                    "materials": list(materials),
                                    "abbreviations": list(abbreviations),
                                    "instructions": [
                                        {"heading": f"HE:{name}", "steps": [f"HE:{s}" for s in steps]}
                                        for name, steps in instructions.items()
                                    ],
                                }
                            )
                        }
                    ]
                }
            }
        ]
    }


def test_glossary_terms_are_included_in_the_prompt_sent_to_gemini(monkeypatch, tmp_path):
    glossary_path = tmp_path / "glossary.json"
    glossary_path.write_text(json.dumps({"dc": "עמוד כפול"}), encoding="utf-8")
    monkeypatch.setattr(translation, "GLOSSARY_PATH", glossary_path)
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")

    captured = {}

    def fake_post(url, headers, json, timeout):
        captured["prompt"] = json["contents"][0]["parts"][0]["text"]
        return _FakeGeminiResponse(_gemini_payload(INSTRUCTIONS))

    monkeypatch.setattr(translation.requests, "post", fake_post)

    translation.translate_pattern_to_hebrew("Title", "Materials", "k: knit", INSTRUCTIONS)

    assert '"dc" -> "עמוד כפול"' in captured["prompt"]


@pytest.mark.parametrize("call", ["pattern", "lines"])
def test_translating_to_english_names_the_stitches_from_the_glossary(monkeypatch, call):
    """Israeli "חצי עמוד" is sc; without being told, models write hdc."""
    prompts = []

    def fake_call_model(prompt, *, images=None, schema=None):
        prompts.append(prompt)
        if schema:
            return {"lines": ["Sc 6."]}
        return {
            "title": "T", "materials": [], "abbreviations": [],
            "instructions": [{"heading": n, "steps": s} for n, s in INSTRUCTIONS.items()],
        }

    monkeypatch.setattr(translation, "_call_model", fake_call_model)
    if call == "pattern":
        translation.translate_pattern_to_english("כותרת", None, None, INSTRUCTIONS)
    else:
        translation.translate_lines(["6 חצאי עמודים."], "en")

    assert r'''"חצי עמוד" / "חצאי עמודים" / "ח\"ע" -> "sc"''' in prompts[0]
    assert '- "עמוד מקוצר" / "עמודים מקוצרים" -> "hdc"' in prompts[0]
    # "שורה" is "row" as often as "rnd", so it's left to the model.
    assert '"שורה"' not in prompts[0]


def test_english_glossary_section_is_empty_without_stitch_names():
    assert translation._build_english_glossary_section({}) == ""
    assert translation._build_english_glossary_section({"rnd": "שורה"}) == ""


def test_missing_glossary_file_produces_no_glossary_section(monkeypatch, tmp_path):
    monkeypatch.setattr(translation, "GLOSSARY_PATH", tmp_path / "does-not-exist.json")
    assert translation._load_glossary() == {}
    assert translation._build_glossary_section({}) == ""


def test_invalid_glossary_file_raises_translation_error(monkeypatch, tmp_path):
    glossary_path = tmp_path / "glossary.json"
    glossary_path.write_text("not valid json", encoding="utf-8")
    monkeypatch.setattr(translation, "GLOSSARY_PATH", glossary_path)

    with pytest.raises(translation.TranslationError):
        translation._load_glossary()


def test_glossary_file_must_be_a_flat_string_to_string_object(monkeypatch, tmp_path):
    glossary_path = tmp_path / "glossary.json"
    glossary_path.write_text(json.dumps({"dc": ["not", "a", "string"]}), encoding="utf-8")
    monkeypatch.setattr(translation, "GLOSSARY_PATH", glossary_path)

    with pytest.raises(translation.TranslationError):
        translation._load_glossary()


def _fake_response_error(status_code):
    """A requests.RequestException carrying a fake `.response.status_code`
    -- same shape as what raise_for_status() actually raises, without a
    real HTTP round trip."""
    return translation.requests.exceptions.RequestException(
        f"{status_code} error", response=type("R", (), {"status_code": status_code})()
    )


def test_translation_retries_on_transient_server_error_then_succeeds(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(translation, "RETRY_BACKOFF_SECONDS", 0)  # don't actually sleep in tests
    calls = {"count": 0}

    def fake_post(url, headers, json, timeout):
        calls["count"] += 1
        if calls["count"] < 3:
            raise _fake_response_error(503)
        return _FakeGeminiResponse(_gemini_payload(INSTRUCTIONS))

    monkeypatch.setattr(translation.requests, "post", fake_post)

    title_he, *_ = translation.translate_pattern_to_hebrew("Title", "Materials", "k: knit", INSTRUCTIONS)

    assert title_he == "HE:title"
    assert calls["count"] == 3  # failed twice, succeeded on the 3rd attempt


def test_translation_gives_up_after_max_retries(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(translation, "RETRY_BACKOFF_SECONDS", 0)
    calls = {"count": 0}

    def fake_post(url, headers, json, timeout):
        calls["count"] += 1
        raise _fake_response_error(503)

    monkeypatch.setattr(translation.requests, "post", fake_post)

    with pytest.raises(translation.TranslationError):
        translation.translate_pattern_to_hebrew("Title", "Materials", "k: knit", INSTRUCTIONS)

    assert calls["count"] == translation.MAX_RETRIES + 1


def test_translation_does_not_retry_a_client_error(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(translation, "RETRY_BACKOFF_SECONDS", 0)
    calls = {"count": 0}

    def fake_post(url, headers, json, timeout):
        calls["count"] += 1
        raise _fake_response_error(400)

    monkeypatch.setattr(translation.requests, "post", fake_post)

    with pytest.raises(translation.TranslationError):
        translation.translate_pattern_to_hebrew("Title", "Materials", "k: knit", INSTRUCTIONS)

    assert calls["count"] == 1  # no retries for a 4xx


class _FakeClock:
    """Stands in for translation._monotonic; fake_post advances it to
    simulate how long each Gemini attempt took."""

    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def test_gemini_attempts_stay_inside_the_total_time_budget(monkeypatch):
    """A Gemini that times out every attempt must not keep the request
    past gunicorn's 90 s worker timeout -- each attempt's timeout is cut
    to what's left, and no attempt starts too close to the deadline."""
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(translation, "RETRY_BACKOFF_SECONDS", 0)
    clock = _FakeClock()
    monkeypatch.setattr(translation, "_monotonic", clock)
    start = clock.now
    timeouts = []

    def fake_post(url, headers, json, timeout):
        timeouts.append(timeout)
        clock.now += timeout  # the whole timeout passes, then it fails
        raise translation.requests.exceptions.ReadTimeout("Read timed out.")

    monkeypatch.setattr(translation.requests, "post", fake_post)

    with pytest.raises(translation.TranslationError):
        translation.translate_pattern_to_hebrew("Title", "Materials", "k: knit", INSTRUCTIONS)

    # The main model's shorter attempt, then the fallback gets the rest --
    # not 4 x 60 s.
    assert timeouts == [
        translation.PRIMARY_ATTEMPT_SECONDS,
        translation.TOTAL_BUDGET_SECONDS - translation.PRIMARY_ATTEMPT_SECONDS,
    ]
    assert clock.now - start <= translation.TOTAL_BUDGET_SECONDS


def test_gemini_does_not_start_an_attempt_with_too_little_time_left(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(translation, "RETRY_BACKOFF_SECONDS", 0)
    clock = _FakeClock()
    monkeypatch.setattr(translation, "_monotonic", clock)
    calls = {"count": 0}

    def fake_post(url, headers, json, timeout):
        calls["count"] += 1
        # A slow 503: uses up all but a few seconds of the budget.
        clock.now += translation.TOTAL_BUDGET_SECONDS - translation.MIN_ATTEMPT_SECONDS + 1
        raise _fake_response_error(503)

    monkeypatch.setattr(translation.requests, "post", fake_post)

    with pytest.raises(translation.TranslationError):
        translation.translate_pattern_to_hebrew("Title", "Materials", "k: knit", INSTRUCTIONS)

    assert calls["count"] == 1


def _model_of(url):
    """The model name in a generateContent URL."""
    return url.split("/models/")[1].split(":")[0]


@pytest.fixture()
def default_models(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    monkeypatch.delenv("GEMINI_FALLBACK_MODEL", raising=False)
    monkeypatch.setattr(translation, "RETRY_BACKOFF_SECONDS", 0)


@pytest.mark.parametrize("failure", ["503", "429", "timeout"])
def test_busy_main_model_falls_back_to_the_lighter_model(monkeypatch, default_models, failure):
    models = []

    def fake_post(url, headers, json, timeout):
        models.append(_model_of(url))
        if len(models) == 1:
            if failure == "timeout":
                raise translation.requests.exceptions.ReadTimeout("Read timed out.")
            raise _fake_response_error(int(failure))
        return _FakeGeminiResponse(_gemini_payload(INSTRUCTIONS))

    monkeypatch.setattr(translation.requests, "post", fake_post)

    title_he, *_ = translation.translate_pattern_to_hebrew("Title", "Materials", "k: knit", INSTRUCTIONS)

    assert title_he == "HE:title"
    assert models == [translation.GEMINI_MODEL, translation.GEMINI_FALLBACK_MODEL]


def test_bad_request_does_not_fall_back(monkeypatch, default_models):
    models = []

    def fake_post(url, headers, json, timeout):
        models.append(_model_of(url))
        raise _fake_response_error(400)

    monkeypatch.setattr(translation.requests, "post", fake_post)

    with pytest.raises(translation.TranslationError):
        translation.translate_pattern_to_hebrew("Title", "Materials", "k: knit", INSTRUCTIONS)

    assert models == [translation.GEMINI_MODEL]


def test_busy_models_are_tried_alternately(monkeypatch, default_models):
    """Both models 503 on and off, so retries alternate between them."""
    models = []

    def fake_post(url, headers, json, timeout):
        models.append(_model_of(url))
        if len(models) < 4:
            raise _fake_response_error(503)
        return _FakeGeminiResponse(_gemini_payload(INSTRUCTIONS))

    monkeypatch.setattr(translation.requests, "post", fake_post)

    translation.translate_pattern_to_hebrew("Title", "Materials", "k: knit", INSTRUCTIONS)

    main, lite = translation.GEMINI_MODEL, translation.GEMINI_FALLBACK_MODEL
    assert models == [main, lite, main, lite]


def test_busy_models_keep_being_retried_until_the_time_runs_out(monkeypatch, default_models):
    """Fast 503s from both models are retried until the budget ends, not
    after a handful of tries -- and never past it."""
    monkeypatch.setattr(translation, "RETRY_BACKOFF_SECONDS", 2)
    clock = _FakeClock()
    start = clock.now
    monkeypatch.setattr(translation, "_monotonic", clock)
    monkeypatch.setattr(translation.time, "sleep", lambda seconds: setattr(clock, "now", clock.now + seconds))
    calls = {"count": 0}

    def fake_post(url, headers, json, timeout):
        calls["count"] += 1
        clock.now += 1.5  # a quick "high demand" answer
        raise _fake_response_error(503)

    monkeypatch.setattr(translation.requests, "post", fake_post)

    with pytest.raises(translation.TranslationError):
        translation.translate_pattern_to_hebrew("Title", "Materials", "k: knit", INSTRUCTIONS)

    assert calls["count"] > 4  # the old code stopped after 4
    assert clock.now - start <= translation.TOTAL_BUDGET_SECONDS


def test_models_can_be_set_by_environment(monkeypatch, default_models):
    monkeypatch.setenv("GEMINI_MODEL", "main-from-env")
    monkeypatch.setenv("GEMINI_FALLBACK_MODEL", "fallback-from-env")
    models = []

    def fake_post(url, headers, json, timeout):
        models.append(_model_of(url))
        if len(models) == 1:
            raise _fake_response_error(503)
        return _FakeGeminiResponse(_gemini_payload(INSTRUCTIONS))

    monkeypatch.setattr(translation.requests, "post", fake_post)

    translation.translate_pattern_to_hebrew("Title", "Materials", "k: knit", INSTRUCTIONS)

    assert models == ["main-from-env", "fallback-from-env"]


def test_gemini_key_goes_in_a_header_never_the_url(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "AIza-test-key-12345")
    calls = []

    def fake_post(url, headers, json, timeout):
        calls.append((url, headers))
        return _FakeGeminiResponse(_gemini_payload(INSTRUCTIONS))

    monkeypatch.setattr(translation.requests, "post", fake_post)

    translation.translate_pattern_to_hebrew("Title", "Materials", "k: knit", INSTRUCTIONS)

    url, headers = calls[0]
    assert headers == {"x-goog-api-key": "AIza-test-key-12345"}
    assert "AIza-test-key-12345" not in url


MATERIALS = "# Yarn\n- 1 ball DK cotton\n\n> any colour works\n- 4 mm hook"


@pytest.mark.parametrize(
    "translate", [translation.translate_pattern_to_hebrew, translation.translate_pattern_to_english]
)
def test_materials_and_abbreviations_are_translated_line_for_line(monkeypatch, translate):
    """Both directions send materials/abbreviations as lists of lines and
    join the answer back line for line, so the page can pair each
    translated line with the original (MaterialsChecklist)."""
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    sent = {}

    def fake_post(url, headers, json, timeout):
        sent["prompt"] = json["contents"][0]["parts"][0]["text"]
        return _FakeGeminiResponse(_gemini_payload(
            INSTRUCTIONS,
            materials=["# T:Yarn", "- T:1 ball", "> T:any colour", "- T:hook"],
            abbreviations=["T:k: knit", "T:p: purl"],
        ))

    monkeypatch.setattr(translation.requests, "post", fake_post)
    _, materials, abbreviations, _ = translate("Title", MATERIALS, "k: knit\np: purl", INSTRUCTIONS)

    assert '"# Yarn",' in sent["prompt"] and '"- 4 mm hook"' in sent["prompt"]
    assert materials == "# T:Yarn\n- T:1 ball\n> T:any colour\n- T:hook"
    assert abbreviations == "T:k: knit\nT:p: purl"


@pytest.mark.parametrize(
    "translate", [translation.translate_pattern_to_hebrew, translation.translate_pattern_to_english]
)
def test_materials_with_a_different_line_count_fail_the_translation(monkeypatch, translate):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    merged = ["T:Yarn, 1 ball, any colour, hook"]
    monkeypatch.setattr(
        translation.requests, "post",
        lambda url, headers, json, timeout: _FakeGeminiResponse(_gemini_payload(INSTRUCTIONS, materials=merged)),
    )
    with pytest.raises(translation.TranslationError, match="1 lines of materials, expected 4"):
        translate("Title", MATERIALS, "k: knit", INSTRUCTIONS)


def test_empty_materials_stay_empty(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(
        translation.requests, "post",
        lambda url, headers, json, timeout: _FakeGeminiResponse(
            _gemini_payload(INSTRUCTIONS, materials=[], abbreviations=[])
        ),
    )
    _, materials, abbreviations, _ = translation.translate_pattern_to_english("Title", "", None, INSTRUCTIONS)
    assert materials == "" and abbreviations is None
