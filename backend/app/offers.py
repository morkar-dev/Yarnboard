"""
Pattern offers: what happens to a deleted user's patterns that other people
were using (see account_deletion.py, which creates the offers).

While it's on offer the pattern has no owner (Pattern.uploader_id is NULL).
Someone it was shared with can still open it, and can keep a private copy
of their own. A community pattern stays in the community, and an admin can
take it over as its new uploader. Once nobody is left to answer -- everyone
accepted or declined, or the offers expired -- an ownerless pattern is
deleted for good.
"""

import time
from datetime import datetime, timedelta, timezone

from flask import current_app
from sqlalchemy import select

from .extensions import db
from .models import (
    Notification,
    Pattern,
    PatternOffer,
    PatternShare,
    StitchFiddleLink,
    UserChartProgress,
    UserPatternProgress,
    saved_patterns,
)

# The privacy policy promises deletion within 30 days: don't raise this
# without changing the policy too.
OFFER_LIFETIME = timedelta(days=30)

PURGE_INTERVAL_SECONDS = 60 * 60
_last_purge_at: float | None = None

# What a kept copy doesn't take from the original.
_NOT_COPIED = {"id", "uploader_id", "is_public", "created_at"}


class AlreadyHavePattern(Exception):
    """The recipient has their own pattern from the same source, and an
    account can only have one per source URL."""

    def __init__(self, pattern_id: int):
        super().__init__(pattern_id)
        self.pattern_id = pattern_id


def utcnow() -> datetime:
    """Naive UTC, like every timestamp in the database."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def offer_link(pattern_id: int) -> str:
    """Where an offer's notification leads. The query makes the pattern
    page look the offer up (PatternOfferBanner.tsx)."""
    return f"/pattern/{pattern_id}?offer=1"


def pattern_links(pattern_ids) -> list[str]:
    """Every notification link that leads to one of these patterns."""
    return [link for i in pattern_ids for link in (f"/pattern/{i}", offer_link(i))]


def open_offer(pattern_id: int, user_id: int) -> PatternOffer | None:
    return PatternOffer.query.join(Pattern, Pattern.id == PatternOffer.pattern_id).filter(
        PatternOffer.pattern_id == pattern_id,
        PatternOffer.user_id == user_id,
        PatternOffer.expires_at > utcnow(),
    ).first()


def lock_patterns(pattern_ids) -> None:
    """Hold these rows until the transaction ends, so two people answering
    at once can't each miss the other's answer. (SQLite ignores this; it
    has one writer at a time anyway.)"""
    db.session.execute(
        select(Pattern.id).where(Pattern.id.in_(pattern_ids)).order_by(Pattern.id).with_for_update()
    ).all()


def delete_patterns(pattern_ids) -> None:
    """Delete patterns and every row that refers to them. Doesn't commit."""
    ids = list(pattern_ids)
    if not ids:
        return
    for model in (UserPatternProgress, UserChartProgress, PatternShare, PatternOffer):
        model.query.filter(model.pattern_id.in_(ids)).delete(synchronize_session=False)
    db.session.execute(saved_patterns.delete().where(saved_patterns.c.pattern_id.in_(ids)))
    StitchFiddleLink.query.filter(StitchFiddleLink.imported_pattern_id.in_(ids)).update(
        {"imported_pattern_id": None}, synchronize_session=False
    )
    Notification.query.filter(Notification.link.in_(pattern_links(ids))).delete(synchronize_session=False)
    Pattern.query.filter(Pattern.id.in_(ids)).delete(synchronize_session=False)


