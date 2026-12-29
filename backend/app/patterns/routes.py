"""
Pattern endpoints: scrape-preview, submit, edit, publish/share (visibility),
the four list views (mine / saved / community / shared-with-me), pattern
detail, per-user checklist progress, and change notifications.

Endpoints that matter most for correctness:
  - POST /preview never writes to the database -- it's pure "show me what
    you'd get" so the user can review before publishing.
  - POST /submit is the only endpoint here that creates a Pattern row
    (stitch_fiddle/routes.py's import_link is the other one) -- always
    private (see Pattern.is_public's docstring in models.py), and it
    re-checks Pattern.find_duplicate right before inserting (in addition to
    the DB-level unique constraint on (original_url, uploader_id)) so two
    near-simultaneous submissions from the same uploader can't both
    succeed.
  - POST /<id>/publish is the only endpoint that makes a pattern
    community-visible; it's where a second public copy of the same URL
    gets rejected, since the DB constraint alone no longer enforces global
    uniqueness (see Pattern.find_duplicate).
  - GET /<id>, GET /community, PATCH /<id>/progress, and POST
    /saved all go through _can_view -- see its docstring for the
    visibility rule.
  - PATCH /<id> is the only endpoint that edits a pattern's content.
    Editing `instructions` invalidates other users' checklist progress on
    it (see UserPatternProgress.pattern_version's docstring in models.py);
    this endpoint, toggle_progress, and /acknowledge-update are the three
    places that version field is read or written -- see each one's
    docstring for its specific rule about when it's allowed to write.
"""

from flask import Blueprint, Response, current_app, request, jsonify
from sqlalchemy import case, func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload, undefer
from sqlalchemy.orm.attributes import flag_modified

import base64
import uuid

from .. import offers, photo, transcription, translation
from ..email import send_pattern_shared_email, send_pattern_updated_email
from ..extensions import db, limiter
from ..models import BOOK_MAX_CHARS, PATTERN_TAGS, Notification, Pattern, PatternShare, PatternViewer, StitchFiddleLink, User, UserChartProgress, UserPatternProgress
from ..notifications import create_in_app_notification, is_enabled
from ..translation_sync import drop_corrected, retranslate, stale_to_dict, sync_translation
from ..scraper import (
    MANUAL_SOURCE_PREFIX,
    ScraperError,
    parse_pattern_html,
    parse_pattern_pdf,
    parse_pattern_text,
    scrape_pattern_from_url,
)
from ..utils import get_current_user_id

patterns_bp = Blueprint("patterns", __name__, url_prefix="/api/patterns")


def _with_uploader():
    """Query option for the list views: each pattern's uploader comes in
    the same query, but not the uploader's own saved patterns (which load
    with a User by default)."""
    return joinedload(Pattern.uploader).lazyload(User.saved_patterns)


def _require_login():
    """Return (user_id, None) or (None, error_response) for route guards."""
    user_id = get_current_user_id()
    if not user_id:
        return None, (jsonify({"error": "Unauthorized", "code": "unauthorized"}), 401)
    return user_id, None


def _can_edit(user: User, pattern: Pattern) -> bool:
    """Admins can edit any pattern; the uploader can edit their own; and
    anyone granted an edit-level PatternShare (see share_pattern's
    can_edit) can edit content but not manage sharing/publishing -- see
    the individual routes below for which ones additionally restrict to
    uploader-or-admin only."""
    if user.is_admin or pattern.uploader_id == user.id:
        return True
    share = PatternShare.query.filter_by(pattern_id=pattern.id, user_id=user.id).first()
    return bool(share and share.can_edit)


def _can_manage(user: User, pattern: Pattern) -> bool:
    """Publishing/unpublishing and managing who a pattern is shared with
    is uploader-or-admin only, even for a user with an edit-level share --
    those are ownership decisions, not content edits."""
    return user.is_admin or pattern.uploader_id == user.id


def _tags_from(data: dict) -> tuple[dict, str | None]:
    """The tag fields present in a submit/edit body, each a PATTERN_TAGS
    value or None (cleared). Returns (tags, error message)."""
    tags = {}
    for field, allowed in PATTERN_TAGS.items():
        if field not in data:
            continue
        value = data.get(field) or None
        if value is not None and value not in allowed:
            return {}, f"{field} must be one of: {', '.join(allowed)}"
        tags[field] = value
    if "book" in data:
        book = clean_book(data.get("book"))
        if book and len(book) > BOOK_MAX_CHARS:
            return {}, f"book must be at most {BOOK_MAX_CHARS} characters"
        tags["book"] = book
    return tags, None


def clean_book(raw) -> str | None:
    """A book name with its spacing tidied (trimmed, runs of spaces made
    one), or None for blank -- so "Knitting  Without Tears " and
    "Knitting Without Tears" are the same book in the filter."""
    if not isinstance(raw, str):
        return None
    return " ".join(raw.split()) or None


def _can_view(user: User | None, pattern: Pattern) -> bool:
    """Public patterns are visible to anyone, including a logged-out
    guest. A private one is visible only to its uploader, an admin, or a
    user explicitly granted access via PatternShare -- everyone else gets
    treated exactly like the pattern doesn't exist (see get_pattern's 404,
    not 403: a private pattern's existence isn't itself something to
    reveal to someone who can't see it)."""
    if pattern.is_public:
        return True
    if user is None:
        return False
    if user.is_admin or pattern.uploader_id == user.id:
        return True
    return PatternShare.query.filter_by(pattern_id=pattern.id, user_id=user.id).first() is not None


def _set_stale(pattern, updates: dict) -> None:
    """Replace the stale lines (Pattern.translation_stale) of the
    languages in `updates`; None there means nothing left to do."""
    stale = dict(pattern.translation_stale or {})
    for lang, value in updates.items():
        if value:
            stale[lang] = value
        else:
            stale.pop(lang, None)
    pattern.translation_stale = stale or None
    flag_modified(pattern, "translation_stale")


def _synced(result) -> dict:
    """A translation_sync.SyncResult as the fields edit_pattern stores."""
    return {
        "title": result.title,
        "materials": result.materials,
        "abbreviations": result.abbreviations,
        "instructions": result.instructions,
    }


def _validate_translated_instructions(instructions: dict, translated: dict, lang: str) -> str | None:
    """
    Returns an error message if `translated` (instructions_he or
    instructions_en, per `lang` -- "he" or "en") doesn't structurally
    mirror `instructions` -- same part-name keys (never translated keys
    of its own), and each part's steps_<lang> the same length as its
    primary-content steps. Returns None if valid.

    This invariant is what lets checklist progress (keyed by the
    pattern's own primary part name -- see UserPatternProgress's
    docstring and toggle_progress below) stay correct regardless of which
    language is displayed; see Pattern.instructions_he/instructions_en's
    docstrings in models.py for the full rationale. A mismatch here is a
    translation bug, not a legitimate structural edit -- reject it rather
    than silently accepting content that would desync from the checklist.
    """
    field = f"instructions_{lang}"
    steps_key = f"steps_{lang}"
    if not isinstance(translated, dict):
        return f"{field} must be an object keyed by part name."
    if set(translated.keys()) != set(instructions.keys()):
        return f"{field} must have exactly the same part names as instructions."
    for part, steps in instructions.items():
        entry = translated[part]
        if not isinstance(entry, dict):
            return f"{field}['{part}'] must be an object with heading_{lang}/{steps_key}."
        translated_steps = entry.get(steps_key)
        if not isinstance(translated_steps, list) or len(translated_steps) != len(steps):
            return f"{field}['{part}']['{steps_key}'] must have {len(steps)} entries."
    return None


def _existing_pattern_response(url: str, uploader_id: int):
    """If `url` is already a duplicate for this uploader (see
    Pattern.find_duplicate), the short-circuit response for /preview and
    /preview-upload alike: duplicate=True plus its id, so the frontend can
    offer "view the existing pattern" instead of a review form for content
    that would just fail to save later. Returns None otherwise."""
    existing = Pattern.find_duplicate(url, uploader_id)
    if not existing:
        return None
    return jsonify({
        "duplicate": True,
        "existing_pattern_id": existing.id,
        "draft": None,
    }), 200


def _shared_pattern_id(url: str, user_id: int) -> int | None:
    """The id of a pattern already shared with this user for this exact
    URL, if any -- used to warn (not block) at preview time. Deliberately
    separate from find_duplicate/_existing_pattern_response: a pattern
    someone else shared with you isn't "yours" by find_duplicate's rule
    (so you're still entitled to submit your own copy), and a share can
    be revoked at any time, so this is informational only."""
    shared = (
        Pattern.query.join(PatternShare, PatternShare.pattern_id == Pattern.id)
        .filter(PatternShare.user_id == user_id, Pattern.original_url == url)
        .first()
    )
    return shared.id if shared else None


@patterns_bp.route("/preview", methods=["POST"])
def preview_pattern():
    """
    Scrape `url` and return a draft for the user to review -- no DB write.
    ---
    tags: [Patterns]
    parameters:
      - in: body
        name: body
        required: true
        schema:
          type: object
          required: [url]
          properties:
            url: {type: string}
    responses:
      200:
        description: Either {duplicate:true, existing_pattern_id} or {duplicate:false, draft}
      400:
        description: url is required
      401:
        description: Not logged in
      502:
        description: The page couldn't be fetched/parsed (bot-detection, timeout, etc.)
    """
    user_id, error = _require_login()
    if error:
        return error

    url = (request.get_json(silent=True) or {}).get("url", "").strip()
    if not url:
        return jsonify({"error": "url is required", "code": "url_required"}), 400

    duplicate_response = _existing_pattern_response(url, user_id)
    if duplicate_response:
        return duplicate_response

    try:
        draft = scrape_pattern_from_url(url)
    except ScraperError as exc:
        # The exception text is for developers (it can name internal
        # addresses, HTTP statuses, Playwright internals) -- log it, and
        # give the user a fixed, friendly message instead. The frontend
        # localizes it via errors.scraper_error.
        current_app.logger.error("Scraping %s failed: %s", url, exc)
        return jsonify({
            "error": "We couldn't read that page automatically. Some sites block this - "
                     "try saving the page (or its PDF) and uploading it instead.",
            "code": "scraper_error",
        }), 502

    return jsonify({
        "duplicate": False,
        "existing_pattern_id": None,
        "already_shared_with_you": _shared_pattern_id(url, user_id),
        "draft": draft,
    }), 200


