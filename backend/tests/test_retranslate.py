"""Lines an edit left untranslated are remembered (Pattern.translation_stale)
and POST /api/patterns/<id>/retranslate translates them -- or whole parts
the editor picks -- without touching the rest of the translation."""

import pytest

from app import translation
from app.translation_sync import stale_from_dict, stale_to_dict, sync_translation
from tests.test_pattern_translation import _fake_translate, _login, _register, _submit_pattern
from tests.test_translation_sync import HE, OLD, _edit, _steps

INSTRUCTIONS = {"Part 1": ["Cast on 10.", "Knit 1 row."], "Part 2": ["Knit 5 rows.", "Bind off."]}


def _broken(lines, target):
    raise translation.TranslationError("busy")


@pytest.fixture
def ai(monkeypatch):
    calls = []

    def fake(lines, target):
        calls.append((list(lines), target))
        return [f"T({line})" for line in lines]

    monkeypatch.setattr(translation, "translate_lines", fake)
    return calls


# --- translation_sync: which lines are stale ------------------------------

def test_stale_round_trips_through_its_stored_shape():
    stored = {"title": True, "materials": [1], "instructions": {"Brim": {"heading": True, "steps": [0, 2]}}}
    assert stale_to_dict(stale_from_dict(stored)) == stored
    assert stale_to_dict(set()) is None


def test_a_failed_sync_marks_the_new_and_edited_lines_stale(monkeypatch):
    monkeypatch.setattr(translation, "translate_lines", _broken)
    new = _edit(
        title="Beanie",
        instructions={"Brim": ["Ch 12.", "Row 1: sc across.", "Row 2: sc across."], "Crown": ["Dec."]},
    )
    result = sync_translation("he", OLD, new, HE)
    assert stale_to_dict(result.stale) == {
        "title": True,
        "instructions": {"Brim": {"steps": [0]}, "Crown": {"heading": True, "steps": [0]}},
    }


def test_a_working_sync_leaves_nothing_stale(ai):
    result = sync_translation("he", OLD, _edit(instructions={"Brim": ["Ch 12."], "Top": ["Row 3: dec."]}), HE)
    assert result.stale == set()


def test_stale_lines_move_with_their_line(ai):
    stale = {"instructions": {"Brim": {"steps": [2]}}}
    # A step is added at the top of Brim: the stale step is now the 4th.
    new = _edit(instructions={
        "Brim": ["Foundation.", "Ch 10.", "Row 1: sc across.", "Row 2: sc across."],
        "Top": OLD["instructions"]["Top"],
    })
    result = sync_translation("he", OLD, new, HE, stale=stale)
    assert stale_to_dict(result.stale) == {"instructions": {"Brim": {"steps": [3]}}}


def test_a_stale_line_the_editor_corrects_is_done(ai):
    stale = {"instructions": {"Brim": {"steps": [0]}}}
    edited = {**HE, "instructions": {**HE["instructions"], "Brim": {
        "heading_he": "שוליים", "steps_he": ["10 ע״ש (תוקן).", "שורה 1: ח״ע.", "שורה 2: ח״ע."],
    }}}
    new = _edit(instructions={"Brim": OLD["instructions"]["Brim"][:2], "Top": OLD["instructions"]["Top"]})
    result = sync_translation("he", OLD, new, HE, edited=edited, stale=stale)
    assert result.stale == set()


def test_a_deleted_stale_line_is_gone_from_the_list(ai):
    stale = {"instructions": {"Brim": {"steps": [0]}}}
    new = _edit(instructions={"Brim": OLD["instructions"]["Brim"][1:], "Top": OLD["instructions"]["Top"]})
    assert sync_translation("he", OLD, new, HE, stale=stale).stale == set()


# --- through the API --------------------------------------------------------

def _translated(client, monkeypatch, username="owner"):
    monkeypatch.setattr(translation, "translate_pattern_to_hebrew", _fake_translate)
    _login(client, _register(client, username))
    pattern = _submit_pattern(client, INSTRUCTIONS)
    assert client.post(f"/api/patterns/{pattern['id']}/translate").status_code == 200
    return pattern["id"]


def _save(client, pattern_id, instructions):
    resp = client.patch(f"/api/patterns/{pattern_id}", json={
        "title": "Test Pattern", "materials": "Yarn", "abbreviations": "k: knit", "instructions": instructions,
    })
    assert resp.status_code == 200, resp.get_json()
    return resp.get_json()["pattern"]["translations"]["he"]


