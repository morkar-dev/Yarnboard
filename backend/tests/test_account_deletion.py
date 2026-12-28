"""
Tests for deleting an account (app/account_deletion.py) and for the offers
that let other people keep the patterns they were using (app/offers.py).
"""

from datetime import timedelta

import pytest
from sqlalchemy.exc import OperationalError

from app import account_deletion, offers
from app.extensions import bcrypt, db
from app.models import (
    NewsletterIssue,
    Notification,
    Pattern,
    PatternOffer,
    PatternShare,
    StitchFiddleLink,
    User,
    UserChartProgress,
    UserPatternProgress,
    saved_patterns,
)

PASSWORD = "password123"


@pytest.fixture()
def people(app):
    """{name: id} for the person leaving, two friends and an admin."""
    users = {
        name: User(
            username=name, email=f"{name}@test.com", email_verified=True, is_admin=name == "admin",
            password_hash=bcrypt.generate_password_hash(PASSWORD, 4).decode("utf-8"),
        )
        for name in ("leaver", "friend", "other", "admin")
    }
    db.session.add_all(users.values())
    db.session.commit()
    return {name: user.id for name, user in users.items()}


@pytest.fixture()
def as_user(app, people):
    """as_user("friend") -> a client logged in as them."""
    clients = {}

    def get(name):
        if name not in clients:
            clients[name] = app.test_client()
            assert clients[name].post(
                "/api/login", json={"email": f"{name}@test.com", "password": PASSWORD}
            ).status_code == 200
        return clients[name]

    return get


def _pattern(owner_id, title, public=False, shared_with=(), can_edit=False, url=None):
    pattern = Pattern(
        original_url=url or f"https://example.com/{title}", title=title, uploader_id=owner_id, is_public=public,
        instructions={"Part 1": ["Cast on 10.", "Row 1."]}, photo_source="uploaded",
        photo_data=b"jpeg", photo_content_type="image/jpeg", title_he="כותרת",
    )
    db.session.add(pattern)
    db.session.flush()
    for user_id in shared_with:
        db.session.add(PatternShare(pattern_id=pattern.id, user_id=user_id, can_edit=can_edit))
    db.session.commit()
    return pattern.id


def _delete(client, password=PASSWORD):
    return client.post("/api/account/delete", json={"password": password})


def _expire_offers():
    PatternOffer.query.update({"expires_at": offers.utcnow() - timedelta(minutes=1)})
    db.session.commit()


def _inbox(client):
    return client.get("/api/notifications").get_json()


# --- the account itself ---------------------------------------------------

def test_needs_login_and_the_right_password(client, as_user, people):
    assert _delete(client).status_code == 401
    assert client.get("/api/account/deletion").status_code == 401
    for password in ("wrong", None, 5):
        response = _delete(as_user("leaver"), password)
        assert (response.status_code, response.get_json()["code"]) == (403, "wrong_password")
    assert db.session.get(User, people["leaver"])


def test_everything_about_the_user_goes(as_user, people):
    leaver, friend = people["leaver"], people["friend"]
    private = _pattern(leaver, "Private")
    theirs = _pattern(friend, "Theirs", public=True, shared_with=[leaver])
    db.session.add_all([
        UserPatternProgress(user_id=leaver, pattern_id=theirs, completed_steps={"Part 1": [True, False]}),
        UserPatternProgress(user_id=leaver, pattern_id=private, completed_steps={}),
        UserChartProgress(user_id=leaver, pattern_id=theirs, marked_cells=[1], grid_shape="2x2"),
        StitchFiddleLink(user_id=leaver, share_url="https://s.test/1", chart_id="1", imported_pattern_id=private),
        StitchFiddleLink(user_id=friend, share_url="https://s.test/1", chart_id="1", imported_pattern_id=private),
        Notification(user_id=leaver, type="pattern_shared", message="hi"),
        Notification(user_id=friend, type="pattern_shared", message='leaver shared "Gone" with you.', link="/pattern/999"),
        Notification(user_id=friend, type="pattern_shared", message='other shared "Kept" with you.', link="/pattern/998"),
        NewsletterIssue(subject="s", body="b", sent_by_id=leaver),
    ])
    db.session.execute(saved_patterns.insert().values(user_id=leaver, pattern_id=theirs))
    db.session.commit()

    client = as_user("leaver")
    assert _delete(client).status_code == 200

    assert client.get("/api/profile").status_code == 401
    assert client.post("/api/login", json={"email": "leaver@test.com", "password": PASSWORD}).status_code == 401
    assert not User.query.filter_by(username="leaver").first()
    assert [p.id for p in Pattern.query] == [theirs]
    for model in (UserPatternProgress, UserChartProgress, PatternShare, PatternOffer):
        assert model.query.count() == 0
    assert db.session.execute(saved_patterns.select()).all() == []
    assert [(link.user_id, link.imported_pattern_id) for link in StitchFiddleLink.query] == [(friend, None)]
    assert [n.message for n in Notification.query] == ['other shared "Kept" with you.']
    assert NewsletterIssue.query.one().sent_by_id is None


