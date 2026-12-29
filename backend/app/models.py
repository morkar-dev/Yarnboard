"""
Database models for Yarnboard.

Tables:
  - User: an account. Tracks patterns it uploaded (one-to-many) and patterns
    it bookmarked from the community (many-to-many, via saved_patterns).
  - Pattern: a single knitting/crochet pattern, scraped from a source URL.
    Private by default -- visible only to its uploader and admins -- until
    the uploader explicitly publishes it (Pattern.is_public); see
    PatternShare below for the narrower "just these specific people" option
    in between. `original_url` is deduplicated per-uploader always, and
    globally only among published patterns -- see
    Pattern.find_duplicate's docstring.
  - PatternShare: an uploader-granted access exception for one specific
    other user, independent of is_public. can_edit decides whether that
    grant is view-only or also lets them edit the pattern's content.
  - UserPatternProgress: which checklist steps a *specific* user has ticked
    off on a *specific* pattern. This is intentionally its own table rather
    than a field on Pattern -- see its docstring below for why.
  - Notification: an in-app notification for one user, e.g. "so-and-so
    shared a pattern with you". See User.notification_settings for the
    per-type email/in-app toggles that gate whether one of these actually
    gets created (see notifications.py's notify() helper).
  - PatternOffer: a deleted user's pattern, offered to someone who was using
    it (see offers.py).
  - StatEvent: hourly counts of errors, provider failures and sign-ups for
    the admin status page. Holds no user data.
"""

from urllib.parse import urlparse

from .extensions import db

# Association table for the many-to-many "saved / bookmarked" relationship
# between users and patterns they didn't necessarily upload themselves.
saved_patterns = db.Table(
    "saved_patterns",
    db.Column("user_id", db.Integer, db.ForeignKey("user.id"), primary_key=True),
    db.Column("pattern_id", db.Integer, db.ForeignKey("pattern.id"), primary_key=True),
)


class User(db.Model):
    """A Yarnboard account."""

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(128), nullable=False)
    # Can edit ANY pattern, not just their own uploads. Set via the
    # `flask make-admin <email>` CLI command (see app/__init__.py) --
    # deliberately not a hardcoded email comparison in route logic.
    is_admin = db.Column(db.Boolean, nullable=False, default=False)

    # Login is blocked until this is true (see auth/routes.py's login()).
    # email_verify_token is the single-use secret mailed in the
    # verification link; it and its timestamp are cleared once consumed
    # (or replaced wholesale by /api/resend-verification). The Python-side
    # default=False only governs ORM inserts -- the add-email-verification-
    # columns migration in app/__init__.py deliberately backfills existing
    # rows as *verified*, so this only gates newly-registered accounts.
    email_verified = db.Column(db.Boolean, nullable=False, default=False)
    email_verify_token = db.Column(db.String(64), unique=True, nullable=True)
    email_verify_token_created_at = db.Column(db.DateTime, nullable=True)

    # Per-notification-type {"email": bool, "in_app": bool} toggles, e.g.
    # {"pattern_updated": {"email": true, "in_app": true}, "pattern_shared":
    # {"email": false, "in_app": true}}. Missing keys (an older row, or a
    # notification type added after this user registered) default to "on"
    # for both channels -- see notifications.py's is_enabled(), which is
    # the only code that reads this column, so a missing/None value here
    # never has to be special-cased anywhere else.
    notification_settings = db.Column(db.JSON, nullable=True)

    # Patterns this user personally submitted (shown on "My Uploads").
    uploaded_patterns = db.relationship("Pattern", backref="uploader", lazy=True)

    # Patterns this user bookmarked from the community (shown on "My Saved").
    # This is independent of who uploaded the pattern.
    saved_patterns = db.relationship(
        "Pattern",
        secondary=saved_patterns,
        lazy="subquery",
        backref=db.backref("saved_by", lazy=True),
    )

    def __repr__(self):
        return f"<User {self.username}>"


# The allowed values for each pattern tag (Pattern.difficulty/craft/
# category), in display order. The frontend has its own labels for these
# keys (patternTags.* in the i18n files); keep the two in step.
# Longest book name Pattern.book accepts.
BOOK_MAX_CHARS = 200

