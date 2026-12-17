"""A pattern's translations follow edits to its original
(app/translation_sync.py, used by PATCH /api/patterns/<id>): deletions,
moves, renames, row-type changes (step <-> heading <-> note), edits and
additions -- and a translation correction made in the same save wins."""

import pytest

from app import translation
from app.translation_sync import sync_translation
from tests.test_pattern_translation import _fake_translate, _login, _register, _submit_pattern

OLD = {
    "title": "Hat",
    "materials": "Yarn\nHook",
    "abbreviations": "sc: single crochet",
    "instructions": {
        "Brim": ["Ch 10.", "Row 1: sc across.", "Row 2: sc across."],
        "Top": ["Row 3: dec.", "> Weave in ends."],
    },
}
HE = {
    "title": "כובע",
    "materials": "חוט\nמסרגה",
    "abbreviations": "ח״ע: חצי עמוד",
    "instructions": {
        "Brim": {"heading_he": "שוליים", "steps_he": ["10 ע״ש.", "שורה 1: ח״ע.", "שורה 2: ח״ע."]},
        "Top": {"heading_he": "חלק עליון", "steps_he": ["שורה 3: הורדה.", "> להסתיר קצוות."]},
    },
}


@pytest.fixture
def ai(monkeypatch):
    """Fake translate_lines: records each call, answers "T(<line>)"."""
    calls = []

    def fake(lines, target):
        calls.append((list(lines), target))
        return [f"T({line})" for line in lines]

    monkeypatch.setattr(translation, "translate_lines", fake)
    return calls


def _edit(**changes):
    new = {**OLD, "instructions": {k: list(v) for k, v in OLD["instructions"].items()}}
    new.update(changes)
    return new


def _steps(result, part):
    return result.instructions[part]["steps_he"]


def test_unchanged_original_needs_no_ai(ai):
    result = sync_translation("he", OLD, _edit(), HE)
    assert ai == []
    assert result.instructions == HE["instructions"]
    assert result.machine_lines is False


def test_deleted_step_drops_its_translation(ai):
    new = _edit(instructions={"Brim": ["Ch 10.", "Row 2: sc across."], "Top": OLD["instructions"]["Top"]})
    result = sync_translation("he", OLD, new, HE)
    assert _steps(result, "Brim") == ["10 ע״ש.", "שורה 2: ח״ע."]
    assert ai == []


def test_deleted_part_drops_its_translation(ai):
    new = _edit(instructions={"Top": OLD["instructions"]["Top"]})
    result = sync_translation("he", OLD, new, HE)
    assert list(result.instructions) == ["Top"]
    assert ai == []


def test_step_turned_into_heading_or_note_keeps_its_translation_with_the_new_marker(ai):
    new = _edit(instructions={
        "Brim": ["## Ch 10.", "> Row 1: sc across.", "Row 2: sc across."],
        "Top": ["Row 3: dec.", "Weave in ends."],  # note -> plain step
    })
    result = sync_translation("he", OLD, new, HE)
    assert _steps(result, "Brim") == ["## 10 ע״ש.", "> שורה 1: ח״ע.", "שורה 2: ח״ע."]
    assert _steps(result, "Top") == ["שורה 3: הורדה.", "להסתיר קצוות."]
    assert ai == []
    assert result.machine_lines is False


def test_edited_and_new_steps_are_translated_in_one_call(ai):
    new = _edit(instructions={
        "Brim": ["Ch 12.", "Row 1: sc across.", "Row 2: sc across.", "## Row 2b: inc."],
        "Top": OLD["instructions"]["Top"],
    })
    result = sync_translation("he", OLD, new, HE)
    assert ai == [(["Ch 12.", "Row 2b: inc."], "he")]
    # The marker comes from the original line, not the AI.
    assert _steps(result, "Brim") == ["T(Ch 12.)", "שורה 1: ח״ע.", "שורה 2: ח״ע.", "## T(Row 2b: inc.)"]
    assert result.machine_lines is True


def test_moved_steps_and_parts_keep_their_translations(ai):
    new = _edit(instructions={
        "Top": ["> Weave in ends.", "Row 3: dec."],
        "Brim": ["Row 2: sc across.", "Ch 10.", "Row 1: sc across."],
    })
    result = sync_translation("he", OLD, new, HE)
    assert list(result.instructions) == ["Top", "Brim"]
    assert _steps(result, "Top") == ["> להסתיר קצוות.", "שורה 3: הורדה."]
    assert sorted(_steps(result, "Brim")) == sorted(HE["instructions"]["Brim"]["steps_he"])
    assert set(_steps(result, "Brim")) == set(HE["instructions"]["Brim"]["steps_he"])


def test_renamed_part_keeps_its_steps_and_translates_its_heading(ai):
    new = _edit(instructions={"Edge": OLD["instructions"]["Brim"], "Top": OLD["instructions"]["Top"]})
    result = sync_translation("he", OLD, new, HE)
    assert _steps(result, "Edge") == HE["instructions"]["Brim"]["steps_he"]
    assert result.instructions["Edge"]["heading_he"] == "T(Edge)"
    assert ai == [(["Edge"], "he")]


def test_new_part_is_translated(ai):
    new = _edit(instructions={**OLD["instructions"], "Ears": ["Row 1: 6 sc.", "## Finish"]})
    result = sync_translation("he", OLD, new, HE)
    assert result.instructions["Ears"] == {"heading_he": "T(Ears)", "steps_he": ["T(Row 1: 6 sc.)", "## T(Finish)"]}


