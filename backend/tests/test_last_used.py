"""`last_used_at` in GET /api/patterns/library, behind the Patterns page's
"Last used" filter: when this viewer last ticked a step or marked a chart
cell. Only their own work on a pattern may move it."""

from datetime import datetime

import pytest

from app.extensions import db
from app.models import Pattern, User, UserChartProgress, UserPatternProgress

OLD = datetime(2026, 1, 1, 10, 0, 0)
NEWER = datetime(2026, 2, 1, 10, 0, 0)


def _user(name):
    user = User(username=name, email=f"{name}@test.com", password_hash="x", email_verified=True)
    db.session.add(user)
    db.session.flush()
    return user.id


@pytest.fixture()
def ids(app):
    """A public checklist-and-chart pattern by `owner`, and a `knitter`."""
    with app.app_context():
        owner, knitter = _user("owner"), _user("knitter")
        pattern = Pattern(
            title="Hat", original_url="https://example.com/hat", instructions={"A": ["one", "two"]},
            uploader_id=owner, is_public=True,
            chart_grid_data=b"\x00\x00", chart_grid_columns=2, chart_grid_rows=1, chart_palette=[],
        )
        db.session.add(pattern)
        db.session.commit()
        return {"owner": owner, "knitter": knitter, "pattern": pattern.id}


def _log_in(client, user_id):
    with client.session_transaction() as session:
        session["user_id"] = user_id


def _last_used(client):
    [item] = client.get("/api/patterns/library").get_json()
    return item["last_used_at"]


def _tick(client, ids, completed=True):
    resp = client.patch(
        f"/api/patterns/{ids['pattern']}/progress", json={"part": "A", "index": 0, "completed": completed}
    )
    assert resp.status_code == 200


def _add_progress(app, ids, steps_at=None, chart_at=None):
    with app.app_context():
        key = {"user_id": ids["knitter"], "pattern_id": ids["pattern"]}
        if steps_at:
            db.session.add(UserPatternProgress(
                **key, completed_steps={"A": [True, False]}, pattern_version=1, updated_at=steps_at,
            ))
        if chart_at:
            db.session.add(UserChartProgress(**key, marked_cells=[0], grid_shape="2x1", updated_at=chart_at))
        db.session.commit()


def test_opening_or_saving_a_pattern_is_not_using_it(client, ids):
    _log_in(client, ids["knitter"])
    client.get(f"/api/patterns/{ids['pattern']}")
    client.post("/api/patterns/saved", json={"pattern_id": ids["pattern"]})

    assert _last_used(client) is None


def test_ticking_a_step_counts_for_that_user_only(client, ids):
    _log_in(client, ids["knitter"])
    _tick(client, ids)
    assert _last_used(client) is not None

    _log_in(client, ids["owner"])
    assert _last_used(client) is None
    client.post("/api/logout")
    assert _last_used(client) is None


def test_marking_a_chart_cell_counts(client, ids):
    _log_in(client, ids["knitter"])
    resp = client.put(f"/api/patterns/{ids['pattern']}/chart-marks", json={"marked_cells": [1]})
    assert resp.status_code == 200
    assert _last_used(client) is not None


@pytest.mark.parametrize("steps_at, chart_at", [(OLD, NEWER), (NEWER, OLD)])
def test_the_later_of_steps_and_chart_wins(client, app, ids, steps_at, chart_at):
    _add_progress(app, ids, steps_at, chart_at)
    _log_in(client, ids["knitter"])

    assert _last_used(client) == NEWER.isoformat()


def test_working_on_it_again_moves_the_time(client, app, ids):
    _add_progress(app, ids, steps_at=OLD)
    _log_in(client, ids["knitter"])
    _tick(client, ids, completed=False)

    assert _last_used(client) > OLD.isoformat()


def test_an_edit_by_the_owner_and_dismissing_its_banner_leave_the_time_alone(client, app, ids):
    _add_progress(app, ids, steps_at=OLD)
    _log_in(client, ids["owner"])
    resp = client.patch(
        f"/api/patterns/{ids['pattern']}", json={"title": "Hat", "instructions": {"A": ["one", "two", "three"]}}
    )
    assert resp.status_code == 200

    _log_in(client, ids["knitter"])
    assert _last_used(client) == OLD.isoformat()

    assert client.post(f"/api/patterns/{ids['pattern']}/acknowledge-update").status_code == 200
    with app.app_context():
        assert UserPatternProgress.query.one().completed_steps == {}  # it did reset
    assert _last_used(client) == OLD.isoformat()