PATTERN_TAGS: dict[str, tuple[str, ...]] = {
    "difficulty": ("beginner", "easy", "intermediate", "advanced"),
    "craft": ("crochet", "knitting", "tunisian", "other"),
    "category": (
        "clothing", "headwear", "accessories", "amigurumi",
        "blankets", "home", "bags", "baby", "other",
    ),
}


class Pattern(db.Model):
    """
    A single pattern, scraped (with human review) from a source webpage.

    `instructions` is stored as JSON shaped like:
        {"Part 1: Cast On": ["Cast on 50 stitches.", "Join in the round."],
         "Part 2: Body": ["Knit 20 rounds.", "Purl 1 round."]}
    i.e. an ordered mapping of part name -> ordered list of step strings.
    Deliberately no "completed" flag lives here: this row is shared by every
    user who views/saves the pattern, so per-user checklist state is tracked
    separately in UserPatternProgress and merged in at read time by
    to_dict(current_user_id=...).

    Visibility: every new pattern starts private (is_public=False) --
    visible only to its uploader, admins, and anyone explicitly granted
    access via PatternShare. The uploader (or an admin) can publish it to
    the whole community at any time via POST /<id>/publish, which is
    one-way -- there's no unpublish. See patterns/routes.py's _can_view for
    the actual visibility check used by every read endpoint.
    """

    id = db.Column(db.Integer, primary_key=True)
    original_url = db.Column(db.String(512), nullable=False)
    title = db.Column(db.String(200), nullable=False)

    # Attribution to the *original* creator/site, as distinct from the
    # Yarnboard user who uploaded it (see `uploader` backref below).
    author = db.Column(db.String(100), nullable=True)

    # Simple tags for browsing (see PATTERN_TAGS): one value each, or
    # None when the uploader hasn't said.
    difficulty = db.Column(db.String(20), nullable=True)
    craft = db.Column(db.String(20), nullable=True)
    category = db.Column(db.String(30), nullable=True)
    # The book a pattern comes from, as free text ("Knitting Without
    # Tears"), or None. Works as a tag too: the Patterns page filters by it.
    book = db.Column(db.String(BOOK_MAX_CHARS), nullable=True)
    source_site_name = db.Column(db.String(200), nullable=True)
    source_domain = db.Column(db.String(200), nullable=True)

    materials = db.Column(db.Text, nullable=True)
    abbreviations = db.Column(db.Text, nullable=True)
    instructions = db.Column(db.JSON, nullable=True)
    # Bumped only when `instructions` actually changes via an edit (see
    # patterns/routes.py's edit endpoint) -- this is the whole basis for
    # detecting stale per-user progress. See UserPatternProgress below for
    # how it's consumed; deliberately NOT used for edit-conflict detection
    # (last-write-wins on edits, same as every other write path here).
    instructions_version = db.Column(db.Integer, nullable=False, default=1)

    # Photo of the finished/made object. `photo_url` is a passthrough
    # external URL found while scraping (never downloaded/hosted by us);
    # `photo_data`/`photo_content_type` is an image whose bytes live
    # directly in this row (see backend/app/photo.py for the resize/
    # re-encode step) -- Render's web service has no persistent disk, so
    # this is the storage mechanism, not a stopgap. `photo_source` records
    # which one is authoritative so to_dict() doesn't have to guess from
    # nullability alone: "scraped" (photo_url) or "uploaded" (a user's own
    # photo of their finished object, via patterns/routes.py's photo
    # upload endpoint). An upload always replaces whatever photo was
    # there before.
    photo_source = db.Column(db.String(20), nullable=True)
    photo_url = db.Column(db.String(1000), nullable=True)
    # Deferred: only read from the database when something uses the image
    # itself, so listing patterns doesn't fetch every photo. has_photo_data
    # (next line) answers "is there one?" without it.
    photo_data = db.deferred(db.Column(db.LargeBinary, nullable=True))
    has_photo_data = db.column_property(photo_data.expression.isnot(None))
    photo_content_type = db.Column(db.String(50), nullable=True)

    # A Stitch Fiddle chart's grid, imported via stitch_fiddle/routes.py
    # (see backend/app/stitchfiddle.py for the fetch/decode mechanics).
    # Deliberately separate from the photo_* columns above -- unlike a
    # photo, this is structured data (one palette-index byte per cell,
    # row-major) meant to be rendered as an actual colored <table> on the
    # frontend (PatternChartGrid.tsx), not a flattened image.
    # chart_palette is a list of {"hex": "#849c62", "label": "Color 1"} in
    # the same index order the grid bytes reference.
    chart_grid_data = db.Column(db.LargeBinary, nullable=True)
    chart_grid_columns = db.Column(db.Integer, nullable=True)
    chart_grid_rows = db.Column(db.Integer, nullable=True)
    chart_palette = db.Column(db.JSON, nullable=True)

    # Hebrew translation, populated on-demand via POST /<id>/translate (see
    # patterns/routes.py) rather than at submit time -- a pattern nobody
    # ever views in Hebrew never costs a translation API call.
    #
    # instructions_he is keyed by the *exact same keys* as `instructions`
    # (the pattern's own primary-content part names, whatever language
    # those happen to be in -- see the scraper's Hebrew keyword support in
    # scraper.py, a pattern's primary content isn't always English) --
    # never translated keys of its own. Each value is {"heading_he": str,
    # "steps_he": [str, ...]}, with steps_he the same length as the
    # corresponding primary steps list. This is deliberate:
    # UserPatternProgress.completed_steps and toggle_progress (see below,
    # and patterns/routes.py) key checklist progress by the primary part
    # name string, so a Hebrew-mode checklist looks up instructions_he[part]
    # purely for display text while still reporting progress against the
    # same primary `part`/index the primary-language view would use. If
    # instructions_he ever had its own translated keys, Hebrew-mode
    # progress would have nothing compatible to attach to. The edit
    # endpoint enforces this shape (same keys, same list lengths) rather
    # than trusting it.
    title_he = db.Column(db.String(200), nullable=True)
    materials_he = db.Column(db.Text, nullable=True)
    abbreviations_he = db.Column(db.Text, nullable=True)
    instructions_he = db.Column(db.JSON, nullable=True)
    # False until a human (uploader or admin) has confirmed the
    # auto-translation -- see _validate_translated_instructions in
    # patterns/routes.py's edit_pattern, which is what flips this True.
    translation_reviewed = db.Column(db.Boolean, nullable=False, default=False)

    # English translation -- the exact mirror of the title_he/materials_he/
    # abbreviations_he/instructions_he/translation_reviewed group above,
    # for a pattern whose *primary* content is itself Hebrew (a Hebrew
    # source page, scraped via scraper.py's Hebrew keyword support) and
    # needs an English overlay instead. Same POST /<id>/translate-to-
    # english on-demand trigger, same instructions_en key-preservation
    # rule (English-mode checklist progress still keyed by the pattern's
    # own primary part names), same PATCH /<id> edit/review path -- see
    # each _he field's docstring above for the reasoning, which applies
    # here unchanged just with the language swapped.
    title_en = db.Column(db.String(200), nullable=True)
    materials_en = db.Column(db.Text, nullable=True)
    abbreviations_en = db.Column(db.Text, nullable=True)
    instructions_en = db.Column(db.JSON, nullable=True)
    translation_en_reviewed = db.Column(db.Boolean, nullable=False, default=False)

    # Lines of each translation that still need translating: the original
    # was edited and the AI couldn't translate the new or changed lines
    # (translation_sync keeps the old translation or the original's text
    # there meanwhile). {"he": {...}, "en": {...}}, each in the shape
    # translation_sync.stale_to_dict makes -- "title": true, "materials":
    # [line index, ...], "abbreviations": [...], "instructions": {part:
    # {"heading": true, "steps": [step index, ...]}} -- with only what's
    # left to do. POST /api/patterns/<id>/retranslate clears it.
    translation_stale = db.Column(db.JSON, nullable=True)

    # NULL only while the pattern is on offer after its uploader deleted
    # their account (see offers.py).
    uploader_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    created_at = db.Column(db.DateTime, server_default=db.func.now())

    # Python-side default=False governs new inserts (every new pattern
    # starts private); the add-pattern-visibility-columns migration in
    # app/__init__.py backfills existing rows as TRUE instead, the same
    # "grandfather existing data in, gate only what's new" split
    # email_verified's docstring above describes -- patterns that were
    # already community-visible before this feature existed shouldn't
    # suddenly vanish from it.
    is_public = db.Column(db.Boolean, nullable=False, default=False)

    __table_args__ = (
        # original_url was globally unique before sharing/visibility
        # existed; now it's unique per-uploader (each user may hold their
        # own private copy of the same source), with global uniqueness
        # enforced only among published rows at the application layer --
        # see find_duplicate below and patterns/routes.py's publish
        # endpoint, which is where a second *public* copy is rejected.
        db.UniqueConstraint("original_url", "uploader_id", name="uq_pattern_original_url_uploader"),
    )

    @staticmethod
    def derive_source_domain(url: str) -> str:
        """Bare-domain fallback (e.g. 'ravelry.com') used when a page has no
        og:site_name meta tag. Shared by the scraper and by callers that
        need to recompute it without re-scraping."""
        netloc = urlparse(url).netloc
        return netloc[4:] if netloc.startswith("www.") else netloc

    @staticmethod
    def find_duplicate(original_url: str, uploader_id: int):
        """
        The existing pattern a new submission/import of `original_url`
        should be treated as a duplicate of, if any -- used by both the
        submit/import dedup checks and /preview's "you already have this"
        short-circuit.

        Two cases: this uploader already has their own copy of this URL
        (public or still-private -- resubmitting should just point back at
        it, not create a second row, which the unique constraint above
        would reject anyway), or *anyone's* copy is already published
        (only one canonical public row per URL, regardless of who
        uploaded it -- a still-private pattern from someone else doesn't
        count as a duplicate, since the new uploader can't see it and is
        entitled to their own private copy).
        """
        return Pattern.query.filter(
            Pattern.original_url == original_url,
            db.or_(Pattern.is_public.is_(True), Pattern.uploader_id == uploader_id),
        ).first()

    @property
    def chart_grid_shape(self) -> str:
        """"<columns>x<rows>" -- what UserChartProgress.grid_shape is
        compared against."""
        return f"{self.chart_grid_columns}x{self.chart_grid_rows}"

    @property
    def _has_uploaded_photo(self) -> bool:
        """Whether photo_data is set, without loading the image itself
        when it isn't loaded already."""
        if "photo_data" in db.inspect(self).unloaded:
            return bool(self.has_photo_data)
        return bool(self.photo_data)

    @classmethod
    def list_to_dicts(cls, patterns, current_user_id=None, viewer=None) -> list[dict]:
        """to_dict() for a whole list, with what it needs from other tables
        looked up once for all of them rather than once per pattern --
        each query is a slow round trip to the hosted database. Pass
        `viewer` if you already built one for these patterns."""
        patterns = list(patterns)
        viewer = viewer or PatternViewer(current_user_id, patterns)
        # Keeps the uploaders in the session, so each pattern.uploader
        # below finds its user there instead of querying for it.
        missing = {p.uploader_id for p in patterns if "uploader" in db.inspect(p).unloaded}
        missing -= {current_user_id, None}
        uploaders = (  # noqa: F841 -- held on purpose, see above
            User.query.options(db.lazyload(User.saved_patterns)).filter(User.id.in_(missing)).all()
            if missing else []
        )
        return [p.to_dict(current_user_id, viewer=viewer) for p in patterns]

    def to_dict(self, current_user_id=None, viewer=None):
        """
        Serialize this pattern for the API.

        If `current_user_id` is given, this user's UserPatternProgress row
        (if any) is merged in so each step in `instructions` is returned as
        {"step": <text>, "completed": <bool>} instead of a bare string --
        convenient for the frontend checklist. Without a user id (public/
        anonymous views), steps are returned as {"step": <text>,
        "completed": False} so the response shape is always the same.

        If the pattern has been edited since this user's progress was last
        touched (progress.pattern_version < self.instructions_version), it's
        stale: rendered as all-unchecked here, same as having no progress at
        all. This method never writes to the DB -- the actual cleanup of a
        stale row happens lazily elsewhere (toggle_progress) or explicitly
        (the /acknowledge-update endpoint), never as a side effect of a read.

        `viewer` is the PatternViewer for `current_user_id`, when there
        already is one -- see list_to_dicts, which is what to use for more
        than one pattern.
        """
        if viewer is None:
            viewer = PatternViewer(current_user_id, [self])
        instructions_with_progress = {}
        progress = viewer.progress.get(self.id)

        stale = progress is not None and progress.pattern_version < self.instructions_version

        for part, steps in (self.instructions or {}).items():
            completed_flags = None
            if progress and not stale and part in (progress.completed_steps or {}):
                completed_flags = progress.completed_steps[part]

            instructions_with_progress[part] = [
                {
                    "step": step_text,
                    "completed": bool(completed_flags[i])
                    if completed_flags and i < len(completed_flags)
                    else False,
                }
                for i, step_text in enumerate(steps)
            ]

        return {
            "id": self.id,
            "original_url": self.original_url,
            # False for a pattern pasted as text / read from photos with no
            # source link -- original_url is then a "manual:<uuid>"
            # placeholder (see submit_pattern), not something to link to.
            "has_source_link": not self.original_url.startswith("manual:"),
            "title": self.title,
            "author": self.author,
            "source_site_name": self.source_site_name,
            "source_domain": self.source_domain,
            "materials": self.materials,
            "abbreviations": self.abbreviations,
            "instructions": instructions_with_progress,
            # A single opaque URL regardless of source: an uploaded photo is
            # served from our own streaming route (see GET /<id>/photo in
            # patterns/routes.py); a scraped photo is the external URL
            # directly -- no proxying/downloading needed for that case.
            "photo_url": (
                f"/api/patterns/{self.id}/photo" if self._has_uploaded_photo
                else self.photo_url if self.photo_url
                else None
            ),
            "has_photo": bool(self._has_uploaded_photo or self.photo_url),
            "chart_grid": {
                "column_count": self.chart_grid_columns,
                "row_count": self.chart_grid_rows,
                "palette": self.chart_palette,
                "cells": list(self.chart_grid_data),
                # This user's marked cells (see UserChartProgress); always
                # empty for an anonymous viewer, whose marks live in their
                # browser instead.
                "marked_cells": viewer.chart_marks(self),
            } if self.chart_grid_data else None,
            "translations": {
                "he": {
                    "title": self.title_he,
                    "materials": self.materials_he,
                    "abbreviations": self.abbreviations_he,
                    "instructions": self.instructions_he,
                    "reviewed": self.translation_reviewed,
                    "stale": (self.translation_stale or {}).get("he"),
                } if self.title_he else None,
                "en": {
                    "title": self.title_en,
                    "materials": self.materials_en,
                    "abbreviations": self.abbreviations_en,
                    "instructions": self.instructions_en,
                    "reviewed": self.translation_en_reviewed,
                    "stale": (self.translation_stale or {}).get("en"),
                } if self.title_en else None,
            },
            "difficulty": self.difficulty,
            "craft": self.craft,
            "category": self.category,
            "book": self.book,
            "uploader": self.uploader.username if self.uploader else "Unknown",
            "uploader_id": self.uploader_id,
            "is_public": self.is_public,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            # Computed per-viewer, same spirit as the progress merge above --
            # lets the frontend show/hide edit controls (the Edit link,
            # PatternVisibilityPanel) without duplicating the permission
            # logic that already lives in patterns/routes.py's _can_edit/
            # _can_manage. Kept in sync with those by hand (this file
            # can't import from patterns/routes.py without a circular
            # import) -- if either changes, update both.
            "can_edit": viewer.can_edit(self),
            "can_manage": viewer.can_manage(self),
        }