MAX_PATTERN_TEXT_CHARS = 50_000


def _optional_source_url(raw: str | None):
    """(url, error_response) for the optional source link on text/photo
    patterns -- blank is fine (a pattern from a book has none), anything
    else must be an http(s) URL so the attribution link works."""
    url = (raw or "").strip()
    if url and not url.lower().startswith(("http://", "https://")):
        return None, (jsonify({"error": "The source link must start with http:// or https://.", "code": "invalid_source_url"}), 400)
    return url, None


def _draft_response(draft: dict, url: str, user_id: int, page_photo: bytes | None = None):
    return jsonify({
        "duplicate": False,
        "existing_pattern_id": None,
        "already_shared_with_you": _shared_pattern_id(url, user_id) if url else None,
        "draft": draft,
        # A PDF's first page as a JPEG data URL, offered as the pattern's
        # photo on the review page -- see preview_pattern_from_upload.
        "photo": f"data:image/jpeg;base64,{base64.b64encode(page_photo).decode()}" if page_photo else None,
    }), 200


@patterns_bp.route("/preview-text", methods=["POST"])
def preview_pattern_from_text():
    """
    Turn pasted pattern text into a reviewable draft -- no DB write. Same
    response shape as /preview. `url` (the original source) is optional.
    ---
    tags: [Patterns]
    parameters:
      - in: body
        name: body
        required: true
        schema:
          type: object
          required: [text]
          properties:
            text: {type: string}
            url: {type: string}
    responses:
      200:
        description: Either {duplicate:true, existing_pattern_id} or {duplicate:false, draft}
      400:
        description: No text, text too long, or a source link that isn't http(s)
      401:
        description: Not logged in
    """
    user_id, error = _require_login()
    if error:
        return error

    data = request.get_json(silent=True) or {}
    text = (data.get("text") or "").strip()
    if not text:
        return jsonify({"error": "Paste the pattern's text first.", "code": "text_required"}), 400
    if len(text) > MAX_PATTERN_TEXT_CHARS:
        return jsonify({
            "error": f"That's too much text (max {MAX_PATTERN_TEXT_CHARS:,} characters).",
            "code": "text_too_long",
            "max_chars": MAX_PATTERN_TEXT_CHARS,
        }), 400
    url, error = _optional_source_url(data.get("url"))
    if error:
        return error
    if url:
        duplicate_response = _existing_pattern_response(url, user_id)
        if duplicate_response:
            return duplicate_response

    return _draft_response(parse_pattern_text(text, url or None), url, user_id)


@patterns_bp.route("/preview-photos", methods=["POST"])
@limiter.limit("20 per hour")
def preview_pattern_from_photos():
    """
    Read a pattern out of up to 5 photos (multipart `photos`, in page
    order) with the AI (Groq, falling back to Gemini) and return a
    reviewable draft -- no DB write. Same response shape as /preview.
    `url` (the original source) is optional. Rate-limited per IP since every call spends free-tier AI quota.
    ---
    tags: [Patterns]
    consumes: [multipart/form-data]
    parameters:
      - in: formData
        name: photos
        type: file
        required: true
      - in: formData
        name: url
        type: string
    responses:
      200:
        description: Either {duplicate:true, existing_pattern_id} or {duplicate:false, draft}
      400:
        description: No photos, too many, or a file that isn't an image
      401:
        description: Not logged in
      422:
        description: No readable pattern text in the photos
      502:
        description: The photos couldn't be read (no AI provider available)
    """
    user_id, error = _require_login()
    if error:
        return error

    files = [f for f in request.files.getlist("photos") if f and f.filename]
    if not files:
        return jsonify({"error": "Add at least one photo of the pattern.", "code": "photos_required"}), 400
    if len(files) > transcription.MAX_PHOTOS:
        return jsonify({
            "error": f"Up to {transcription.MAX_PHOTOS} photos at a time.",
            "code": "too_many_photos",
            "max_photos": transcription.MAX_PHOTOS,
        }), 400
    max_photos = translation.max_photos_at_once(transcription.MAX_PHOTOS)
    if len(files) > max_photos:
        return jsonify({
            "error": f"We can read up to {max_photos} photos at a time here. Remove some and try again.",
            "code": "too_many_photos_here",
            "max_photos": max_photos,
        }), 400
    url, error = _optional_source_url(request.form.get("url"))
    if error:
        return error
    if url:
        duplicate_response = _existing_pattern_response(url, user_id)
        if duplicate_response:
            return duplicate_response

    try:
        images = [photo.process_upload(f.read()) for f in files]
    except photo.PhotoError:
        return jsonify({"error": "One of those files isn't a photo we can read.", "code": "invalid_photo"}), 400

    try:
        text = transcription.transcribe_pattern_photos(images)
    except translation.TranslationError as exc:
        current_app.logger.error("Reading pattern photos failed: %s", exc)
        if isinstance(exc, translation.TooLongError):
            return jsonify({
                "error": "There's too much in those photos to read at once. Try fewer photos at a time.",
                "code": "photos_too_long",
            }), 422
        return jsonify({
            "error": "We couldn't read those photos right now. Please try again in a moment.",
            "code": "photo_read_error",
        }), 502
    if not text:
        return jsonify({
            "error": "We couldn't find pattern text in those photos.",
            "code": "photo_no_text",
        }), 422

    return _draft_response(parse_pattern_text(text, url or None), url, user_id)


@patterns_bp.route("/preview-upload", methods=["POST"])
def preview_pattern_from_upload():
    """
    Like /preview, but the page's content comes from a file the user
    uploaded instead of being fetched by the server -- either a saved
    HTML page or a PDF (e.g. a paid Etsy/Ravelry pattern distributed as a
    PDF, which Yarnboard has no way to "fetch" at all).

    This is also the fallback for sites whose bot-detection (e.g.
    Cloudflare's JS challenge -- see scraper.ScraperError messages) blocks
    Yarnboard's automatic fetch entirely: the user opens the page in their
    own browser, saves it, and uploads the saved HTML here. `url` is
    required for saved HTML and optional for a PDF (which often has no web
    page at all); when given it's used for dedup and attribution, exactly
    as in /preview -- only the content used for extraction is
    user-supplied instead of fetched by us.

    Which parser runs is decided by sniffing the file's own bytes (a
    `%PDF-` magic header), not by filename extension or the browser-
    supplied Content-Type -- both of those are just claims the client
    makes about the file, not verified facts about it.

    multipart/form-data body: `url` (text field), `html_file` (file field,
    despite the name also accepts a PDF).
    ---
    tags: [Patterns]
    consumes:
      - multipart/form-data
    parameters:
      - in: formData
        name: url
        type: string
        required: false
        description: Required for saved HTML, optional for a PDF
      - in: formData
        name: html_file
        type: file
        required: true
        description: A saved HTML page or a PDF (sniffed by content, not filename)
    responses:
      200:
        description: Either {duplicate:true, existing_pattern_id} or {duplicate:false, draft, photo} -- photo is a PDF's first page as a JPEG data URL, or null
      400:
        description: html_file missing, url missing for saved HTML, or url not http(s)
      401:
        description: Not logged in
      502:
        description: The file couldn't be parsed
    """
    user_id, error = _require_login()
    if error:
        return error

    uploaded = request.files.get("html_file")
    if not uploaded or not uploaded.filename:
        return jsonify({"error": "html_file is required", "code": "file_required"}), 400

    raw_bytes = uploaded.read()
    is_pdf = raw_bytes.startswith(b"%PDF-")

    # A saved web page needs the page's URL: that's where it came from,
    # and the only way to credit it and catch duplicates. A PDF often has
    # no page at all (a paid download, a file someone emailed), so its
    # link is optional -- like pasted text, submit_pattern then stores it
    # without one.
    url, url_error = _optional_source_url(request.form.get("url"))
    if url_error:
        return url_error
    if not url and not is_pdf:
        return jsonify({
            "error": "A saved web page needs the link it came from.",
            "code": "url_required",
        }), 400

    if url:
        duplicate_response = _existing_pattern_response(url, user_id)
        if duplicate_response:
            return duplicate_response

    try:
        if is_pdf:
            draft = parse_pattern_pdf(raw_bytes, url or None)
        else:
            html = raw_bytes.decode("utf-8", errors="replace")
            draft = parse_pattern_html(html, url)
    except ScraperError as exc:
        # See preview_pattern's identical case above.
        current_app.logger.error("Parsing an uploaded file for %s failed: %s", url or "(no link)", exc)
        return jsonify({
            "error": "We couldn't read that file. Make sure it's the saved pattern page "
                     "(HTML) or its PDF, and try again.",
            "code": "file_parse_error",
        }), 502

    # Pattern PDFs usually open with a picture of the finished piece, so
    # the first page is offered as the pattern's photo -- the review page
    # attaches it after saving (unless unticked), the same way a
    # photographed pattern's first photo is.
    page_photo = photo.pdf_first_page(raw_bytes) if is_pdf else None
    return _draft_response(draft, url, user_id, page_photo)