def test_materials_and_title_follow_the_original(ai):
    new = _edit(title="Warm Hat", materials="Hook\nStitch marker")
    result = sync_translation("he", OLD, new, HE)
    assert result.title == "T(Warm Hat)"
    assert result.materials == "מסרגה\nT(Stitch marker)"
    assert result.abbreviations == HE["abbreviations"]


def test_when_the_ai_fails_edited_lines_keep_their_old_translation(monkeypatch):
    def broken(lines, target):
        raise translation.TranslationError("busy")

    monkeypatch.setattr(translation, "translate_lines", broken)
    new = _edit(instructions={"Brim": ["Ch 12.", "Row 1: sc across.", "Row 2: sc across.", "Row 2b: inc."], "Top": OLD["instructions"]["Top"]})
    result = sync_translation("he", OLD, new, HE)
    # Edited line: old translation. New line: the original's text.
    assert _steps(result, "Brim") == ["10 ע״ש.", "שורה 1: ח״ע.", "שורה 2: ח״ע.", "Row 2b: inc."]
    assert result.failed is True
    assert result.machine_lines is True


def test_a_translation_line_the_editor_rewrote_wins_over_re_translating(ai):
    edited = {**HE, "instructions": {**HE["instructions"], "Brim": {
        "heading_he": "שוליים", "steps_he": ["12 ע״ש (תוקן).", "שורה 1: ח״ע.", "שורה 2: ח״ע."],
    }}}
    new = _edit(instructions={"Brim": ["Ch 12.", "Row 1: sc across."], "Top": OLD["instructions"]["Top"]})
    result = sync_translation("he", OLD, new, HE, edited=edited)
    assert _steps(result, "Brim") == ["12 ע״ש (תוקן).", "שורה 1: ח״ע."]
    assert ai == []


# --- through PATCH /api/patterns/<id> ------------------------------------

INSTRUCTIONS = {"Part 1": ["Cast on 10.", "Knit 1 row."], "Part 2": ["Knit 5 rows.", "Bind off."]}


def _translated_pattern(client, monkeypatch):
    monkeypatch.setattr(translation, "translate_pattern_to_hebrew", _fake_translate)
    _login(client, _register(client, "owner"))
    pattern = _submit_pattern(client, INSTRUCTIONS)
    assert client.post(f"/api/patterns/{pattern['id']}/translate").status_code == 200
    return pattern


def test_editing_the_original_alone_updates_the_stored_translation(client, monkeypatch, ai):
    pattern = _translated_pattern(client, monkeypatch)
    resp = client.patch(f"/api/patterns/{pattern['id']}", json={
        "title": "Test Pattern",
        "materials": "Yarn",
        "abbreviations": "k: knit",
        "instructions": {"Part 1": ["## Cast on 10.", "Knit 2 rows."], "Part 2": ["Bind off."]},
    })
    assert resp.status_code == 200, resp.get_json()
    he = resp.get_json()["pattern"]["translations"]["he"]
    assert he["instructions"]["Part 1"]["steps_he"] == ["## HE:Cast on 10.", "T(Knit 2 rows.)"]
    assert he["instructions"]["Part 2"]["steps_he"] == ["HE:Bind off."]
    assert he["reviewed"] is False


def test_edit_page_save_with_restructured_original_no_longer_fails(client, monkeypatch, ai):
    """The edit page sends the translation as loaded (old shape), with a
    correction; the original drops a step in the same save."""
    pattern = _translated_pattern(client, monkeypatch)
    he = client.get(f"/api/patterns/{pattern['id']}").get_json()["translations"]["he"]
    he_instructions = he["instructions"]
    he_instructions["Part 2"]["steps_he"][1] = "סגירה (תוקן)"
    resp = client.patch(f"/api/patterns/{pattern['id']}", json={
        "title": "Test Pattern",
        "materials": "Yarn",
        "abbreviations": "k: knit",
        "instructions": {"Part 1": ["Cast on 10."], "Part 2": ["Knit 5 rows.", "Bind off."]},
        "title_he": he["title"],
        "materials_he": he["materials"],
        "abbreviations_he": he["abbreviations"],
        "instructions_he": he_instructions,
    })
    assert resp.status_code == 200, resp.get_json()
    saved = resp.get_json()["pattern"]["translations"]["he"]
    assert saved["instructions"]["Part 1"]["steps_he"] == ["HE:Cast on 10."]
    assert saved["instructions"]["Part 2"]["steps_he"] == ["HE:Knit 5 rows.", "סגירה (תוקן)"]
    assert saved["reviewed"] is True
    assert ai == []


def test_both_translations_follow_the_original(client, monkeypatch, ai):
    pattern = _translated_pattern(client, monkeypatch)

    def fake_en(title, materials, abbreviations, instructions):
        return (f"EN:{title}", f"EN:{materials}", f"EN:{abbreviations}", {
            part: {"heading_en": f"EN:{part}", "steps_en": [f"EN:{s}" for s in steps]}
            for part, steps in instructions.items()
        })

    monkeypatch.setattr(translation, "translate_pattern_to_english", fake_en)
    assert client.post(f"/api/patterns/{pattern['id']}/translate-to-english").status_code == 200

    resp = client.patch(f"/api/patterns/{pattern['id']}", json={
        "title": "Test Pattern",
        "materials": "Yarn",
        "abbreviations": "k: knit",
        "instructions": {"Part 2": ["> Bind off."]},
    })
    assert resp.status_code == 200, resp.get_json()
    translations = resp.get_json()["pattern"]["translations"]
    assert translations["he"]["instructions"] == {"Part 2": {"heading_he": "HE:Part 2", "steps_he": ["> HE:Bind off."]}}
    assert translations["en"]["instructions"] == {"Part 2": {"heading_en": "EN:Part 2", "steps_en": ["> EN:Bind off."]}}