class PatternViewer:
    """What Pattern.to_dict() needs to know about the user looking at
    `patterns`: their account, checklist progress, chart marks and
    edit-level shares. Loaded with one query each, however many patterns
    there are, and none at all for an anonymous viewer."""

    def __init__(self, user_id, patterns):
        self.user = User.query.get(user_id) if user_id is not None else None
        self.progress: dict[int, UserPatternProgress] = {}
        self.chart_progress: dict[int, UserChartProgress] = {}
        self.editable_ids: set[int] = set()
        if user_id is None or not patterns:
            return
        ids = [p.id for p in patterns]
        self.progress = {
            row.pattern_id: row for row in UserPatternProgress.query.filter(
                UserPatternProgress.user_id == user_id, UserPatternProgress.pattern_id.in_(ids)
            )
        }
        chart_ids = [p.id for p in patterns if p.chart_grid_data]
        if chart_ids:
            self.chart_progress = {
                row.pattern_id: row for row in UserChartProgress.query.filter(
                    UserChartProgress.user_id == user_id, UserChartProgress.pattern_id.in_(chart_ids)
                )
            }
        # Managing a pattern already includes editing it, so only the
        # others need their shares checked.
        others = [p.id for p in patterns if not self.can_manage(p)]
        if others:
            self.editable_ids = {
                share.pattern_id for share in PatternShare.query.filter(
                    PatternShare.user_id == user_id, PatternShare.pattern_id.in_(others)
                ) if share.can_edit
            }

    def can_manage(self, pattern) -> bool:
        """Mirrors patterns/routes.py's _can_manage: uploader or an admin."""
        return bool(self.user and (self.user.is_admin or pattern.uploader_id == self.user.id))

    def can_edit(self, pattern) -> bool:
        """Mirrors patterns/routes.py's _can_edit: uploader/admin, or an
        edit-level PatternShare grant."""
        return self.can_manage(pattern) or pattern.id in self.editable_ids

    def last_used_at(self, pattern):
        """When the viewer last worked on this pattern: ticked, unticked or
        cleared checklist steps, or changed their chart marks. None if they
        never did (just opening a pattern isn't recorded)."""
        rows = (self.progress.get(pattern.id), self.chart_progress.get(pattern.id))
        return max((row.updated_at for row in rows if row and row.updated_at), default=None)

    def chart_marks(self, pattern) -> list[int]:
        """The marked chart cells, or [] when there are none, the viewer is
        anonymous, or they were saved for a different shape."""
        row = self.chart_progress.get(pattern.id)
        if row is None or row.grid_shape != pattern.chart_grid_shape:
            return []
        return list(row.marked_cells or [])