@patterns_bp.route("/submit", methods=["POST"])
def submit_pattern():
    """
    Save a user-reviewed draft as a new, private Pattern row -- the
    uploader publishes it to the community explicitly, later, via POST
    /<id>/publish; submitting never does that itself.

    Expects the (possibly hand-edited) fields the /preview draft contained,
    plus original_url. This is the only place a Pattern row gets created.
    ---
    tags: [Patterns]
    parameters:
      - in: body
        name: body
        required: true
        schema:
          type: object
          required: [title]
          properties:
            original_url: {type: string}
            title: {type: string}
            author: {type: string}
            difficulty: {type: string, enum: [beginner, easy, intermediate, advanced]}
            craft: {type: string, enum: [crochet, knitting, tunisian, other]}
            category: {type: string, enum: [clothing, headwear, accessories, amigurumi, blankets, home, bags, baby, other]}
            book: {type: string, maxLength: 200, description: The book the pattern comes from; blank clears it}
            materials: {type: string}
            abbreviations: {type: string}
            instructions: {type: object}
            photo_url: {type: string}
    responses:
      201:
        description: Pattern saved (private)
      400:
        description: title missing, or original_url not http(s)
      401:
        description: Not logged in
      409:
        description: A pattern from this URL already exists for this uploader (or is already public)
    """
    user_id, error = _require_login()
    if error:
        return error

    data = request.get_json(silent=True) or {}
    # Same rule as the preview routes: blank or http(s) only. This is the
    # route that stores the value, and the pattern page renders it as a
    # link -- a javascript: URL would run in the viewer's browser, and a
    # "manual:" value would pass for our own no-source placeholder.
    original_url, url_error = _optional_source_url(data.get("original_url"))
    if url_error:
        return url_error
    title = (data.get("title") or "").strip()
    if not title:
        return jsonify({
            "error": "title is required",
            "code": "missing_fields",
        }), 400
    # A pattern pasted as text or read from photos may have no source link
    # (a book, a handwritten card). original_url is still the dedup key and
    # NOT NULL, so give it a unique placeholder; to_dict reports
    # has_source_link=False and the UI hides the "on <site>" link.
    is_manual = not original_url
    if is_manual:
        original_url = f"{MANUAL_SOURCE_PREFIX}{uuid.uuid4()}"

    tags, tag_error = _tags_from(data)
    if tag_error:
        return jsonify({"error": tag_error, "code": "invalid_tag"}), 400

    if not is_manual and Pattern.find_duplicate(original_url, user_id):
        return jsonify({
            "error": "A pattern from this URL already exists.",
            "code": "pattern_already_exists",
        }), 409

    pattern = Pattern(
        original_url=original_url,
        title=title,
        author=(data.get("author") or None),
        source_site_name=None if is_manual else (data.get("source_site_name") or Pattern.derive_source_domain(original_url)),
        source_domain=None if is_manual else (data.get("source_domain") or Pattern.derive_source_domain(original_url)),
        materials=data.get("materials"),
        abbreviations=data.get("abbreviations"),
        instructions=data.get("instructions") or {},
        photo_url=(data.get("photo_url") or None),
        photo_source=("scraped" if data.get("photo_url") else None),
        uploader_id=user_id,
        **tags,
    )
    db.session.add(pattern)
    try:
        db.session.commit()
    except IntegrityError:
        # Race: another request inserted the same original_url between our
        # check above and this commit. The unique constraint caught it.
        db.session.rollback()
        return jsonify({
            "error": "A pattern from this URL already exists.",
            "code": "pattern_already_exists",
        }), 409

    return jsonify({
        "message": "Pattern saved. It's private until you publish it to the community.",
        "pattern": pattern.to_dict(current_user_id=user_id),
    }), 201


@patterns_bp.route("/<int:pattern_id>", methods=["PATCH"])
def edit_pattern(pattern_id):
    """
    Edit a published pattern. Admins can edit any pattern; everyone else
    only their own uploads (see _can_edit).

    Accepts title/author/materials/abbreviations/instructions -- anything
    else in the body (original_url, source_site_name, source_domain) is
    silently ignored rather than validated, since those fields must stay
    immutable for dedup and attribution integrity.

    If `instructions` actually changes (compared before reassigning, so
    this is a real content diff, not a self-comparison), bumps
    instructions_version and emails everyone with meaningful progress on
    this pattern (see _notify_progress_users) -- this is what the
    per-user staleness mechanism in UserPatternProgress keys off of.

    Optionally also accepts title_he/materials_he/abbreviations_he/
    instructions_he, and/or the exact same group suffixed _en instead --
    present only when the uploader/an admin is correcting an auto-
    translation (see POST /<id>/translate and /<id>/translate-to-english),
    never required, and independent of each other (a pattern can have
    either, both, or neither translation direction). Providing
    `instructions_he`/`instructions_en` (even as an explicit `{}`, e.g. to
    clear that translation) is what signals "this request is editing that
    translation"; omitting it entirely leaves any existing translation in
    that direction untouched. A translation edit sets
    translation_reviewed/translation_en_reviewed = True (an edit *is* the
    review) but deliberately does NOT bump instructions_version or notify
    anyone -- that mechanism is about the pattern's own primary content
    changing shape, not a translation correction.

    Translations follow the original: when title/materials/abbreviations/
    instructions change, every existing translation is reshaped to match
    (translation_sync.sync_translation) -- deleted lines and parts drop
    out, moved and renamed ones keep their translation, a line whose row
    type changed (step/heading/note) gets the new marker, and only new or
    changed lines are sent to the AI. That happens whether or not the
    request sends the translation; one that is sent may be shaped like the
    original before this edit (what the edit page loaded), and its
    corrections win over re-translating. Machine-translated lines mark the
    translation not reviewed.
    ---
    tags: [Patterns]
    parameters:
      - in: path
        name: pattern_id
        type: integer
        required: true
      - in: body
        name: body
        required: true
        schema:
          type: object
          required: [title]
          properties:
            title: {type: string}
            author: {type: string}
            difficulty: {type: string, enum: [beginner, easy, intermediate, advanced]}
            craft: {type: string, enum: [crochet, knitting, tunisian, other]}
            category: {type: string, enum: [clothing, headwear, accessories, amigurumi, blankets, home, bags, baby, other]}
            book: {type: string, maxLength: 200, description: The book the pattern comes from; blank clears it}
            materials: {type: string}
            abbreviations: {type: string}
            instructions: {type: object}
            title_he: {type: string}
            materials_he: {type: string}
            abbreviations_he: {type: string}
            instructions_he: {type: object}
            title_en: {type: string}
            materials_en: {type: string}
            abbreviations_en: {type: string}
            instructions_en: {type: object}
    responses:
      200:
        description: Pattern updated
      400:
        description: title missing, or instructions_he/instructions_en doesn't match instructions' structure
      401:
        description: Not logged in
      403:
        description: Not the uploader or an admin
      404:
        description: No such pattern
    """
    user_id, error = _require_login()
    if error:
        return error

    user = User.query.get(user_id)
    pattern = Pattern.query.get_or_404(pattern_id)
    if not _can_edit(user, pattern):
        return jsonify({
            "error": "You don't have permission to edit this pattern.",
            "code": "edit_forbidden",
        }), 403

    data = request.get_json(silent=True) or {}
    title = (data.get("title") or "").strip()
    if not title:
        return jsonify({"error": "title is required", "code": "title_required"}), 400

    tags, tag_error = _tags_from(data)
    if tag_error:
        return jsonify({"error": tag_error, "code": "invalid_tag"}), 400

    new_instructions = data.get("instructions") or {}
    instructions_changed = new_instructions != (pattern.instructions or {})

    old_content = {
        "title": pattern.title,
        "materials": pattern.materials,
        "abbreviations": pattern.abbreviations,
        "instructions": pattern.instructions or {},
    }
    new_content = {
        "title": title,
        "materials": data.get("materials"),
        "abbreviations": data.get("abbreviations"),
        "instructions": new_instructions,
    }
    original_changed = old_content != new_content

    # Per language: the translation to store, and whether it counts as
    # reviewed. A translation follows the original's edits (see
    # translation_sync) whether or not this request sends it.
    translation_updates: dict[str, tuple[dict, bool]] = {}
    # Per language: the lines still needing a translation afterwards.
    stale_updates: dict[str, dict | None] = {}
    stored_stale = pattern.translation_stale or {}
    for lang in ("he", "en"):
        key = f"instructions_{lang}"
        stored = None
        if getattr(pattern, f"title_{lang}") is not None:
            stored = {
                "title": getattr(pattern, f"title_{lang}"),
                "materials": getattr(pattern, f"materials_{lang}"),
                "abbreviations": getattr(pattern, f"abbreviations_{lang}"),
                "instructions": getattr(pattern, f"instructions_{lang}") or {},
            }
        reviewed_attr = "translation_reviewed" if lang == "he" else "translation_en_reviewed"

        if key in data:
            translated = data.get(key) or {}
            sent = {
                "title": (data.get(f"title_{lang}") or "").strip() or None,
                "materials": data.get(f"materials_{lang}"),
                "abbreviations": data.get(f"abbreviations_{lang}"),
                "instructions": translated,
            }
            # The edit page sends the translation as it was loaded -- shaped
            # like the original *before* this edit -- with any corrections.
            fits_old = stored is not None and (
                _validate_translated_instructions(old_content["instructions"], translated, lang) is None
            )
            if original_changed and fits_old:
                result = sync_translation(
                    lang, old_content, new_content, stored, edited=sent, stale=stored_stale.get(lang)
                )
                translation_updates[lang] = (_synced(result), not result.machine_lines)
                stale_updates[lang] = stale_to_dict(result.stale)
                continue
            validation_error = _validate_translated_instructions(new_instructions, translated, lang)
            if validation_error:
                # Raw message, not a fixed key -- see the scraper_error
                # cases above for the same reasoning (this text names the
                # specific part/step count that's wrong, generated
                # per-request).
                return jsonify({"error": validation_error, "code": "invalid_translation"}), 400
            translation_updates[lang] = (sent, True)
            # Lines the editor corrected themselves are done; if the
            # shape changed too, there's no telling which is which.
            stale_updates[lang] = (
                drop_corrected(stored_stale.get(lang), stored, sent, lang)
                if stored is not None and not original_changed else None
            )
        elif stored is not None and original_changed:
            result = sync_translation(lang, old_content, new_content, stored, stale=stored_stale.get(lang))
            reviewed = getattr(pattern, reviewed_attr) and not result.machine_lines
            translation_updates[lang] = (_synced(result), reviewed)
            stale_updates[lang] = stale_to_dict(result.stale)

    pattern.title = title
    pattern.author = data.get("author") or None
    for field, value in tags.items():
        setattr(pattern, field, value)
    pattern.materials = data.get("materials")
    pattern.abbreviations = data.get("abbreviations")
    pattern.instructions = new_instructions
    # SQLAlchemy checks Python equality before deciding a column actually
    # changed, and dict equality ignores key order -- reordering parts
    # without touching their content would otherwise be silently dropped
    # from the UPDATE (the in-memory object looks right, but the DB row
    # never gets the new order). flag_modified forces it through
    # regardless of whether the content is equal, same as toggle_progress
    # below does for completed_steps.
    flag_modified(pattern, "instructions")
    if instructions_changed:
        pattern.instructions_version += 1

    for lang, (content, reviewed) in translation_updates.items():
        setattr(pattern, f"title_{lang}", content["title"])
        setattr(pattern, f"materials_{lang}", content["materials"])
        setattr(pattern, f"abbreviations_{lang}", content["abbreviations"])
        setattr(pattern, f"instructions_{lang}", content["instructions"])
        flag_modified(pattern, f"instructions_{lang}")
        setattr(pattern, "translation_reviewed" if lang == "he" else "translation_en_reviewed", reviewed)
    if stale_updates:
        _set_stale(pattern, stale_updates)

    db.session.commit()

    if instructions_changed:
        _notify_progress_users(pattern, editor_user_id=user_id)

    return jsonify({
        "message": "Pattern updated.",
        "pattern": pattern.to_dict(current_user_id=user_id),
    }), 200