def accept(offer: PatternOffer) -> Pattern:
    """Give the pattern to the offer's recipient and return the pattern they
    now own. Commits. Raises AlreadyHavePattern."""
    user_id = offer.user_id
    pattern = db.session.get(Pattern, offer.pattern_id)
    own = Pattern.query.filter(
        Pattern.original_url == pattern.original_url, Pattern.uploader_id == user_id
    ).first()
    if own:
        raise AlreadyHavePattern(own.id)

    if offer.take_over:
        # The same row, so everyone's saves and progress on it stay.
        pattern.uploader_id = user_id
        PatternOffer.query.filter_by(pattern_id=pattern.id, take_over=True).delete()
        Notification.query.filter(
            Notification.link == offer_link(pattern.id),
            Notification.user_id.notin_(
                select(PatternOffer.user_id).where(PatternOffer.pattern_id == pattern.id)
            ),
        ).delete(synchronize_session=False)
        db.session.commit()
        return pattern

    copy = Pattern(uploader_id=user_id, is_public=False, **{
        column.name: getattr(pattern, column.name)
        for column in Pattern.__table__.columns if column.name not in _NOT_COPIED
    })
    db.session.add(copy)
    db.session.flush()
    _copy_progress(pattern.id, copy.id, user_id)
    _close(offer)
    db.session.commit()
    return copy


def decline(offer: PatternOffer) -> None:
    """The recipient doesn't want the pattern. Commits."""
    _close(offer)
    db.session.commit()


def purge_expired() -> None:
    """Close every offer that ran out, deleting the patterns nobody kept.
    Commits."""
    expired = PatternOffer.query.filter(PatternOffer.expires_at <= utcnow()).all()
    pattern_ids = {offer.pattern_id for offer in expired}
    pattern_ids.update(db.session.scalars(
        select(Pattern.id).where(Pattern.uploader_id.is_(None), ~Pattern.id.in_(select(PatternOffer.pattern_id)))
    ))
    if not pattern_ids:
        return
    lock_patterns(pattern_ids)
    for offer in expired:
        _remove(offer)
    for pattern_id in pattern_ids:
        settle(pattern_id)
    db.session.commit()


def purge_expired_sometimes() -> None:
    """purge_expired(), at most once an hour per server process. Called on
    page loads because the app has no scheduler of its own; a failure must
    not fail the page."""
    global _last_purge_at
    now = time.monotonic()
    if _last_purge_at is not None and now - _last_purge_at < PURGE_INTERVAL_SECONDS:
        return
    _last_purge_at = now
    try:
        purge_expired()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Failed to remove expired pattern offers")


def settle(pattern_id: int) -> None:
    """After an offer closed: an ownerless pattern nobody can still answer
    for is deleted, and one no admin can still take over leaves the
    community. Doesn't commit."""
    db.session.flush()
    pattern = db.session.get(Pattern, pattern_id)
    if pattern is None or pattern.uploader_id is not None:
        return
    offers = PatternOffer.query.filter_by(pattern_id=pattern_id).all()
    if not offers:
        delete_patterns([pattern_id])
    elif pattern.is_public and not any(offer.take_over for offer in offers):
        pattern.is_public = False


def _close(offer: PatternOffer) -> None:
    pattern_id = offer.pattern_id
    _remove(offer)
    settle(pattern_id)


def _remove(offer: PatternOffer) -> None:
    """Drop the offer with its notification and, for a pattern without an
    owner, the share that let the recipient open it."""
    Notification.query.filter_by(user_id=offer.user_id, link=offer_link(offer.pattern_id)).delete()
    pattern = db.session.get(Pattern, offer.pattern_id)
    if pattern and pattern.uploader_id is None and not offer.take_over:
        PatternShare.query.filter_by(pattern_id=offer.pattern_id, user_id=offer.user_id).delete()
    db.session.delete(offer)


def _copy_progress(from_id: int, to_id: int, user_id: int) -> None:
    """The recipient's ticked steps and marked chart cells come along."""
    steps = UserPatternProgress.query.filter_by(pattern_id=from_id, user_id=user_id).first()
    if steps:
        db.session.add(UserPatternProgress(
            pattern_id=to_id, user_id=user_id, completed_steps=steps.completed_steps,
            pattern_version=steps.pattern_version, updated_at=steps.updated_at,
        ))
    marks = UserChartProgress.query.filter_by(pattern_id=from_id, user_id=user_id).first()
    if marks:
        db.session.add(UserChartProgress(
            pattern_id=to_id, user_id=user_id, marked_cells=marks.marked_cells,
            grid_shape=marks.grid_shape, updated_at=marks.updated_at,
        ))