class UserPatternProgress(db.Model):
    """
    One user's checklist progress on one pattern.

    `completed_steps` mirrors the shape of Pattern.instructions but with
    booleans instead of step text, e.g.:
        {"Part 1: Cast On": [true, false], "Part 2: Body": [false, false]}
    Steps are matched *by index*, not by re-storing the step text, so this
    row assumes Pattern.instructions doesn't change shape relative to
    whatever `pattern_version` this row is stamped with.

    Patterns CAN change now (see the edit endpoint in patterns/routes.py),
    which is exactly what `pattern_version` guards against: it's set to
    `Pattern.instructions_version` whenever this row is created or wiped,
    and compared against the pattern's current version everywhere progress
    is read or written (Pattern.to_dict, toggle_progress, the notifications
    endpoint, /acknowledge-update). A row whose `pattern_version` is behind
    the pattern's is stale and must never be trusted at face value -- see
    those call sites for the three different (read-only vs. write) rules
    that apply.
    """

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    pattern_id = db.Column(db.Integer, db.ForeignKey("pattern.id"), nullable=False)
    completed_steps = db.Column(db.JSON, nullable=False, default=dict)
    pattern_version = db.Column(db.Integer, nullable=False, default=1)
    updated_at = db.Column(
        db.DateTime, server_default=db.func.now(), onupdate=db.func.now()
    )

    user = db.relationship("User", backref=db.backref("progress_entries", lazy=True))
    pattern = db.relationship(
        "Pattern",
        backref=db.backref("progress_entries", lazy=True, cascade="all, delete-orphan"),
    )

    __table_args__ = (
        db.UniqueConstraint("user_id", "pattern_id", name="uq_user_pattern_progress"),
    )

    def has_any_completed_step(self) -> bool:
        """True if at least one step is actually checked off. Used to keep
        the update-notification banner and email from firing for a progress
        row that's technically stale but represents no real engagement
        (e.g. a saved-but-never-opened pattern)."""
        return any(any(flags) for flags in (self.completed_steps or {}).values())