@patterns_bp.route("/<int:pattern_id>/publish", methods=["POST"])
def publish_pattern(pattern_id):
    """
    Make a private pattern community-visible. Reversible via
    POST /<id>/unpublish below. Same permission rule as managing sharing
    (_can_manage): the uploader or an admin, never anyone a pattern was
    merely shared with, even at edit level.

    No-ops if already public. Otherwise this is the one place a second
    public copy of the same URL gets rejected (see Pattern.find_duplicate
    -- the DB constraint alone only stops the *same* uploader from
    double-submitting, not two different uploaders each publishing their
    own private copy of the same source). Unpublishing frees the URL for
    someone else's already-submitted private copy to be published in turn
    -- see unpublish_pattern.
    """
    user_id, error = _require_login()
    if error:
        return error

    user = User.query.get(user_id)
    pattern = Pattern.query.get_or_404(pattern_id)
    if not _can_manage(user, pattern):
        return jsonify({
            "error": "You don't have permission to publish this pattern.",
            "code": "edit_forbidden",
        }), 403

    if pattern.is_public:
        return jsonify({
            "message": "Already public.",
            "pattern": pattern.to_dict(current_user_id=user_id),
        }), 200

    conflict = Pattern.query.filter(
        Pattern.original_url == pattern.original_url,
        Pattern.is_public.is_(True),
        Pattern.id != pattern.id,
    ).first()
    if conflict:
        return jsonify({
            "error": "A pattern from this URL is already public.",
            "code": "pattern_already_exists",
            "existing_pattern_id": conflict.id,
        }), 409

    pattern.is_public = True
    db.session.commit()

    return jsonify({
        "message": "Pattern published to the community.",
        "pattern": pattern.to_dict(current_user_id=user_id),
    }), 200


@patterns_bp.route("/<int:pattern_id>/unpublish", methods=["POST"])
def unpublish_pattern(pattern_id):
    """
    Reverse a previous publish, making the pattern private again. Same
    permission rule as publish (_can_manage). No-ops if already private.

    Freeing this URL is implicit, not something this route has to do
    explicitly: publish's conflict check only ever looks at rows that are
    *currently* public (Pattern.is_public.is_(True)), so the moment this
    row's is_public flips False, it simply stops being the thing any
    future publish check finds -- another uploader's own already-
    submitted private copy of the same URL can now be published.
    """
    user_id, error = _require_login()
    if error:
        return error

    user = User.query.get(user_id)
    pattern = Pattern.query.get_or_404(pattern_id)
    if not _can_manage(user, pattern):
        return jsonify({
            "error": "You don't have permission to unpublish this pattern.",
            "code": "edit_forbidden",
        }), 403

    if not pattern.is_public:
        return jsonify({
            "message": "Already private.",
            "pattern": pattern.to_dict(current_user_id=user_id),
        }), 200

    pattern.is_public = False
    db.session.commit()

    return jsonify({
        "message": "Pattern unpublished. It's private again.",
        "pattern": pattern.to_dict(current_user_id=user_id),
    }), 200


@patterns_bp.route("/<int:pattern_id>", methods=["DELETE"])
def delete_pattern(pattern_id):
    """
    Permanently delete a pattern -- uploader or an admin only
    (_can_manage), never an edit-level share. Cascades to its
    PatternShare grants and every UserPatternProgress row (including
    other users' progress, not just the deleter's), and drops it from
    everyone's saved list -- see Pattern.shares'/progress_entries'
    cascade="all, delete-orphan" in models.py. A StitchFiddleLink that
    previously imported this pattern has its imported_pattern_id merely
    nulled (nullable FK, no cascade) rather than being deleted itself, so
    the link remains and can be re-imported.
    """
    user_id, error = _require_login()
    if error:
        return error

    user = User.query.get(user_id)
    pattern = Pattern.query.get_or_404(pattern_id)
    if not _can_manage(user, pattern):
        return jsonify({
            "error": "You don't have permission to delete this pattern.",
            "code": "edit_forbidden",
        }), 403

    # No cascade does this one, and the database refuses to delete a pattern
    # a link still points to.
    StitchFiddleLink.query.filter_by(imported_pattern_id=pattern_id).update({"imported_pattern_id": None})
    Notification.query.filter(Notification.link.in_(offers.pattern_links([pattern_id]))).delete()
    db.session.delete(pattern)
    db.session.commit()

    return jsonify({"message": "Pattern deleted."}), 200


def _offer_to_answer(pattern_id: int):
    """(offer, None) or (None, error_response), with the pattern locked so
    that answers to its offers come one at a time."""
    user_id, error = _require_login()
    if error:
        return None, error
    offers.lock_patterns([pattern_id])
    offer = offers.open_offer(pattern_id, user_id)
    if not offer:
        return None, (jsonify({"error": "This offer has ended.", "code": "offer_not_found"}), 404)
    return offer, None


@patterns_bp.route("/<int:pattern_id>/offer", methods=["GET"])
def get_pattern_offer(pattern_id):
    """This user's open offer to keep a pattern whose uploader deleted
    their account (see offers.py): {take_over, expires_at}, or null."""
    user_id, error = _require_login()
    if error:
        return error
    offer = offers.open_offer(pattern_id, user_id)
    return jsonify(offer.to_dict() if offer else None), 200


@patterns_bp.route("/<int:pattern_id>/offer/accept", methods=["POST"])
def accept_pattern_offer(pattern_id):
    """Keep the pattern: a private copy of it, or for an admin's community
    offer the pattern itself, still public. Returns the pattern the user
    now owns. 409s if they already have one from the same source."""
    offer, error = _offer_to_answer(pattern_id)
    if error:
        return error
    user_id = offer.user_id
    try:
        pattern = offers.accept(offer)
    except offers.AlreadyHavePattern as exc:
        return jsonify({
            "error": "You already have a pattern from the same source.",
            "code": "offer_already_have",
            "existing_pattern_id": exc.pattern_id,
        }), 409
    return jsonify({"pattern": pattern.to_dict(current_user_id=user_id)}), 200


@patterns_bp.route("/<int:pattern_id>/offer", methods=["DELETE"])
def decline_pattern_offer(pattern_id):
    """Say no to the offer. The pattern is deleted once everyone it was
    offered to has answered."""
    offer, error = _offer_to_answer(pattern_id)
    if error:
        return error
    offers.decline(offer)
    return jsonify({"message": "Offer declined."}), 200


@patterns_bp.route("/<int:pattern_id>/shares", methods=["GET"])
def list_pattern_shares(pattern_id):
    """Everyone this pattern has been individually shared with. Same
    permission rule as editing -- only the uploader/an admin manages who
    else can see a private pattern.
    ---
    tags: [Patterns]
    parameters:
      - in: path
        name: pattern_id
        type: integer
        required: true
    responses:
      200:
        description: List of shares (id, user_id, username, created_at)
      401:
        description: Not logged in
      403:
        description: Not the uploader or an admin
      404:
        description: No such pattern
    """
    user_id, error = _require_login()
    if error:
        return error

    user = User.query.get(user_id)
    pattern = Pattern.query.get_or_404(pattern_id)
    if not _can_manage(user, pattern):
        return jsonify({
            "error": "You don't have permission to manage this pattern's sharing.",
            "code": "edit_forbidden",
        }), 403

    shares = PatternShare.query.filter_by(pattern_id=pattern_id).all()
    return jsonify([s.to_dict() for s in shares]), 200


@patterns_bp.route("/<int:pattern_id>/shares", methods=["POST"])
def share_pattern(pattern_id):
    """Grant one specific user (by exact username) view access to a
    pattern that isn't public. Idempotent -- sharing with someone who
    already has access just returns the current list.
    ---
    tags: [Patterns]
    parameters:
      - in: path
        name: pattern_id
        type: integer
        required: true
      - in: body
        name: body
        required: true
        schema:
          type: object
          required: [username]
          properties:
            username: {type: string}
    responses:
      201:
        description: Updated list of shares
      400:
        description: username missing, or is the pattern's own uploader
      401:
        description: Not logged in
      403:
        description: Not the uploader or an admin
      404:
        description: No such pattern, or no user with that username
    """
    user_id, error = _require_login()
    if error:
        return error

    user = User.query.get(user_id)
    pattern = Pattern.query.get_or_404(pattern_id)
    if not _can_manage(user, pattern):
        return jsonify({
            "error": "You don't have permission to manage this pattern's sharing.",
            "code": "edit_forbidden",
        }), 403

    data = request.get_json(silent=True) or {}
    username = (data.get("username") or "").strip()
    if not username:
        return jsonify({"error": "username is required", "code": "missing_fields"}), 400
    can_edit = bool(data.get("can_edit"))

    target = User.query.filter_by(username=username).first()
    if not target:
        # Raw message, not a fixed key -- names the specific username that
        # wasn't found, generated per-request like the scraper_error cases
        # elsewhere in this file.
        return jsonify({
            "error": f"No user found with username '{username}'.",
            "code": "share_user_not_found",
        }), 404
    if target.id == pattern.uploader_id:
        return jsonify({
            "error": "The uploader already has access to their own pattern.",
            "code": "cannot_share_with_uploader",
        }), 400

    if not PatternShare.query.filter_by(pattern_id=pattern_id, user_id=target.id).first():
        db.session.add(PatternShare(pattern_id=pattern_id, user_id=target.id, can_edit=can_edit))
        db.session.commit()

        create_in_app_notification(
            target, "pattern_shared",
            f"{user.username} shared \"{pattern.title}\" with you.",
            link=f"/pattern/{pattern.id}",
        )
        if is_enabled(target, "pattern_shared", "email"):
            try:
                send_pattern_shared_email(target.email, user.username, pattern)
            except Exception:
                current_app.logger.exception(
                    "Failed to send pattern-shared email to user %s for pattern %s",
                    target.id, pattern.id,
                )

    shares = PatternShare.query.filter_by(pattern_id=pattern_id).all()
    return jsonify([s.to_dict() for s in shares]), 201