def test_a_session_on_another_device_ends_too(app, as_user, people):
    phone = app.test_client()
    phone.post("/api/login", json={"email": "leaver@test.com", "password": PASSWORD})
    _delete(as_user("leaver"))
    assert phone.get("/api/profile").status_code == 401


def test_a_failure_changes_nothing(as_user, people, monkeypatch):
    pattern_id = _pattern(people["leaver"], "Shared", shared_with=[people["friend"]], can_edit=True)

    def fail(_ids):
        raise OperationalError("delete", {}, Exception("connection lost"))

    monkeypatch.setattr(account_deletion, "delete_patterns", fail)
    response = _delete(as_user("leaver"))

    assert (response.status_code, response.get_json()["code"]) == (500, "account_deletion_failed")
    assert as_user("leaver").get("/api/profile").status_code == 200
    assert db.session.get(Pattern, pattern_id).uploader_id == people["leaver"]
    assert PatternShare.query.one().can_edit is True
    assert PatternOffer.query.count() == Notification.query.count() == 0


def test_the_only_admin_cannot_leave(as_user, people):
    response = _delete(as_user("admin"))
    assert (response.status_code, response.get_json()["code"]) == (409, "last_admin")

    db.session.get(User, people["other"]).is_admin = True
    db.session.commit()
    pattern_id = _pattern(people["admin"], "Community", public=True)
    assert _delete(as_user("admin")).status_code == 200
    assert [(o.pattern_id, o.user_id) for o in PatternOffer.query] == [(pattern_id, people["other"])]


def test_summary_says_what_will_happen(as_user, people):
    leaver, friend = people["leaver"], people["friend"]
    _pattern(leaver, "Private")
    shared = _pattern(leaver, "Shared", shared_with=[friend])
    both = _pattern(leaver, "Both", public=True, shared_with=[friend])
    _pattern(friend, "Not mine", public=True)

    assert as_user("leaver").get("/api/account/deletion").get_json() == {
        "private_count": 1,
        "shared": [{"id": shared, "title": "Shared"}],
        "community": [{"id": both, "title": "Both"}],
        "offer_days": 30,
        "is_last_admin": False,
    }
    assert as_user("admin").get("/api/account/deletion").get_json()["is_last_admin"] is True


# --- patterns shared with specific people ---------------------------------

def test_each_person_can_keep_their_own_copy(as_user, people):
    friend, other = people["friend"], people["other"]
    original = _pattern(people["leaver"], "Shared", shared_with=[friend, other], can_edit=True)
    db.session.add(UserPatternProgress(user_id=friend, pattern_id=original, completed_steps={"Part 1": [True, False]}))
    db.session.commit()
    _delete(as_user("leaver"))

    client = as_user("friend")
    notification, = _inbox(client)
    assert notification["type"] == "pattern_offered"
    assert notification["link"] == f"/pattern/{original}?offer=1"
    assert "leaver" not in notification["message"]
    waiting = client.get(f"/api/patterns/{original}").get_json()
    assert waiting["uploader_id"] is None and waiting["uploader"] != "leaver"
    assert waiting["can_edit"] is False
    assert client.get(f"/api/patterns/{original}/offer").get_json()["take_over"] is False

    kept = client.post(f"/api/patterns/{original}/offer/accept").get_json()["pattern"]
    assert kept["id"] != original
    assert (kept["uploader"], kept["is_public"], kept["can_manage"]) == ("friend", False, True)
    assert [s["completed"] for s in kept["instructions"]["Part 1"]] == [True, False]
    copy = db.session.get(Pattern, kept["id"])
    assert (copy.photo_data, copy.title_he) == (b"jpeg", "כותרת")
    assert _inbox(client) == []
    assert client.get(f"/api/patterns/{original}").status_code == 404
    assert client.post(f"/api/patterns/{original}/offer/accept").status_code == 404

    # The other person's answer is still open, and theirs is the last one.
    other_client = as_user("other")
    assert other_client.post(f"/api/patterns/{original}/offer/accept").status_code == 200
    db.session.expire_all()
    assert db.session.get(Pattern, original) is None
    assert sorted(p.uploader_id for p in Pattern.query) == sorted([friend, other])