class UserChartProgress(db.Model):
    """
    One user's marked cells on one pattern's chart grid (a Stitch Fiddle
    chart, see Pattern.chart_grid_*): the crafter ticks off each stitch
    as they work it, like checklist steps (UserPatternProgress), so the
    marks follow them across devices.

    `marked_cells` is a sorted list of row-major cell indices into
    chart_grid_data. `grid_shape` is the chart's "<columns>x<rows>" when
    the marks were saved: indices only mean something for that shape, so
    marks saved against a different one are treated as empty (see
    Pattern.to_dict and save_chart_marks). Charts aren't re-imported
    today, so this is a guard rather than an expected path.
    """

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    pattern_id = db.Column(db.Integer, db.ForeignKey("pattern.id"), nullable=False)
    marked_cells = db.Column(db.JSON, nullable=False, default=list)
    grid_shape = db.Column(db.String(20), nullable=False)
    updated_at = db.Column(
        db.DateTime, server_default=db.func.now(), onupdate=db.func.now()
    )

    user = db.relationship("User", backref=db.backref("chart_progress_entries", lazy=True))
    pattern = db.relationship(
        "Pattern",
        backref=db.backref("chart_progress_entries", lazy=True, cascade="all, delete-orphan"),
    )

    __table_args__ = (
        db.UniqueConstraint("user_id", "pattern_id", name="uq_user_chart_progress"),
    )