@patterns_bp.route("/<int:pattern_id>/shares/<int:share_user_id>", methods=["PATCH"])
def update_pattern_share(pattern_id, share_user_id):
    """Change an existing share's permission level (view <-> edit) --
    the level isn't fixed at grant time, see PatternShare.can_edit's
    docstring. 404s if that user doesn't currently have a share (use
    POST .../shares to grant one in the first place)."""
    user_id, error = _require_login()
    if error:
        return error

    user = User.query.get(user_id)
    pattern = Pattern.query.get_or_404(pattern_id)
    if not _can_manage(user, pattern):
        return jsonify({
            "error": "You don't have permission to manage this pattern's sharing.",
            "code": "edit_forbidden",
        }), 403

    share = PatternShare.query.filter_by(pattern_id=pattern_id, user_id=share_user_id).first()
    if not share:
        return jsonify({"error": "No share found for that user.", "code": "share_not_found"}), 404

    data = request.get_json(silent=True) or {}
    if "can_edit" not in data:
        return jsonify({"error": "can_edit is required", "code": "missing_fields"}), 400
    share.can_edit = bool(data.get("can_edit"))
    db.session.commit()

    shares = PatternShare.query.filter_by(pattern_id=pattern_id).all()
    return jsonify([s.to_dict() for s in shares]), 200


@patterns_bp.route("/<int:pattern_id>/shares/<int:share_user_id>", methods=["DELETE"])
def unshare_pattern(pattern_id, share_user_id):
    """Revoke a previously-granted share. A no-op (not an error) if that
    user never had access -- same "removing something that's already
    absent is fine" convention as unsave_pattern below.
    ---
    tags: [Patterns]
    parameters:
      - in: path
        name: pattern_id
        type: integer
        required: true
      - in: path
        name: share_user_id
        type: integer
        required: true
    responses:
      200:
        description: Access removed (or was already absent)
      401:
        description: Not logged in
      403:
        description: Not the uploader or an admin
      404:
        description: No such pattern
    """
    user_id, error = _require_login()
    if error:
        return error

    user = User.query.get(user_id)
    pattern = Pattern.query.get_or_404(pattern_id)
    if not _can_manage(user, pattern):
        return jsonify({
            "error": "You don't have permission to manage this pattern's sharing.",
            "code": "edit_forbidden",
        }), 403

    PatternShare.query.filter_by(pattern_id=pattern_id, user_id=share_user_id).delete()
    db.session.commit()

    return jsonify({"message": "Access removed."}), 200


def _too_long_to_translate():
    return jsonify({
        "error": "This is too long to translate in one go. Try splitting the pattern into two shorter ones.",
        "code": "translation_too_long",
    }), 422


@patterns_bp.route("/<int:pattern_id>/translate", methods=["POST"])
def translate_pattern(pattern_id):
    """
    Auto-translate this pattern's content to Hebrew via the AI providers (see
    ../translation.py) and persist it as an unreviewed draft. No-ops
    (returns the pattern unchanged) if a translation already exists --
    translation happens once per pattern, never overwriting an existing
    one (including a human-reviewed one) on every request; to redo it, an
    uploader/admin edits the Hebrew fields directly via PATCH /<id>
    instead.

    Any logged-in user who can *view* this pattern can trigger this, not
    just its uploader -- translating doesn't change the pattern's
    authoritative English content, so it doesn't need the stricter
    _can_edit permission that editing/photo routes use. It does still
    need _can_view, though: without it, anyone could probe a private
    pattern's existence and burn an AI call on content they can't
    otherwise see.
    ---
    tags: [Patterns]
    parameters:
      - in: path
        name: pattern_id
        type: integer
        required: true
    responses:
      200:
        description: Translated (or already had a translation) -- pattern returned either way
      401:
        description: Not logged in
      404:
        description: No such pattern, or not visible to this user
      502:
        description: Translation call failed
    """
    user_id, error = _require_login()
    if error:
        return error

    user = User.query.get(user_id)
    pattern = Pattern.query.get_or_404(pattern_id)
    if not _can_view(user, pattern):
        return jsonify({"error": "Pattern not found.", "code": "pattern_not_found"}), 404

    if pattern.title_he:
        return jsonify({
            "message": "This pattern already has a Hebrew translation.",
            "pattern": pattern.to_dict(current_user_id=user_id),
        }), 200

    try:
        title_he, materials_he, abbreviations_he, instructions_he = (
            translation.translate_pattern_to_hebrew(
                pattern.title, pattern.materials, pattern.abbreviations,
                pattern.instructions or {},
            )
        )
    except translation.TranslationError as exc:
        # Details go to the server log, not the client: the message can
        # carry upstream (Groq or Gemini) error text.
        current_app.logger.error("Translating pattern %s failed: %s", pattern.id, exc)
        if isinstance(exc, translation.TooLongError):
            return _too_long_to_translate()
        return jsonify({
            "error": "We couldn't translate this pattern right now. Please try again in a moment.",
            "code": "translation_error",
        }), 502

    pattern.title_he = title_he
    pattern.materials_he = materials_he
    pattern.abbreviations_he = abbreviations_he
    pattern.instructions_he = instructions_he
    pattern.translation_reviewed = False
    _set_stale(pattern, {"he": None})
    db.session.commit()

    return jsonify({
        "message": "Pattern translated to Hebrew.",
        "pattern": pattern.to_dict(current_user_id=user_id),
    }), 200


@patterns_bp.route("/<int:pattern_id>/translate-to-english", methods=["POST"])
def translate_pattern_to_english(pattern_id):
    """
    The reverse of POST /<id>/translate: auto-translates this pattern's
    content to English instead of Hebrew, for a pattern whose *primary*
    content is itself Hebrew (a Hebrew-sourced pattern -- see scraper.py's
    Hebrew keyword support). Same rules as the Hebrew direction in every
    other respect: no-ops if an English translation already exists,
    same _can_view permission (translating doesn't touch the pattern's
    authoritative primary content), same "correct it via PATCH /<id>
    afterward" story.
    ---
    tags: [Patterns]
    parameters:
      - in: path
        name: pattern_id
        type: integer
        required: true
    responses:
      200:
        description: Translated (or already had an English translation) -- pattern returned either way
      401:
        description: Not logged in
      404:
        description: No such pattern, or not visible to this user
      502:
        description: Translation call failed
    """
    user_id, error = _require_login()
    if error:
        return error

    user = User.query.get(user_id)
    pattern = Pattern.query.get_or_404(pattern_id)
    if not _can_view(user, pattern):
        return jsonify({"error": "Pattern not found.", "code": "pattern_not_found"}), 404

    if pattern.title_en:
        return jsonify({
            "message": "This pattern already has an English translation.",
            "pattern": pattern.to_dict(current_user_id=user_id),
        }), 200

    try:
        title_en, materials_en, abbreviations_en, instructions_en = (
            translation.translate_pattern_to_english(
                pattern.title, pattern.materials, pattern.abbreviations,
                pattern.instructions or {},
            )
        )
    except translation.TranslationError as exc:
        # Details go to the server log, not the client: the message can
        # carry upstream (Groq or Gemini) error text.
        current_app.logger.error("Translating pattern %s failed: %s", pattern.id, exc)
        if isinstance(exc, translation.TooLongError):
            return _too_long_to_translate()
        return jsonify({
            "error": "We couldn't translate this pattern right now. Please try again in a moment.",
            "code": "translation_error",
        }), 502

    pattern.title_en = title_en
    pattern.materials_en = materials_en
    pattern.abbreviations_en = abbreviations_en
    pattern.instructions_en = instructions_en
    pattern.translation_en_reviewed = False
    _set_stale(pattern, {"en": None})
    db.session.commit()

    return jsonify({
        "message": "Pattern translated to English.",
        "pattern": pattern.to_dict(current_user_id=user_id),
    }), 200


RETRANSLATE_FIELDS = ("title", "materials", "abbreviations")


