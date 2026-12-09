"""GET /api/patterns/library: one list of every pattern the viewer can
open -- public ones, their own uploads and patterns shared with them --
with per-viewer `access` and `is_saved`, and search over all of it."""

from tests.test_pattern_visibility import _login, _make_admin, _register, _submit_pattern


def _titles(resp):
    assert resp.status_code == 200
    return [p["title"] for p in resp.get_json()]


def _publish(client, pattern_id):
    assert client.post(f"/api/patterns/{pattern_id}/publish").status_code == 200


def _setup(client):
    """alice: a public and a private pattern, a private one shared with bob,
    and one private she keeps to herself. bob: one private pattern."""
    alice = _register(client, "alice")
    bob = _register(client, "bob")
    _login(client, alice)
    public = _submit_pattern(client, url="https://example.com/a1", title="Alice Public Hat")
    _publish(client, public["id"])
    shared = _submit_pattern(client, url="https://example.com/a2", title="Alice Shared Scarf")
    assert client.post(
        f"/api/patterns/{shared['id']}/shares", json={"username": "bob"}
    ).status_code in (200, 201)
    _submit_pattern(client, url="https://example.com/a3", title="Alice Secret Socks")
    client.post("/api/logout")
    _login(client, bob)
    _submit_pattern(client, url="https://example.com/b1", title="Bob Private Hat")
    return public


def test_guest_sees_only_public_patterns(client):
    _setup(client)
    client.post("/api/logout")

    resp = client.get("/api/patterns/library")
    assert _titles(resp) == ["Alice Public Hat"]
    item = resp.get_json()[0]
    assert item["access"] == "public"
    assert item["is_saved"] is False


def test_logged_in_user_sees_public_own_and_shared(client):
    public = _setup(client)  # still logged in as bob
    client.post("/api/patterns/saved", json={"pattern_id": public["id"]})

    items = {p["title"]: p for p in client.get("/api/patterns/library").get_json()}
    assert set(items) == {"Alice Public Hat", "Alice Shared Scarf", "Bob Private Hat"}
    assert items["Bob Private Hat"]["access"] == "mine"
    assert items["Bob Private Hat"]["is_public"] is False
    assert items["Alice Shared Scarf"]["access"] == "shared"
    assert items["Alice Public Hat"]["access"] == "public"
    assert items["Alice Public Hat"]["is_saved"] is True
    assert items["Bob Private Hat"]["is_saved"] is False


def test_search_covers_private_and_shared_patterns(client):
    _setup(client)  # bob

    assert sorted(_titles(client.get("/api/patterns/library?q=hat"))) == [
        "Alice Public Hat",
        "Bob Private Hat",
    ]
    assert _titles(client.get("/api/patterns/library?q=scarf")) == ["Alice Shared Scarf"]
    # Someone else's private pattern never matches.
    assert _titles(client.get("/api/patterns/library?q=socks")) == []


def test_admin_library_leaves_out_other_users_private_patterns(client, app):
    _setup(client)
    client.post("/api/logout")
    admin = _register(client, "admin")
    _make_admin(app, admin)
    _login(client, admin)

    assert _titles(client.get("/api/patterns/library")) == ["Alice Public Hat"]