class StitchFiddleLink(db.Model):
    """
    A Stitch Fiddle (stitchfiddle.com) chart share link a user has saved,
    so Yarnboard can turn it into a real Pattern on demand -- see
    backend/app/stitchfiddle.py for the fetch/decode mechanics and
    stitch_fiddle/routes.py for the import flow.

    This is private per-user data (closer to UserPatternProgress than to
    the public, shared Pattern table): only the owning user can see, check,
    or remove their own saved links. `imported_pattern_id` is null until
    the user clicks Import; once set, re-importing is a no-op (see the
    import route) rather than refreshing the Pattern, since the user may
    have hand-edited the pattern's title/materials/instructions since.
    """

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    share_url = db.Column(db.String(512), nullable=False)
    chart_id = db.Column(db.String(80), nullable=False)
    imported_pattern_id = db.Column(db.Integer, db.ForeignKey("pattern.id"), nullable=True)
    created_at = db.Column(db.DateTime, server_default=db.func.now())

    user = db.relationship("User", backref=db.backref("stitch_fiddle_links", lazy=True))
    imported_pattern = db.relationship("Pattern")

    __table_args__ = (
        # Keyed on chart_id, not share_url string equality -- the same
        # chart is reachable via multiple URL variants (locale-prefixed,
        # trailing slash), but chart_id (parsed by
        # stitchfiddle.parse_share_url) is its actual stable identity.
        db.UniqueConstraint("user_id", "chart_id", name="uq_user_chart_id"),
    )

    def to_dict(self):
        return {
            "id": self.id,
            "share_url": self.share_url,
            "chart_id": self.chart_id,
            "imported_pattern_id": self.imported_pattern_id,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class PatternShare(db.Model):
    """
    A view-only access grant: the uploader (or an admin) lets one specific
    other user see a pattern that isn't public yet, without publishing it
    to the whole community. Independent of Pattern.is_public -- a pattern
    can be private-with-three-shares, fully public (shares become moot,
    everyone can already see it, but aren't cleared), or private with none.

    Grants viewing by default; can_edit upgrades one specific grant to also
    let that user edit the pattern's content (_can_edit in
    patterns/routes.py checks this in addition to uploader/admin). The
    uploader/an admin can flip can_edit on an existing share at any time
    via PATCH /<pattern_id>/shares/<user_id> -- a share's permission level
    isn't fixed at grant time.
    """

    id = db.Column(db.Integer, primary_key=True)
    pattern_id = db.Column(db.Integer, db.ForeignKey("pattern.id"), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    can_edit = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, server_default=db.func.now())

    pattern = db.relationship(
        "Pattern", backref=db.backref("shares", lazy=True, cascade="all, delete-orphan")
    )
    user = db.relationship("User")

    __table_args__ = (
        db.UniqueConstraint("pattern_id", "user_id", name="uq_pattern_share"),
    )

    def to_dict(self):
        return {
            "id": self.id,
            "user_id": self.user_id,
            "username": self.user.username if self.user else None,
            "can_edit": self.can_edit,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class PatternOffer(db.Model):
    """
    One person's chance to keep a pattern whose uploader deleted their
    account (see offers.py). `take_over` is an admin's offer of a community
    pattern: accepting makes them its uploader. Otherwise it's an offer of
    a private copy, for someone the pattern was shared with. Deleted once
    answered or expired.
    """

    __tablename__ = "pattern_offer"

    id = db.Column(db.Integer, primary_key=True)
    pattern_id = db.Column(db.Integer, db.ForeignKey("pattern.id", ondelete="CASCADE"), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    take_over = db.Column(db.Boolean, nullable=False, default=False)
    expires_at = db.Column(db.DateTime, nullable=False)

    __table_args__ = (db.UniqueConstraint("pattern_id", "user_id", name="uq_pattern_offer"),)

    def to_dict(self):
        return {
            "take_over": self.take_over,
            # Stored as naive UTC; the Z makes browsers read it as such.
            "expires_at": f"{self.expires_at.isoformat()}Z",
        }


class Notification(db.Model):
    """
    One in-app notification for one user (e.g. "alex shared 'Granny
    Square' with you"). Purely a display/inbox concern -- see
    notifications.py's notify() for the single place these get created,
    which also handles the parallel email send, gated independently by
    User.notification_settings per channel.
    """

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    # A fixed, growing set of machine keys (see notifications.py's
    # NOTIFICATION_TYPES) -- not a free-text category -- so the frontend
    # can render a specific icon/i18n string per type rather than just
    # dumping `message` verbatim.
    type = db.Column(db.String(50), nullable=False)
    message = db.Column(db.String(500), nullable=False)
    # Where clicking this notification should take the user, e.g.
    # "/pattern/42". Nullable since not every notification type points
    # somewhere (kept generic rather than a pattern_id FK for that reason).
    link = db.Column(db.String(500), nullable=True)
    read = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, server_default=db.func.now())

    user = db.relationship("User", backref=db.backref("notifications", lazy=True))

    def to_dict(self):
        return {
            "id": self.id,
            "type": self.type,
            "message": self.message,
            "link": self.link,
            "read": self.read,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class NewsletterIssue(db.Model):
    """
    One product-update newsletter, as sent from the admin page (see
    newsletter/routes.py). Published issues are also the public Updates
    page (GET /api/updates), so the email and the site say the same thing.

    The row is written *before* the emails go out, unpublished, and only
    published once every batch was handed to Resend -- so a send that
    stops partway never shows up on the site as if it had gone out.
    """

    id = db.Column(db.Integer, primary_key=True)
    subject = db.Column(db.String(150), nullable=False)
    body = db.Column(db.Text, nullable=False)
    published = db.Column(db.Boolean, nullable=False, default=False)
    recipient_count = db.Column(db.Integer, nullable=True)
    sent_by_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    created_at = db.Column(db.DateTime, server_default=db.func.now())
    sent_at = db.Column(db.DateTime, nullable=True)

    def to_public_dict(self):
        """What anyone may see: never who sent it or to how many."""
        return {
            "id": self.id,
            "subject": self.subject,
            "body": self.body,
            "sent_at": self.sent_at.isoformat() if self.sent_at else None,
        }


class WeeklyNewsletterDraft(db.Model):
    """
    This week's update, drafted on Sunday morning by the weekly job and
    held here until it goes out at noon (see newsletter/routes.py). The
    draft is emailed for review first; an admin can change it or stop it
    from the admin newsletter page until then. At most one row: a new
    draft replaces the old one, and sending or stopping it deletes it.
    """

    __tablename__ = "weekly_newsletter_draft"

    id = db.Column(db.Integer, primary_key=True)
    subject = db.Column(db.String(150), nullable=False)
    body = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, server_default=db.func.now())
    updated_at = db.Column(db.DateTime, nullable=True)

    def to_dict(self):
        return {
            "subject": self.subject,
            "body": self.body,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class StatEvent(db.Model):
    """
    Hourly counts behind the admin status page (see status/recorder.py):
    server errors, AI and email failures, and sign-ups. One row per hour
    and kind of thing, so a burst of the same error raises `count` instead
    of adding rows.

    Only what identifies the *problem* is stored: a route pattern
    ("GET /api/patterns/<int:pattern_id>"), a provider name, an exception
    type. Never messages, real URLs, users, emails or request contents.
    """

    __tablename__ = "stat_event"

    id = db.Column(db.Integer, primary_key=True)
    # Start of the hour, in UTC (naive, like every other timestamp here).
    hour = db.Column(db.DateTime, nullable=False)
    kind = db.Column(db.String(30), nullable=False)
    name = db.Column(db.String(150), nullable=False, default="")
    detail = db.Column(db.String(150), nullable=False, default="")
    count = db.Column(db.Integer, nullable=False, default=1)
    first_seen = db.Column(db.DateTime, nullable=False)
    last_seen = db.Column(db.DateTime, nullable=False)

    __table_args__ = (db.UniqueConstraint("hour", "kind", "name", "detail", name="uq_stat_event_hour"),)