@patterns_bp.route("/<int:pattern_id>/retranslate", methods=["POST"])
@limiter.limit("30 per hour")
def retranslate_pattern(pattern_id):
    """
    Translate again only some lines of an existing translation: the lines
    an edit left untranslated (Pattern.translation_stale -- the AI didn't
    answer when the edit was saved), plus any whole parts or fields the
    editor asks for. Everything else in the translation stays as it is.
    The translation is marked not reviewed, since the AI wrote these lines.
    ---
    tags: [Patterns]
    parameters:
      - in: path
        name: pattern_id
        type: integer
        required: true
      - in: body
        name: body
        schema:
          type: object
          required: [lang]
          properties:
            lang: {type: string, enum: [he, en], description: Which translation}
            parts:
              type: array
              items: {type: string}
              description: Instruction parts (by their original name) to translate again in full
            fields:
              type: array
              items: {type: string, enum: [title, materials, abbreviations]}
    responses:
      200:
        description: Done -- the pattern, and how many lines were translated
      400:
        description: Bad lang, parts or fields, or no such translation
      403:
        description: Not allowed to edit this pattern
      502:
        description: The AI didn't answer; nothing changed
    """
    user_id, error = _require_login()
    if error:
        return error

    user = User.query.get(user_id)
    pattern = Pattern.query.get_or_404(pattern_id)
    if not _can_edit(user, pattern):
        return jsonify({
            "error": "You don't have permission to edit this pattern.",
            "code": "edit_forbidden",
        }), 403

    data = request.get_json(silent=True) or {}
    lang = data.get("lang")
    parts = data.get("parts") or []
    fields = data.get("fields") or []
    if lang not in ("he", "en"):
        return jsonify({"error": "lang must be he or en.", "code": "invalid_lang"}), 400
    if (
        not isinstance(parts, list) or not all(isinstance(p, str) for p in parts)
        or not isinstance(fields, list) or not all(f in RETRANSLATE_FIELDS for f in fields)
    ):
        return jsonify({"error": "parts and fields must be lists of names.", "code": "invalid_retranslate"}), 400
    if getattr(pattern, f"title_{lang}") is None:
        return jsonify({"error": "This pattern has no translation in that language.", "code": "no_translation"}), 400
    unknown = [p for p in parts if p not in (pattern.instructions or {})]
    if unknown:
        return jsonify({"error": f"No such part: {unknown[0]}", "code": "invalid_retranslate"}), 400

    original = {
        "title": pattern.title,
        "materials": pattern.materials,
        "abbreviations": pattern.abbreviations,
        "instructions": pattern.instructions or {},
    }
    current = {
        "title": getattr(pattern, f"title_{lang}"),
        "materials": getattr(pattern, f"materials_{lang}"),
        "abbreviations": getattr(pattern, f"abbreviations_{lang}"),
        "instructions": getattr(pattern, f"instructions_{lang}") or {},
    }
    try:
        content, stale, count = retranslate(
            lang, original, current, (pattern.translation_stale or {}).get(lang), parts, fields
        )
    except translation.TranslationError as exc:
        current_app.logger.error("Retranslating lines of pattern %s failed: %s", pattern.id, exc)
        if isinstance(exc, translation.TooLongError):
            return _too_long_to_translate()
        return jsonify({
            "error": "We couldn't translate these lines right now. Please try again in a moment.",
            "code": "translation_error",
        }), 502

    if count:
        setattr(pattern, f"title_{lang}", content["title"])
        setattr(pattern, f"materials_{lang}", content["materials"])
        setattr(pattern, f"abbreviations_{lang}", content["abbreviations"])
        setattr(pattern, f"instructions_{lang}", content["instructions"])
        flag_modified(pattern, f"instructions_{lang}")
        setattr(pattern, "translation_reviewed" if lang == "he" else "translation_en_reviewed", False)
    _set_stale(pattern, {lang: stale})
    db.session.commit()

    return jsonify({
        "message": f"Translated {count} lines.",
        "translated": count,
        "pattern": pattern.to_dict(current_user_id=user_id),
    }), 200


@patterns_bp.route("/<int:pattern_id>/photo", methods=["POST"])
def upload_pattern_photo(pattern_id):
    """
    Upload (or replace) the "photo of the finished object" on an already-
    published pattern -- works the same whether this pattern already had a
    scraped photo, a previously-uploaded one, or none at all. Same
    permission rule as editing the pattern's text (_can_edit): admins can
    do this on any pattern, everyone else only their own uploads.

    multipart/form-data body: `photo` (file field). The raw upload is
    capped tighter than the global MAX_CONTENT_LENGTH (see photo.py's
    MAX_UPLOAD_BYTES) so the error message is accurate for a photo
    specifically, then normalized (downscaled, re-encoded as JPEG,
    stripped of EXIF) by photo.process_upload before being stored --
    see that module's docstring for why.

    A successful upload always replaces any scraped photo_url this pattern
    had (photo_data takes priority in Pattern.to_dict) -- manual upload is
    meant to override, not layer behind, whatever scraping found.
    ---
    tags: [Patterns]
    consumes:
      - multipart/form-data
    parameters:
      - in: path
        name: pattern_id
        type: integer
        required: true
      - in: formData
        name: photo
        type: file
        required: true
    responses:
      200:
        description: Photo updated
      400:
        description: photo missing, too large, or not a valid image
      401:
        description: Not logged in
      403:
        description: Not the uploader or an admin
      404:
        description: No such pattern
    """
    user_id, error = _require_login()
    if error:
        return error

    user = User.query.get(user_id)
    pattern = Pattern.query.get_or_404(pattern_id)
    if not _can_edit(user, pattern):
        return jsonify({
            "error": "You don't have permission to edit this pattern.",
            "code": "edit_forbidden",
        }), 403

    uploaded = request.files.get("photo")
    if not uploaded or not uploaded.filename:
        return jsonify({"error": "photo is required", "code": "file_required"}), 400

    raw_bytes = uploaded.read()
    if len(raw_bytes) > photo.MAX_UPLOAD_BYTES:
        max_mb = photo.MAX_UPLOAD_BYTES // (1024 * 1024)
        # code alone isn't enough to localize this one -- the limit
        # (max_mb) is interpolated, so a translated string needs it too;
        # the frontend passes {max_mb} into the "file_too_large" key's
        # translation rather than just swapping in a fixed string.
        return jsonify({
            "error": f"That photo is too large (max {max_mb}MB).",
            "code": "file_too_large",
            "max_mb": max_mb,
        }), 400

    try:
        processed = photo.process_upload(raw_bytes)
    except photo.PhotoError as exc:
        return jsonify({"error": str(exc), "code": "photo_error"}), 400

    pattern.photo_data = processed
    pattern.photo_content_type = "image/jpeg"
    pattern.photo_source = "uploaded"
    pattern.photo_url = None
    db.session.commit()

    return jsonify({
        "message": "Photo updated.",
        "pattern": pattern.to_dict(current_user_id=user_id),
    }), 200


@patterns_bp.route("/<int:pattern_id>/photo", methods=["DELETE"])
def delete_pattern_photo(pattern_id):
    """
    Remove this pattern's photo entirely -- whether it came from scraping
    or a manual upload. Deliberately clears both sources rather than
    "falling back" to a previously-scraped photo_url after an uploaded one
    is removed -- that would be surprising; "remove the photo" should mean
    no photo, full stop. Same permission rule as upload/edit (_can_edit).
    ---
    tags: [Patterns]
    parameters:
      - in: path
        name: pattern_id
        type: integer
        required: true
    responses:
      200:
        description: Photo removed
      401:
        description: Not logged in
      403:
        description: Not the uploader or an admin
      404:
        description: No such pattern
    """
    user_id, error = _require_login()
    if error:
        return error

    user = User.query.get(user_id)
    pattern = Pattern.query.get_or_404(pattern_id)
    if not _can_edit(user, pattern):
        return jsonify({
            "error": "You don't have permission to edit this pattern.",
            "code": "edit_forbidden",
        }), 403

    pattern.photo_data = None
    pattern.photo_content_type = None
    pattern.photo_source = None
    pattern.photo_url = None
    db.session.commit()

    return jsonify({
        "message": "Photo removed.",
        "pattern": pattern.to_dict(current_user_id=user_id),
    }), 200


@patterns_bp.route("/<int:pattern_id>/photo", methods=["GET"])
def get_pattern_photo(pattern_id):
    """
    Stream a manually-uploaded photo's raw bytes. No login required for a
    *public* pattern -- same as its detail view (GET /<id>) -- but a
    private one gates on _can_view same as everywhere else, so a photo
    can't be fetched directly by URL to bypass the pattern's own
    visibility. Only ever the target of Pattern.to_dict()'s "photo_url"
    field when photo_data is actually set (a scraped photo_url points
    straight at the external source site instead, never through this
    route) -- so a 404 for a viewable pattern with no photo means the
    frontend is acting on stale data, not something to paper over by
    falling back to anything else.
    ---
    tags: [Patterns]
    produces:
      - image/jpeg
    parameters:
      - in: path
        name: pattern_id
        type: integer
        required: true
    responses:
      200:
        description: Raw image bytes
      404:
        description: No such pattern, not visible to this user, or it has no photo
    """
    user_id = get_current_user_id()
    pattern = Pattern.query.options(undefer(Pattern.photo_data)).filter_by(id=pattern_id).first_or_404()
    user = User.query.get(user_id) if user_id else None
    if not _can_view(user, pattern):
        return jsonify({"error": "Pattern not found.", "code": "pattern_not_found"}), 404
    if not pattern.photo_data:
        return jsonify({"error": "This pattern has no uploaded photo.", "code": "no_photo"}), 404

    return Response(pattern.photo_data, mimetype=pattern.photo_content_type or "image/jpeg")


def _notify_progress_users(pattern: Pattern, editor_user_id: int) -> None:
    """
    Notify (in-app and/or email, per each recipient's own
    notification_settings -- see notifications.py) everyone with
    meaningful checklist progress on `pattern` that it just changed.
    Called after instructions_version has already been bumped and
    committed. Best-effort per recipient -- one failed email send (bad
    address, Resend outage) is logged and skipped, never rolls back the
    edit or blocks the remaining recipients.
    """
    progress_rows = UserPatternProgress.query.filter_by(pattern_id=pattern.id).all()
    for progress in progress_rows:
        if progress.user_id == editor_user_id:
            continue  # no self-notification for your own edit
        if not progress.has_any_completed_step():
            continue  # stale-but-empty progress isn't real engagement

        recipient = progress.user
        create_in_app_notification(
            recipient, "pattern_updated",
            f"\"{pattern.title}\" has been updated -- your checklist progress on it was reset.",
            link=f"/pattern/{pattern.id}",
        )
        if not is_enabled(recipient, "pattern_updated", "email"):
            continue
        try:
            send_pattern_updated_email(recipient.email, pattern)
        except Exception:
            current_app.logger.exception(
                "Failed to send pattern-updated email to user %s for pattern %s",
                progress.user_id, pattern.id,
            )


@patterns_bp.route("/notifications", methods=["GET"])
def pattern_notifications():
    """
    Patterns the current user has meaningful, now-stale progress on --
    drives the in-app "this pattern changed" banner. Read-only: unlike
    /acknowledge-update, viewing this list doesn't clear anything.
    ---
    tags: [Patterns]
    responses:
      200:
        description: List of {id, title} for stale patterns
      401:
        description: Not logged in
    """
    user_id, error = _require_login()
    if error:
        return error

    stale = (
        db.session.query(Pattern, UserPatternProgress)
        .join(UserPatternProgress, UserPatternProgress.pattern_id == Pattern.id)
        .filter(
            UserPatternProgress.user_id == user_id,
            UserPatternProgress.pattern_version < Pattern.instructions_version,
        )
        .all()
    )
    return jsonify([
        {"id": pattern.id, "title": pattern.title}
        for pattern, progress in stale
        if progress.has_any_completed_step()
    ]), 200