def test_a_save_the_ai_couldnt_translate_can_be_retranslated_later(client, monkeypatch):
    pattern_id = _translated(client, monkeypatch)
    monkeypatch.setattr(translation, "translate_lines", _broken)
    he = _save(client, pattern_id, {"Part 1": ["Cast on 12.", "Knit 1 row."], "Part 2": ["Knit 5 rows.", "Bind off."], "Part 3": ["## Finish", "Weave in."]})
    assert he["stale"] == {"instructions": {"Part 1": {"steps": [0]}, "Part 3": {"heading": True, "steps": [0, 1]}}}
    assert he["instructions"]["Part 1"]["steps_he"][0] == "HE:Cast on 10."  # the old translation meanwhile

    calls = []
    monkeypatch.setattr(translation, "translate_lines", lambda lines, target: calls.append(lines) or [f"T({l})" for l in lines])
    resp = client.post(f"/api/patterns/{pattern_id}/retranslate", json={"lang": "he"})

    assert resp.status_code == 200, resp.get_json()
    assert resp.get_json()["translated"] == 4
    assert len(calls) == 1  # one AI call for all of them
    he = resp.get_json()["pattern"]["translations"]["he"]
    assert he["stale"] is None
    assert he["instructions"]["Part 1"]["steps_he"] == ["T(Cast on 12.)", "HE:Knit 1 row."]
    assert he["instructions"]["Part 2"]["steps_he"] == ["HE:Knit 5 rows.", "HE:Bind off."]  # untouched
    assert he["instructions"]["Part 3"] == {"heading_he": "T(Part 3)", "steps_he": ["## T(Finish)", "T(Weave in.)"]}
    assert he["reviewed"] is False


def test_a_whole_part_can_be_retranslated_on_request(client, monkeypatch, ai):
    pattern_id = _translated(client, monkeypatch)
    resp = client.post(f"/api/patterns/{pattern_id}/retranslate", json={"lang": "he", "parts": ["Part 2"], "fields": ["title"]})
    assert resp.status_code == 200, resp.get_json()
    he = resp.get_json()["pattern"]["translations"]["he"]
    assert he["title"] == "T(Test Pattern)"
    assert he["instructions"]["Part 2"] == {"heading_he": "T(Part 2)", "steps_he": ["T(Knit 5 rows.)", "T(Bind off.)"]}
    assert he["instructions"]["Part 1"]["steps_he"] == ["HE:Cast on 10.", "HE:Knit 1 row."]


def test_nothing_to_do_makes_no_ai_call(client, monkeypatch, ai):
    pattern_id = _translated(client, monkeypatch)
    resp = client.post(f"/api/patterns/{pattern_id}/retranslate", json={"lang": "he"})
    assert resp.status_code == 200
    assert resp.get_json()["translated"] == 0
    assert ai == []
    assert resp.get_json()["pattern"]["translations"]["he"]["reviewed"] is False  # unchanged from the draft


def test_an_ai_failure_changes_nothing(client, monkeypatch):
    pattern_id = _translated(client, monkeypatch)
    monkeypatch.setattr(translation, "translate_lines", _broken)
    _save(client, pattern_id, {"Part 1": ["Cast on 12.", "Knit 1 row."], "Part 2": ["Knit 5 rows.", "Bind off."]})
    resp = client.post(f"/api/patterns/{pattern_id}/retranslate", json={"lang": "he"})
    assert resp.status_code == 502
    assert resp.get_json()["code"] == "translation_error"
    he = client.get(f"/api/patterns/{pattern_id}").get_json()["translations"]["he"]
    assert he["stale"] == {"instructions": {"Part 1": {"steps": [0]}}}


def test_correcting_a_stale_line_by_hand_clears_it(client, monkeypatch):
    pattern_id = _translated(client, monkeypatch)
    monkeypatch.setattr(translation, "translate_lines", _broken)
    he = _save(client, pattern_id, {"Part 1": ["Cast on 12.", "Knit 1 row."], "Part 2": ["Knit 5 rows.", "Bind off."]})
    he["instructions"]["Part 1"]["steps_he"][0] = "מעלים 12 עיניים."
    resp = client.patch(f"/api/patterns/{pattern_id}", json={
        "title": "Test Pattern", "materials": "Yarn", "abbreviations": "k: knit",
        "instructions": {"Part 1": ["Cast on 12.", "Knit 1 row."], "Part 2": ["Knit 5 rows.", "Bind off."]},
        "title_he": he["title"], "materials_he": he["materials"], "abbreviations_he": he["abbreviations"],
        "instructions_he": he["instructions"],
    })
    assert resp.status_code == 200, resp.get_json()
    assert resp.get_json()["pattern"]["translations"]["he"]["stale"] is None


@pytest.mark.parametrize("body, code", [
    ({"lang": "fr"}, "invalid_lang"),
    ({"lang": "he", "parts": ["Nope"]}, "invalid_retranslate"),
    ({"lang": "he", "fields": ["photo"]}, "invalid_retranslate"),
    ({"lang": "en"}, "no_translation"),
])
def test_bad_requests_are_400(client, monkeypatch, ai, body, code):
    pattern_id = _translated(client, monkeypatch)
    resp = client.post(f"/api/patterns/{pattern_id}/retranslate", json=body)
    assert resp.status_code == 400
    assert resp.get_json()["code"] == code


def test_only_editors_can_retranslate(client, monkeypatch, ai):
    pattern_id = _translated(client, monkeypatch)
    client.post(f"/api/patterns/{pattern_id}/publish")
    client.post("/api/logout")
    _login(client, _register(client, "reader"))
    assert client.post(f"/api/patterns/{pattern_id}/retranslate", json={"lang": "he"}).status_code == 403
    client.post("/api/logout")
    assert client.post(f"/api/patterns/{pattern_id}/retranslate", json={"lang": "he"}).status_code == 401
