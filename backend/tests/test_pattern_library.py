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


def _tagged(client, url, title, **tags):
    resp = client.post(
        "/api/patterns/submit",
        json={"original_url": url, "title": title, "instructions": {"Part 1": ["Row 1."]}, **tags},
    )
    assert resp.status_code == 201, resp.get_json()
    return resp.get_json()["pattern"]


def test_tags_are_saved_on_submit_and_returned(client):
    _login(client, _register(client, "tagger"))
    pattern = _tagged(
        client, "https://example.com/t1", "Bunny",
        difficulty="easy", craft="crochet", category="amigurumi",
    )
    assert (pattern["difficulty"], pattern["craft"], pattern["category"]) == ("easy", "crochet", "amigurumi")


def test_unknown_tag_value_is_rejected(client):
    _login(client, _register(client, "tagger"))
    resp = client.post(
        "/api/patterns/submit",
        json={"original_url": "https://example.com/t2", "title": "X", "craft": "weaving"},
    )
    assert resp.status_code == 400
    assert resp.get_json()["code"] == "invalid_tag"


def test_editing_sets_and_clears_tags_and_leaves_missing_ones_alone(client):
    _login(client, _register(client, "tagger"))
    pattern = _tagged(client, "https://example.com/t3", "Hat", difficulty="easy", craft="knitting")
    body = {"title": "Hat", "instructions": {"Part 1": ["Row 1."]}}

    resp = client.patch(f"/api/patterns/{pattern['id']}", json={**body, "category": "headwear", "difficulty": None})
    assert resp.status_code == 200, resp.get_json()
    data = client.get(f"/api/patterns/{pattern['id']}").get_json()
    assert (data["difficulty"], data["craft"], data["category"]) == (None, "knitting", "headwear")


def test_library_filters_by_tags(client):
    _login(client, _register(client, "tagger"))
    _tagged(client, "https://example.com/f1", "Crochet Hat", craft="crochet", category="headwear", difficulty="easy")
    _tagged(client, "https://example.com/f2", "Knit Hat", craft="knitting", category="headwear", difficulty="advanced")
    _tagged(client, "https://example.com/f3", "Crochet Bear", craft="crochet", category="amigurumi")

    assert sorted(_titles(client.get("/api/patterns/library?craft=crochet"))) == ["Crochet Bear", "Crochet Hat"]
    assert _titles(client.get("/api/patterns/library?craft=crochet&category=headwear")) == ["Crochet Hat"]
    assert _titles(client.get("/api/patterns/library?difficulty=advanced&q=hat")) == ["Knit Hat"]
    assert client.get("/api/patterns/library?craft=weaving").status_code == 400


def test_library_sorts(client):
    _login(client, _register(client, "tagger"))
    _tagged(client, "https://example.com/s1", "banana", difficulty="advanced")
    _tagged(client, "https://example.com/s2", "Apple")
    _tagged(client, "https://example.com/s3", "cherry", difficulty="beginner")

    assert _titles(client.get("/api/patterns/library")) == ["cherry", "Apple", "banana"]
    assert _titles(client.get("/api/patterns/library?sort=oldest")) == ["banana", "Apple", "cherry"]
    assert _titles(client.get("/api/patterns/library?sort=title")) == ["Apple", "banana", "cherry"]
    # Easiest first, untagged last.
    assert _titles(client.get("/api/patterns/library?sort=difficulty")) == ["cherry", "banana", "Apple"]
    assert client.get("/api/patterns/library?sort=random").status_code == 400


def test_book_is_saved_tidied_and_cleared(client):
    _login(client, _register(client, "reader"))
    # A pattern typed from a book has no source link.
    resp = client.post("/api/patterns/submit", json={
        "original_url": "", "title": "Pebble Cardigan",
        "instructions": {"Part 1": ["Row 1."]}, "book": "  Knitting   Without Tears ",
    })
    assert resp.status_code == 201, resp.get_json()
    pattern = resp.get_json()["pattern"]
    assert pattern["book"] == "Knitting Without Tears"

    body = {"title": "Pebble Cardigan", "instructions": {"Part 1": ["Row 1."]}}
    # Leaving `book` out keeps it; blank clears it.
    client.patch(f"/api/patterns/{pattern['id']}", json=body)
    assert client.get(f"/api/patterns/{pattern['id']}").get_json()["book"] == "Knitting Without Tears"
    client.patch(f"/api/patterns/{pattern['id']}", json={**body, "book": "  "})
    assert client.get(f"/api/patterns/{pattern['id']}").get_json()["book"] is None


def test_too_long_book_name_is_rejected(client):
    _login(client, _register(client, "reader"))
    resp = client.post("/api/patterns/submit", json={
        "original_url": "https://example.com/long", "title": "X", "book": "B" * 201,
    })
    assert resp.status_code == 400
    assert resp.get_json()["code"] == "invalid_tag"


def test_library_filters_and_searches_by_book(client):
    _login(client, _register(client, "reader"))
    _tagged(client, "https://example.com/k1", "Hat", book="Knitting Without Tears")
    _tagged(client, "https://example.com/k2", "Mittens", book="knitting without tears", craft="knitting")
    _tagged(client, "https://example.com/k3", "Bear", book="Amigurumi World")
    _tagged(client, "https://example.com/k4", "Scarf")

    # Exact book, ignoring case and spacing, and combinable with tags.
    assert sorted(_titles(client.get("/api/patterns/library?book=Knitting%20%20without%20tears"))) == ["Hat", "Mittens"]
    assert _titles(client.get("/api/patterns/library?book=Knitting%20Without%20Tears&craft=knitting")) == ["Mittens"]
    assert _titles(client.get("/api/patterns/library?book=Knitting")) == []
    # The search box finds a pattern by part of its book's name.
    assert _titles(client.get("/api/patterns/library?q=amigurumi%20w")) == ["Bear"]


def test_library_books_lists_each_visible_book_once(client):
    alice = _register(client, "alice")
    _register(client, "bob")
    _login(client, alice)
    public = _tagged(client, "https://example.com/b1", "Hat", book="Knitting Without Tears")
    _publish(client, public["id"])
    _tagged(client, "https://example.com/b2", "Mittens", book="knitting without tears")
    _tagged(client, "https://example.com/b3", "Bear", book="Amigurumi World")
    _tagged(client, "https://example.com/b4", "Socks", book="Alice's Secret Notebook")
    _tagged(client, "https://example.com/b5", "Scarf")

    # Case-only differences are one book, named as first entered; A-Z.
    assert client.get("/api/patterns/library/books").get_json() == [
        "Alice's Secret Notebook", "Amigurumi World", "Knitting Without Tears",
    ]
    # Other people only see books of patterns they can open.
    client.post("/api/logout")
    _login(client, _register(client, "carol"))
    assert client.get("/api/patterns/library/books").get_json() == ["Knitting Without Tears"]
    client.post("/api/logout")
    assert client.get("/api/patterns/library/books").get_json() == ["Knitting Without Tears"]