@patterns_bp.route("/<int:pattern_id>/acknowledge-update", methods=["POST"])
def acknowledge_pattern_update(pattern_id):
    """
    Dismiss the "this pattern changed" banner for one pattern, clearing
    this user's now-stale checklist progress on it immediately (rather
    than waiting for their next checkbox click, see toggle_progress).

    Re-checks staleness before writing anything -- if it's not actually
    stale anymore (e.g. a duplicate call from a second browser tab that
    already lazily reset via toggle_progress), this is a no-op rather than
    wiping progress the user may have already re-entered.
    ---
    tags: [Patterns]
    parameters:
      - in: path
        name: pattern_id
        type: integer
        required: true
    responses:
      200:
        description: Acknowledged (no-op if not actually stale)
      401:
        description: Not logged in
      404:
        description: No such pattern
    """
    user_id, error = _require_login()
    if error:
        return error

    pattern = Pattern.query.get_or_404(pattern_id)
    progress = UserPatternProgress.query.filter_by(
        user_id=user_id, pattern_id=pattern_id
    ).first()

    if progress and progress.pattern_version < pattern.instructions_version:
        progress.completed_steps = {}
        progress.pattern_version = pattern.instructions_version
        # Dismissing the banner isn't working on the pattern: write the old
        # time back so onupdate doesn't move it up the "Last used" list.
        flag_modified(progress, "updated_at")
        db.session.commit()

    return jsonify({"message": "Acknowledged."}), 200


@patterns_bp.route("/mine", methods=["GET"])
def my_uploaded_patterns():
    """Patterns this user personally uploaded.
    ---
    tags: [Patterns]
    responses:
      200:
        description: This user's uploaded patterns (public and private)
      401:
        description: Not logged in
    """
    user_id, error = _require_login()
    if error:
        return error

    patterns = Pattern.query.filter_by(uploader_id=user_id).order_by(Pattern.created_at.desc()).all()
    return jsonify(Pattern.list_to_dicts(patterns, user_id)), 200


@patterns_bp.route("/saved", methods=["GET", "POST"])
def my_saved_patterns():
    """List this user's bookmarked community patterns, or bookmark a new one.
    ---
    tags: [Patterns]
    parameters:
      - in: body
        name: body
        required: false
        description: Only used for POST
        schema:
          type: object
          properties:
            pattern_id: {type: integer}
    responses:
      200:
        description: GET -- this user's saved patterns; POST -- confirmation message
      401:
        description: Not logged in
      404:
        description: (POST) No such pattern, or not visible to this user
    """
    user_id, error = _require_login()
    if error:
        return error
    user = User.query.get(user_id)

    if request.method == "POST":
        pattern_id = (request.get_json(silent=True) or {}).get("pattern_id")
        pattern = Pattern.query.get(pattern_id)
        if not pattern or not _can_view(user, pattern):
            return jsonify({"error": "Pattern not found", "code": "pattern_not_found"}), 404
        if pattern not in user.saved_patterns:
            user.saved_patterns.append(pattern)
            db.session.commit()
        return jsonify({"message": f"Pattern '{pattern.title}' saved."}), 200

    return jsonify(Pattern.list_to_dicts(user.saved_patterns, user_id)), 200


@patterns_bp.route("/saved/<int:pattern_id>", methods=["DELETE"])
def unsave_pattern(pattern_id):
    """Remove a pattern from this user's saved/bookmarked list.
    ---
    tags: [Patterns]
    parameters:
      - in: path
        name: pattern_id
        type: integer
        required: true
    responses:
      200:
        description: Removed (no-op if it wasn't saved)
      401:
        description: Not logged in
    """
    user_id, error = _require_login()
    if error:
        return error
    user = User.query.get(user_id)

    pattern = Pattern.query.get(pattern_id)
    if pattern and pattern in user.saved_patterns:
        user.saved_patterns.remove(pattern)
        db.session.commit()

    return jsonify({"message": "Pattern removed from saved list."}), 200


@patterns_bp.route("/community", methods=["GET"])
def community_patterns():
    """Published (is_public) patterns only, newest first. Public --
    unregistered visitors can browse the community library, same as a
    single pattern's detail view (get_pattern below); to_dict() already
    renders progress-free output when there's no logged-in user to look
    progress up for. Private and shared-but-not-public patterns never
    appear here regardless of viewer -- that's what /mine and
    /shared-with-me are for.

    `q` (optional) narrows the list to patterns whose title (in any
    language) or author contains it, case-insensitively -- the navbar's
    search box.
    ---
    tags: [Patterns]
    parameters:
      - in: query
        name: q
        type: string
        required: false
    responses:
      200:
        description: Public patterns (optionally matching q), newest first
    """
    user_id = get_current_user_id()

    query = _matching(Pattern.query.filter_by(is_public=True), request.args.get("q"))
    patterns = query.options(_with_uploader()).order_by(Pattern.created_at.desc()).all()
    return jsonify(Pattern.list_to_dicts(patterns, user_id)), 200


def _matching(query, search: str | None):
    """Narrow `query` to patterns whose title (in any language), author or
    book contains `search`, case-insensitively. No-op for an empty search."""
    search = (search or "").strip()
    if not search:
        return query
    # Escape LIKE wildcards so a search for "100%" means the text.
    escaped = search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    like = f"%{escaped}%"
    return query.filter(or_(
        Pattern.title.ilike(like, escape="\\"),
        Pattern.title_he.ilike(like, escape="\\"),
        Pattern.title_en.ilike(like, escape="\\"),
        Pattern.author.ilike(like, escape="\\"),
        Pattern.book.ilike(like, escape="\\"),
    ))


def _difficulty_rank():
    """Easiest first; untagged patterns after every tagged one."""
    order = PATTERN_TAGS["difficulty"]
    return case(
        {level: i for i, level in enumerate(order)},
        value=Pattern.difficulty,
        else_=len(order),
    )


# /library's `sort` values -> ORDER BY clauses (built per request).
_LIBRARY_SORTS = {
    "newest": lambda: (Pattern.created_at.desc(), Pattern.id.desc()),
    "oldest": lambda: (Pattern.created_at.asc(), Pattern.id.asc()),
    "title": lambda: (func.lower(Pattern.title).asc(), Pattern.id.asc()),
    "difficulty": lambda: (_difficulty_rank().asc(), Pattern.created_at.desc()),
}


@patterns_bp.route("/library", methods=["GET"])
def library_patterns():
    """Every pattern this viewer can open, newest first: public ones, plus
    -- when logged in -- their own uploads (public or private) and patterns
    shared with them. This is the one list behind the Patterns page and
    the navbar search, replacing the separate community / mine / saved /
    shared-with-me views (those endpoints stay for older clients).

    Admins get the same list as anyone else: other users' private
    patterns they could open as admins aren't part of their library.

    Each item adds three per-viewer fields to Pattern.to_dict():
      - access: "mine" (you uploaded it), "shared" (someone shared it with
        you) or "public" (in the community, not yours)
      - is_saved: whether it's in your saved list (always false for guests)
      - last_used_at: when you last ticked a step or marked a chart cell
        on it (ISO, UTC), or null -- see PatternViewer.last_used_at

    `q` (optional) narrows the list like /community's search;
    `difficulty`, `craft` and `category` (optional, one value each) keep
    only patterns with that tag, and `book` only patterns from that book
    (exact name, ignoring case and extra spaces -- the names
    /library/books lists). `sort` is newest (default), oldest,
    title (A-Z), or difficulty (easiest first, untagged last).
    ---
    tags: [Patterns]
    parameters:
      - in: query
        name: q
        type: string
        required: false
      - in: query
        name: difficulty
        type: string
        required: false
      - in: query
        name: craft
        type: string
        required: false
      - in: query
        name: category
        type: string
        required: false
      - in: query
        name: book
        type: string
        required: false
      - in: query
        name: sort
        type: string
        enum: [newest, oldest, title, difficulty]
        required: false
    responses:
      200:
        description: Patterns visible to this viewer, filtered and sorted
      400:
        description: Unknown tag value or sort
    """
    user_id = get_current_user_id()
    user = User.query.get(user_id) if user_id else None
    visible, shared_ids = _library_scope(user)
    saved_ids = {p.id for p in user.saved_patterns} if user else set()

    query = _matching(Pattern.query.filter(visible), request.args.get("q"))
    book = clean_book(request.args.get("book"))
    if book:
        query = query.filter(func.lower(Pattern.book) == book.lower())
    for field, allowed in PATTERN_TAGS.items():
        value = request.args.get(field)
        if not value:
            continue
        if value not in allowed:
            return jsonify({
                "error": f"{field} must be one of: {', '.join(allowed)}",
                "code": "invalid_tag",
            }), 400
        query = query.filter(getattr(Pattern, field) == value)

    sort = request.args.get("sort") or "newest"
    if sort not in _LIBRARY_SORTS:
        return jsonify({
            "error": f"sort must be one of: {', '.join(_LIBRARY_SORTS)}",
            "code": "invalid_sort",
        }), 400
    patterns = query.options(_with_uploader()).order_by(*_LIBRARY_SORTS[sort]()).all()

    viewer = PatternViewer(user_id, patterns)

    def item(pattern: Pattern, data: dict) -> dict:
        if user and pattern.uploader_id == user.id:
            data["access"] = "mine"
        elif pattern.id in shared_ids:
            data["access"] = "shared"
        else:
            data["access"] = "public"
        data["is_saved"] = pattern.id in saved_ids
        last_used_at = viewer.last_used_at(pattern)
        data["last_used_at"] = last_used_at.isoformat() if last_used_at else None
        return data

    dicts = Pattern.list_to_dicts(patterns, user_id, viewer=viewer)
    return jsonify([item(p, data) for p, data in zip(patterns, dicts)]), 200