def test_declining_the_last_offer_deletes_the_pattern(as_user, people):
    pattern_id = _pattern(people["leaver"], "Shared", shared_with=[people["friend"]])
    _delete(as_user("leaver"))
    assert as_user("friend").delete(f"/api/patterns/{pattern_id}/offer").status_code == 200
    assert Pattern.query.count() == PatternShare.query.count() == PatternOffer.query.count() == 0
    assert _inbox(as_user("friend")) == []


def test_nobody_else_can_use_an_offer(client, as_user, people):
    pattern_id = _pattern(people["leaver"], "Shared", shared_with=[people["friend"]])
    _delete(as_user("leaver"))
    for path, method in (("offer", client.get), ("offer/accept", client.post), ("offer", client.delete)):
        assert method(f"/api/patterns/{pattern_id}/{path}").status_code == 401
    stranger = as_user("other")
    assert stranger.get(f"/api/patterns/{pattern_id}").status_code == 404
    assert stranger.get(f"/api/patterns/{pattern_id}/offer").get_json() is None
    assert stranger.post(f"/api/patterns/{pattern_id}/offer/accept").status_code == 404
    assert stranger.delete(f"/api/patterns/{pattern_id}/offer").status_code == 404


def test_keeping_a_pattern_you_already_have(as_user, people):
    url = "https://example.com/same"
    pattern_id = _pattern(people["leaver"], "Shared", shared_with=[people["friend"]], url=url)
    own = _pattern(people["friend"], "Mine", url=url)
    _delete(as_user("leaver"))
    response = as_user("friend").post(f"/api/patterns/{pattern_id}/offer/accept")
    assert response.status_code == 409
    assert response.get_json()["code"] == "offer_already_have"
    assert response.get_json()["existing_pattern_id"] == own
    assert PatternOffer.query.count() == 1


# --- community patterns ---------------------------------------------------

def test_admin_takes_over_a_community_pattern(client, as_user, people):
    friend = people["friend"]
    pattern_id = _pattern(people["leaver"], "Community", public=True)
    db.session.add(UserPatternProgress(user_id=friend, pattern_id=pattern_id, completed_steps={"Part 1": [True, False]}))
    db.session.commit()
    _delete(as_user("leaver"))

    waiting = client.get("/api/patterns/library").get_json()
    assert [(p["id"], p["uploader_id"]) for p in waiting] == [(pattern_id, None)]

    admin = as_user("admin")
    assert admin.get(f"/api/patterns/{pattern_id}/offer").get_json()["take_over"] is True
    kept = admin.post(f"/api/patterns/{pattern_id}/offer/accept").get_json()["pattern"]
    assert (kept["id"], kept["uploader"], kept["is_public"]) == (pattern_id, "admin", True)
    assert _inbox(admin) == []
    assert UserPatternProgress.query.one().user_id == friend


def test_a_pattern_both_shared_and_in_the_community(client, as_user, people):
    pattern_id = _pattern(people["leaver"], "Both", public=True, shared_with=[people["friend"]])
    _delete(as_user("leaver"))
    as_user("admin").post(f"/api/patterns/{pattern_id}/offer/accept")

    copy = as_user("friend").post(f"/api/patterns/{pattern_id}/offer/accept").get_json()["pattern"]
    assert copy["is_public"] is False and copy["id"] != pattern_id
    assert client.get(f"/api/patterns/{pattern_id}").get_json()["uploader"] == "admin"


def test_admin_declining_keeps_the_offer_to_the_others(client, as_user, people):
    pattern_id = _pattern(people["leaver"], "Both", public=True, shared_with=[people["friend"]])
    _delete(as_user("leaver"))
    as_user("admin").delete(f"/api/patterns/{pattern_id}/offer")
    assert client.get(f"/api/patterns/{pattern_id}").status_code == 404
    assert as_user("friend").post(f"/api/patterns/{pattern_id}/offer/accept").status_code == 200
    assert Pattern.query.count() == 1


def test_one_admin_accepting_closes_the_other_admins_offer(as_user, people):
    db.session.get(User, people["other"]).is_admin = True
    db.session.commit()
    pattern_id = _pattern(people["leaver"], "Community", public=True)
    _delete(as_user("leaver"))
    assert as_user("other").post(f"/api/patterns/{pattern_id}/offer/accept").status_code == 200
    assert as_user("admin").post(f"/api/patterns/{pattern_id}/offer/accept").status_code == 404
    assert _inbox(as_user("admin")) == []


# --- time running out, and people leaving in turn -------------------------

