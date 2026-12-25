"""The pattern lists take the same few queries however many patterns they
hold, never load photo bytes, and still show each viewer the right thing."""

from contextlib import contextmanager

import pytest
from sqlalchemy import event

from app.extensions import db
from app.models import Pattern, PatternShare, User, UserChartProgress, UserPatternProgress

PHOTO = b"jpeg bytes"


@contextmanager
def _queries(app):
    seen = []

    def record(conn, cursor, statement, *args):
        seen.append(statement)

    with app.app_context():
        engine = db.engine
    event.listen(engine, "before_cursor_execute", record)
    try:
        yield seen
    finally:
        event.remove(engine, "before_cursor_execute", record)


def _user(name, **extra):
    user = User(username=name, email=f"{name}@test.com", password_hash="x", email_verified=True, **extra)
    db.session.add(user)
    db.session.flush()
    return user


def _add_patterns(viewer_id, count):
    """`count` public patterns, each from its own uploader and shared with,
    saved by and in progress for the viewer; plus one of the viewer's own."""
    viewer = db.session.get(User, viewer_id)
    start = Pattern.query.count()
    for i in range(start, start + count):
        pattern = Pattern(
            title=f"P{i}", original_url=f"https://example.com/{i}", instructions={"A": ["one", "two"]},
            uploader_id=_user(f"maker{i}").id, is_public=True, photo_data=PHOTO, photo_source="uploaded",
            chart_grid_data=b"\x00\x00", chart_grid_columns=2, chart_grid_rows=1, chart_palette=[],
        )
        db.session.add(pattern)
        db.session.flush()
        db.session.add(PatternShare(pattern_id=pattern.id, user_id=viewer_id, can_edit=i % 2 == 0))
        db.session.add(UserPatternProgress(
            user_id=viewer_id, pattern_id=pattern.id, completed_steps={"A": [True, False]},
            pattern_version=pattern.instructions_version or 1,
        ))
        viewer.saved_patterns.append(pattern)
        db.session.add(Pattern(
            title=f"Mine {i}", original_url=f"https://example.com/mine/{i}", instructions={"A": ["one"]},
            uploader_id=viewer_id, is_public=False,
        ))
    db.session.commit()


@pytest.fixture()
def viewer_id(app):
    with app.app_context():
        viewer_id = _user("viewer").id
        db.session.commit()
        _add_patterns(viewer_id, 2)
        return viewer_id


def _log_in(client, user_id):
    with client.session_transaction() as session:
        session["user_id"] = user_id


@pytest.mark.parametrize("logged_in, path", [
    (False, "library"), (False, "community"),
    (True, "library"), (True, "community"), (True, "mine"), (True, "saved"), (True, "shared-with-me"),
])
def test_more_patterns_take_no_more_queries_and_no_photo_bytes(client, app, viewer_id, logged_in, path):
    if logged_in:
        _log_in(client, viewer_id)
    with _queries(app) as few:
        before = client.get(f"/api/patterns/{path}").get_json()
    with app.app_context():
        _add_patterns(viewer_id, 6)
    with _queries(app) as many:
        after = client.get(f"/api/patterns/{path}").get_json()

    assert len(after) > len(before) > 0
    assert len(many) == len(few), "\n".join(many)
    # The only mention of the column is the "is there one?" check.
    assert all("photo_data" not in q.replace("photo_data IS NOT NULL", "").replace("has_photo_data", "") for q in many)
    if not logged_in:
        assert len(many) == 1


def test_a_list_shows_the_same_as_each_patterns_own_page(client, app, viewer_id):
    _log_in(client, viewer_id)
    with app.app_context():
        first = Pattern.query.filter_by(title="P0").one()
        db.session.add(UserChartProgress(
            user_id=viewer_id, pattern_id=first.id, marked_cells=[1], grid_shape=first.chart_grid_shape,
        ))
        db.session.commit()
    items = client.get("/api/patterns/library").get_json()
    for item in items:
        page = client.get(f"/api/patterns/{item['id']}").get_json()
        assert {k: v for k, v in item.items() if k not in ("access", "is_saved", "last_used_at")} == page

    by_title = {item["title"]: item for item in items}
    shared = by_title["P0"]
    assert (shared["can_edit"], shared["can_manage"], shared["access"], shared["is_saved"]) == (True, False, "shared", True)
    assert [s["completed"] for s in shared["instructions"]["A"]] == [True, False]
    assert shared["chart_grid"]["marked_cells"] == [1]
    view_only = next(i for i in items if i["access"] == "shared" and not i["can_edit"])
    assert view_only["uploader"].startswith("maker")
    mine = next(i for i in items if i["access"] == "mine")
    assert (mine["can_edit"], mine["can_manage"], mine["uploader"], mine["has_photo"]) == (True, True, "viewer", False)


def test_an_uploaded_photo_is_still_listed_and_served(client, viewer_id):
    item = next(i for i in client.get("/api/patterns/library").get_json() if i["has_photo"])
    assert item["photo_url"] == f"/api/patterns/{item['id']}/photo"
    assert client.get(item["photo_url"]).data == PHOTO
