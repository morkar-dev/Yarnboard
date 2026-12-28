"""
Deleting an account (POST /api/account/delete in auth/routes.py).

Everything goes in one transaction: either the account and all of its data
are gone, or nothing changed. Patterns only the user could see are deleted.
Patterns other people were using are offered to them first (see offers.py):
a pattern shared with specific people to each of them, a community pattern
to the admins. Those patterns no longer say whose they were.
"""

from collections import defaultdict

from flask import current_app
from sqlalchemy import select

from .email import send_patterns_offered_email
from .extensions import db
from .models import (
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
from .notifications import is_enabled
from .offers import OFFER_LIFETIME, delete_patterns, lock_patterns, offer_link, pattern_links, settle, utcnow


class LastAdmin(Exception):
    """The account is the only admin's, so it can't be deleted."""


def is_last_admin(user: User) -> bool:
    """The last admin can't delete their account: nobody would be left to
    run the site or take over community patterns."""
    return user.is_admin and not User.query.filter(User.is_admin.is_(True), User.id != user.id).first()


def deletion_summary(user: User) -> dict:
    """What deleting this account would do, for the page that asks."""
    patterns = (
        Pattern.query.filter_by(uploader_id=user.id)
        .order_by(Pattern.title, Pattern.id)
        .with_entities(Pattern.id, Pattern.title, Pattern.is_public)
        .all()
    )
    shared_ids = set(db.session.scalars(
        select(PatternShare.pattern_id).where(PatternShare.pattern_id.in_([p.id for p in patterns]))
    ))
    community = [{"id": p.id, "title": p.title} for p in patterns if p.is_public]
    shared = [{"id": p.id, "title": p.title} for p in patterns if not p.is_public and p.id in shared_ids]
    return {
        "private_count": len(patterns) - len(community) - len(shared),
        "shared": shared,
        "community": community,
        "offer_days": OFFER_LIFETIME.days,
        "is_last_admin": is_last_admin(user),
    }


def delete_account(user: User) -> None:
    """Delete `user` and everything tied to them, and offer the patterns
    others were using to those people. Raises, with nothing changed, if any
    of it fails (LastAdmin for the only admin). The emails go out afterwards and are best-effort."""
    try:
        if user.is_admin:
            # Two admins leaving at once: the second waits here until the
            # first is gone, and then sees that they're the last.
            db.session.execute(
                select(User.id).where(User.is_admin.is_(True)).order_by(User.id).with_for_update()
            ).all()
            if is_last_admin(user):
                raise LastAdmin
        recipients = _delete_account(user.id, user.username)
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise

    for recipient_id, titles in recipients.items():
        recipient = db.session.get(User, recipient_id)
        if not recipient or not is_enabled(recipient, "pattern_shared", "email"):
            continue
        try:
            send_patterns_offered_email(recipient.email, titles, OFFER_LIFETIME.days)
        except Exception:
            current_app.logger.exception("Failed to send pattern-offer email to user %s", recipient_id)


def _delete_account(user_id: int, username: str) -> dict[int, list[tuple[int, str]]]:
    """Returns {recipient id: [(pattern id, title), ...]} for the emails."""
    pattern_ids = list(db.session.scalars(select(Pattern.id).where(Pattern.uploader_id == user_id)))
    received_ids = list(db.session.scalars(select(PatternOffer.pattern_id).where(PatternOffer.user_id == user_id)))
    lock_patterns(pattern_ids + received_ids)

    # These name the user ("alex shared ..."), or are about their patterns.
    Notification.query.filter(db.or_(
        Notification.user_id == user_id,
        Notification.link.in_(pattern_links(pattern_ids)),
        db.and_(
            Notification.type == "pattern_shared",
            Notification.message.startswith(f'{username} shared "', autoescape=True),
        ),
    )).delete(synchronize_session=False)

    for model in (UserPatternProgress, UserChartProgress, StitchFiddleLink, PatternShare, PatternOffer):
        model.query.filter(model.user_id == user_id).delete(synchronize_session=False)
    db.session.execute(saved_patterns.delete().where(saved_patterns.c.user_id == user_id))
    NewsletterIssue.query.filter_by(sent_by_id=user_id).update({"sent_by_id": None}, synchronize_session=False)

    # Still open from the uploader before this one; made anew below.
    PatternOffer.query.filter(PatternOffer.pattern_id.in_(pattern_ids)).delete(synchronize_session=False)
    recipients = _offer_patterns(pattern_ids)
    kept_ids = {pattern_id for offered in recipients.values() for pattern_id, _ in offered}
    delete_patterns(set(pattern_ids) - kept_ids)
    Pattern.query.filter(Pattern.id.in_(kept_ids)).update({"uploader_id": None}, synchronize_session=False)

    # Patterns on offer to this user from an earlier deletion.
    db.session.expire_all()
    for pattern_id in received_ids:
        settle(pattern_id)

    db.session.flush()
    db.session.execute(db.delete(User).where(User.id == user_id))
    return recipients


def _offer_patterns(pattern_ids: list[int]) -> dict[int, list[tuple[int, str]]]:
    expires_at = utcnow() + OFFER_LIFETIME
    until = f"{expires_at.day} {expires_at:%B %Y}"
    patterns = (
        Pattern.query.filter(Pattern.id.in_(pattern_ids))
        .order_by(Pattern.id)
        .with_entities(Pattern.id, Pattern.title, Pattern.is_public, Pattern.uploader_id)
        .all()
    )
    shares = PatternShare.query.filter(PatternShare.pattern_id.in_(pattern_ids)).all()
    shared_with = defaultdict(set)
    for share in shares:
        shared_with[share.pattern_id].add(share.user_id)
        # Until each has their own copy, nobody changes what the others get.
        share.can_edit = False

    recipients = defaultdict(list)
    for pattern in patterns:
        admin_ids = set(db.session.scalars(
            select(User.id).where(User.is_admin.is_(True), User.id != pattern.uploader_id)
        )) if pattern.is_public else set()
        for user_id in sorted(admin_ids | shared_with[pattern.id]):
            take_over = user_id in admin_ids
            message = (
                f'The owner of the community pattern "{pattern.title}" deleted their account. '
                f"You can take it over until {until}. After that it's removed."
                if take_over else
                f'The owner of "{pattern.title}" deleted their account. '
                f"You can move it to your own patterns until {until}."
            )
            db.session.add(PatternOffer(
                pattern_id=pattern.id, user_id=user_id, take_over=take_over, expires_at=expires_at,
            ))
            # Sent whatever the recipient's notification settings: it's the
            # only way they hear that the pattern is about to go.
            db.session.add(Notification(
                user_id=user_id, type="pattern_offered", message=message, link=offer_link(pattern.id),
            ))
            recipients[user_id].append((pattern.id, pattern.title))
    db.session.flush()
    return recipients