def _library_scope(user: User | None):
    """(filter, shared pattern ids) for the patterns in this viewer's
    library: public ones, plus -- when logged in -- their own uploads and
    patterns shared with them."""
    visible = Pattern.is_public.is_(True)
    shared_ids: set[int] = set()
    if user:
        shared_ids = {
            share.pattern_id for share in PatternShare.query.filter_by(user_id=user.id).all()
        }
        visible = or_(visible, Pattern.uploader_id == user.id, Pattern.id.in_(shared_ids))
    return visible, shared_ids


@patterns_bp.route("/library/books", methods=["GET"])
def library_books():
    """The books that patterns in this viewer's library come from (see
    /library), A-Z, each once -- the choices for the Patterns page's book
    filter. Names that differ only in case count as one book, shown the
    way it was first entered.
    ---
    tags: [Patterns]
    responses:
      200:
        description: Book names, sorted
        schema:
          type: array
          items: {type: string}
    """
    user_id = get_current_user_id()
    user = User.query.get(user_id) if user_id else None
    visible, _ = _library_scope(user)
    rows = (
        Pattern.query.filter(visible, Pattern.book.isnot(None))
        .order_by(Pattern.created_at.asc(), Pattern.id.asc())
        .with_entities(Pattern.book)
        .all()
    )
    books: dict[str, str] = {}
    for (name,) in rows:
        books.setdefault(name.lower(), name)
    return jsonify(sorted(books.values(), key=str.lower)), 200


@patterns_bp.route("/shared-with-me", methods=["GET"])
def shared_with_me():
    """Patterns someone else explicitly shared with the current user (see
    PatternShare) -- distinct from /mine (your own uploads) and /saved
    (your bookmarks, which only ever contains patterns you could already
    see).
    ---
    tags: [Patterns]
    responses:
      200:
        description: Patterns explicitly shared with this user
      401:
        description: Not logged in
    """
    user_id, error = _require_login()
    if error:
        return error

    pattern_ids = [
        share.pattern_id for share in PatternShare.query.filter_by(user_id=user_id).all()
    ]
    patterns = (
        Pattern.query.options(_with_uploader()).filter(Pattern.id.in_(pattern_ids))
        .order_by(Pattern.created_at.desc())
        .all()
    )
    return jsonify(Pattern.list_to_dicts(patterns, user_id)), 200


@patterns_bp.route("/<int:pattern_id>", methods=["GET"])
def get_pattern(pattern_id):
    """A single pattern's full detail, including this viewer's checklist
    progress if they're logged in. 404s (not 403) if this viewer can't
    see it (see _can_view) -- a private pattern's existence isn't itself
    revealed to someone without access.
    ---
    tags: [Patterns]
    parameters:
      - in: path
        name: pattern_id
        type: integer
        required: true
    responses:
      200:
        description: Full pattern detail
      404:
        description: No such pattern, or not visible to this viewer
    """
    user_id = get_current_user_id()
    pattern = Pattern.query.get_or_404(pattern_id)
    user = User.query.get(user_id) if user_id else None
    if not _can_view(user, pattern):
        return jsonify({"error": "Pattern not found.", "code": "pattern_not_found"}), 404
    return jsonify(pattern.to_dict(current_user_id=user_id)), 200


@patterns_bp.route("/<int:pattern_id>/progress", methods=["PATCH"])
def toggle_progress(pattern_id):
    """
    Flip a single checklist step for the current user only.

    Body: {"part": <part name>, "index": <step index within that part>,
    "completed": <bool>}. Get-or-creates this user's UserPatternProgress
    row for the pattern, then mutates completed_steps[part][index]. Because
    completed_steps is a JSON column, SQLAlchemy can't see in-place mutation
    of the nested dict/list on its own -- flag_modified tells it to persist
    the change on commit (without it, the UPDATE would silently be a no-op).

    A new row is stamped with the pattern's *current* instructions_version
    (never left at the column default) -- otherwise a pattern edited
    several times before this user's first-ever checkbox click would look
    falsely stale immediately. An existing row that IS stale (the pattern
    was edited since this user last touched it) is wiped before the new
    toggle is applied -- this is the lazy per-user reset described in
    UserPatternProgress's docstring, triggered by real interaction rather
    than a bulk operation at edit time.
    ---
    tags: [Patterns]
    parameters:
      - in: path
        name: pattern_id
        type: integer
        required: true
      - in: body
        name: body
        required: true
        schema:
          type: object
          required: [part, index, completed]
          properties:
            part: {type: string}
            index: {type: integer}
            completed: {type: boolean}
    responses:
      200:
        description: Progress updated
      400:
        description: That checklist step doesn't exist
      401:
        description: Not logged in
      404:
        description: No such pattern, or not visible to this user
    """
    user_id, error = _require_login()
    if error:
        return error

    user = User.query.get(user_id)
    pattern = Pattern.query.get_or_404(pattern_id)
    if not _can_view(user, pattern):
        return jsonify({"error": "Pattern not found.", "code": "pattern_not_found"}), 404

    data = request.get_json(silent=True) or {}
    part = data.get("part")
    index = data.get("index")
    completed = bool(data.get("completed"))

    if part is None or index is None or part not in (pattern.instructions or {}):
        return jsonify({
            "error": "part and index must reference a valid step",
            "code": "invalid_progress_step",
        }), 400

    step_count = len(pattern.instructions[part])
    if not isinstance(index, int) or not (0 <= index < step_count):
        return jsonify({
            "error": "index out of range for this part",
            "code": "invalid_progress_step",
        }), 400

    progress = UserPatternProgress.query.filter_by(
        user_id=user_id, pattern_id=pattern_id
    ).first()
    if progress is None:
        progress = UserPatternProgress(
            user_id=user_id,
            pattern_id=pattern_id,
            completed_steps={},
            pattern_version=pattern.instructions_version,
        )
        db.session.add(progress)
    elif progress.pattern_version < pattern.instructions_version:
        progress.completed_steps = {}
        progress.pattern_version = pattern.instructions_version

    flags = progress.completed_steps.get(part) or [False] * step_count
    # Pad defensively in case the part's step count differs from what's
    # already recorded (shouldn't normally happen now that stale rows are
    # wiped above, but cheap to guard against regardless).
    if len(flags) < step_count:
        flags = flags + [False] * (step_count - len(flags))
    flags[index] = completed

    progress.completed_steps[part] = flags
    flag_modified(progress, "completed_steps")
    db.session.commit()

    return jsonify({"completed_steps": progress.completed_steps}), 200


@patterns_bp.route("/<int:pattern_id>/chart-marks", methods=["PUT"])
def save_chart_marks(pattern_id):
    """
    Replace the current user's marked cells on this pattern's chart grid
    (see UserChartProgress). The whole set is sent each time rather than
    one cell at a time, since a drag marks many cells at once; an empty
    list clears every mark.

    Body: {"marked_cells": [<row-major cell index>, ...], "grid_shape":
    "<columns>x<rows>"}. Duplicates are dropped and the list is stored
    sorted. `grid_shape` is the chart size the marks were made on: if the
    chart has since been resized (a Stitch Fiddle refresh), the save is
    refused with 409 rather than storing indices that now point at other
    cells. It's optional, for callers that don't send it.
    ---
    tags: [Patterns]
    parameters:
      - in: path
        name: pattern_id
        type: integer
        required: true
      - in: body
        name: body
        required: true
        schema:
          type: object
          required: [marked_cells]
          properties:
            marked_cells:
              type: array
              items: {type: integer}
            grid_shape: {type: string}
    responses:
      200:
        description: Marks saved; returns the stored list
      400:
        description: The pattern has no chart, or a cell index is invalid
      401:
        description: Not logged in
      404:
        description: No such pattern, or not visible to this user
      409:
        description: The chart was resized since these marks were made
    """
    user_id, error = _require_login()
    if error:
        return error

    user = User.query.get(user_id)
    pattern = Pattern.query.get_or_404(pattern_id)
    if not _can_view(user, pattern):
        return jsonify({"error": "Pattern not found.", "code": "pattern_not_found"}), 404
    if not pattern.chart_grid_data:
        return jsonify({"error": "This pattern has no chart.", "code": "no_chart"}), 400

    data = request.get_json(silent=True) or {}
    shape = data.get("grid_shape")
    if shape is not None and shape != pattern.chart_grid_shape:
        return jsonify({
            "error": "This chart has changed size since these marks were made. Reload the page.",
            "code": "chart_resized",
        }), 409
    cells = data.get("marked_cells")
    cell_count = len(pattern.chart_grid_data)
    if not isinstance(cells, list) or not all(
        isinstance(cell, int) and not isinstance(cell, bool) and 0 <= cell < cell_count for cell in cells
    ):
        return jsonify({
            "error": f"marked_cells must be a list of cell indices from 0 to {cell_count - 1}.",
            "code": "invalid_chart_marks",
        }), 400
    marked = sorted(set(cells))

    row = UserChartProgress.query.filter_by(user_id=user_id, pattern_id=pattern_id).first()
    if row is None:
        row = UserChartProgress(user_id=user_id, pattern_id=pattern_id)
        db.session.add(row)
    row.marked_cells = marked
    row.grid_shape = pattern.chart_grid_shape
    flag_modified(row, "marked_cells")
    db.session.commit()

    return jsonify({"marked_cells": marked}), 200

@patterns_bp.route("/<int:pattern_id>/progress", methods=["DELETE"])
def clear_progress(pattern_id):
    """
    Uncheck every checklist step on this pattern for the current user only.
    ---
    tags: [Patterns]
    parameters:
      - in: path
        name: pattern_id
        type: integer
        required: true
    responses:
      200:
        description: Progress cleared
      401:
        description: Not logged in
      404:
        description: No such pattern, or not visible to this user
    """
    user_id, error = _require_login()
    if error:
        return error

    user = User.query.get(user_id)
    pattern = Pattern.query.get_or_404(pattern_id)
    if not _can_view(user, pattern):
        return jsonify({"error": "Pattern not found.", "code": "pattern_not_found"}), 404

    progress = UserPatternProgress.query.filter_by(
        user_id=user_id, pattern_id=pattern_id
    ).first()
    if progress is not None:
        progress.completed_steps = {}
        progress.pattern_version = pattern.instructions_version
        db.session.commit()

    return jsonify({"completed_steps": {}}), 200