def test_expired_offers_are_removed_with_their_patterns(as_user, people, monkeypatch):
    friend = people["friend"]
    shared = _pattern(people["leaver"], "Shared", shared_with=[friend])
    _pattern(people["leaver"], "Community", public=True)
    kept = _pattern(friend, "Theirs", public=True)
    _delete(as_user("leaver"))
    _expire_offers()
    assert as_user("friend").post(f"/api/patterns/{shared}/offer/accept").status_code == 404

    monkeypatch.setattr(offers, "_last_purge_at", None)
    assert as_user("friend").get("/api/profile").status_code == 200
    db.session.expire_all()
    assert [p.id for p in Pattern.query] == [kept]
    assert PatternOffer.query.count() == Notification.query.count() == PatternShare.query.count() == 0


def test_a_taken_over_pattern_outlives_the_other_offers(as_user, people):
    pattern_id = _pattern(people["leaver"], "Both", public=True, shared_with=[people["friend"]])
    _delete(as_user("leaver"))
    as_user("admin").post(f"/api/patterns/{pattern_id}/offer/accept")
    _expire_offers()
    offers.purge_expired()
    pattern = Pattern.query.one()
    assert pattern.is_public and pattern.uploader_id == people["admin"]


def test_an_admin_leaving_renews_the_offers_on_what_they_took_over(as_user, people):
    pattern_id = _pattern(people["leaver"], "Both", public=True, shared_with=[people["friend"]])
    _delete(as_user("leaver"))
    as_user("admin").post(f"/api/patterns/{pattern_id}/offer/accept")
    db.session.get(User, people["other"]).is_admin = True
    db.session.commit()

    assert _delete(as_user("admin")).status_code == 200
    assert {(o.user_id, o.take_over) for o in PatternOffer.query} == {
        (people["friend"], False), (people["other"], True),
    }
    assert len(_inbox(as_user("friend"))) == 1


def test_deleting_a_pattern_on_offer_removes_its_notifications(as_user, people):
    pattern_id = _pattern(people["leaver"], "Both", public=True, shared_with=[people["friend"]])
    _delete(as_user("leaver"))
    as_user("admin").post(f"/api/patterns/{pattern_id}/offer/accept")
    assert as_user("admin").delete(f"/api/patterns/{pattern_id}").status_code == 200
    assert _inbox(as_user("friend")) == []


def test_a_recipient_leaving_gives_up_their_offers(as_user, people):
    only_friend = _pattern(people["leaver"], "One", shared_with=[people["friend"]])
    also_other = _pattern(people["leaver"], "Two", shared_with=[people["friend"], people["other"]])
    _delete(as_user("leaver"))
    assert _delete(as_user("friend")).status_code == 200
    assert [p.id for p in Pattern.query] == [also_other] != [only_friend]
    assert [o.user_id for o in PatternOffer.query] == [people["other"]]


# --- emails, and deleting one pattern -------------------------------------

def test_one_email_per_person_without_the_name(as_user, people, monkeypatch):
    sent = []
    monkeypatch.setattr(
        "app.email._deliver", lambda key, to, subject, body: sent.append((to, subject, body))
    )
    _pattern(people["leaver"], "One", shared_with=[people["friend"], people["other"]])
    _pattern(people["leaver"], "<b>Two</b>", shared_with=[people["friend"]])
    db.session.get(User, people["other"]).notification_settings = {"pattern_shared": {"email": False, "in_app": False}}
    db.session.commit()
    _delete(as_user("leaver"))

    (to, subject, body), = sent
    assert to == "friend@test.com"
    assert "One" in body and "&lt;b&gt;Two&lt;/b&gt;" in body
    assert "leaver" not in subject + body
    # Turned off for shares, but this is the only word they'd get.
    assert len(_inbox(as_user("other"))) == 1


def test_a_failed_email_does_not_fail_the_deletion(as_user, people, monkeypatch):
    def fail(*_args):
        raise RuntimeError("Resend is down")

    monkeypatch.setattr(account_deletion, "send_patterns_offered_email", fail)
    _pattern(people["leaver"], "One", shared_with=[people["friend"]])
    assert _delete(as_user("leaver")).status_code == 200


def test_deleting_a_pattern_a_chart_link_was_imported_as(as_user, people):
    pattern_id = _pattern(people["friend"], "Chart")
    db.session.add(StitchFiddleLink(
        user_id=people["friend"], share_url="https://s.test/1", chart_id="1", imported_pattern_id=pattern_id,
    ))
    db.session.commit()
    assert as_user("friend").delete(f"/api/patterns/{pattern_id}").status_code == 200
    assert StitchFiddleLink.query.one().imported_pattern_id is None
