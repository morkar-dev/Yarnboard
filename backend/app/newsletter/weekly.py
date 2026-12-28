"""
The weekly product update, drafted by AI from what reached production.

A scheduled GitHub Action (.github/workflows/weekly-newsletter.yml) lists
the pull requests merged into `main` since the newest update on the
Updates page and posts them to POST /api/newsletter/weekly/draft; this
module turns them into an update in the house style: a friendly letter
with a greeting, one short section per change -- an icon tag (see
email.UPDATE_ICON_EMOJI) and a heading on the first line, a sentence or
two on what it means for the reader below it -- and a closing line, in
English and then in Hebrew, signed once at the end. Internal-only work
(tests, CI, deploys, refactors) is left out; a week with nothing a user
would notice gets no update. The reviewer adds anything the changes
can't tell, such as what's coming next, before it goes out.
"""

from .. import translation
from ..email import UPDATE_ICON_EMOJI

MAX_CHANGES = 40
MAX_CHANGE_TEXT = 1500
MAX_ITEMS = 6
DEFAULT_ICON = "note"

_ITEMS = {
    "type": "ARRAY",
    "items": {
        "type": "OBJECT",
        "properties": {
            "change": {"type": "INTEGER"},
            "icon": {"type": "STRING"},
            "heading": {"type": "STRING"},
            "text": {"type": "STRING"},
        },
        "required": ["change", "icon", "heading", "text"],
    },
}
_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        # Asked for first, so the model sorts each change before writing.
        # Numbers, as the model writes them (strict JSON output rejects a
        # number where the schema says string).
        "internal": {"type": "ARRAY", "items": {"type": "INTEGER"}},
        "title": {"type": "STRING"},
        "items_en": _ITEMS,
        "items_he": _ITEMS,
    },
    "required": ["internal", "title", "items_en", "items_he"],
}

# The fixed parts of the letter, around the AI-written sections. The
# Hebrew speaks to readers in the feminine plural, as the site does.
_OPENING = {
    "en": "Hi lovely crafters,\n\nHere's what's new on Yarnboard this week:",
    "he": "היי סורגות יקרות,\n\nהנה מה שנוסף ל-Yarnboard השבוע:",
}
_CLOSING = {
    "en": "Is there something you'd like to see on the site? I'd love to hear from you, just write to me 💛",
    "he": "יש משהו שהייתן רוצות לראות באתר? אשמח לשמוע, פשוט תכתבו לי 💛",
}
SIGNATURE = "מור / Mor\nyarnboard.net"
SUBJECT_PREFIX = "What's new on Yarnboard: "

_PROMPT = """\
You write the weekly "What's new" update for Yarnboard, a website where \
people save knitting and crochet patterns as checklists, import Stitch \
Fiddle charts, share patterns and use the site in English or Hebrew.

Below are the numbered changes (pull requests) that went live this week. \
Write the update for ordinary users:
- "internal": first, the numbers of the changes users can't see -- \
tests and test screenshots, CI, deploys, code clean-up, logging, \
developer tools, documentation -- and anything only the site's admins \
see: admin pages and this update's own drafting, review and sending \
(e.g. "Email the weekly update as a draft before it goes out" is \
internal). These get no item at all.
- "items_en": go through the changes one by one. Every change a user \
would notice -- new features and fixes alike -- gets exactly one item, \
most important first, at most {max_items} items. Write like a friendly \
maker telling her readers about her site, warm and plain, no technical \
words (no "API", "PR", "backend", "endpoint", "refactor", "schema").
  - "heading": a short heading naming the change (2-6 words), like \
"Mark your place on charts" or "Hebrew PDFs read the right way". No \
full stop.
  - "text": one or two short sentences (under 40 words in all) for the \
reader, saying "you": what she can now do or what works better and why \
it helps -- how to use it if that's not obvious. Not how it was built. \
Only what the change says it does: never promise speed, smoothness or \
other effects it doesn't mention. \
A question opening is welcome where it fits ("Updated your chart on \
Stitch Fiddle? One button brings the new version in.").
- Security or reliability work on the server gets at most one item, like \
heading "Behind-the-scenes improvements" and a plain line that the site \
is safer and steadier -- never the words "security advisory", \
"vulnerability" or "high-severity", and never suggest users' own data \
or keys were at risk.
- No web addresses or page paths (not "/patterns"): name the page \
("the Patterns page").
- If every change is internal, return empty lists.
- "change": the number of the change the line is about.
- "icon": the name from this list that best pictures the item: {icons}. \
(text: translation or wording; shield or lock: security; grid: patterns \
and charts; link: sources and links.)
- "items_he": the same items in natural, warm Hebrew -- written for \
Hebrew readers, not translated word for word -- same order, same icons. \
Speak to the readers in the feminine plural (אתן: "עכשיו אפשר לסמן", \
"עדכנתן את התרשים?", "מבטלות את הסימון"). Keep crochet and knitting \
terms as Israeli crocheters say them: a pattern is "דוגמית" (plural \
"דוגמיות"), never "תבנית"; a chart is "תרשים"; a stitch is "עין".
- "title": a short English title for the whole update (under 45 \
characters), naming the main one or two changes, like "Chart marking \
and better PDFs".

Changes:
{changes}
"""


def draft_weekly_update(changes: list[dict]) -> dict | None:
    """{subject, body} for `changes` ([{title, body}] from the merged pull
    requests), or None when nothing in them is worth telling users about.
    Raises translation.TranslationError when no AI provider answers."""
    titled = [c for c in changes[:MAX_CHANGES] if (c.get("title") or "").strip()]
    listed = "\n\n".join(
        f"{i}. {c['title'].strip()}\n{(c.get('body') or '').strip()[:MAX_CHANGE_TEXT]}"
        for i, c in enumerate(titled, start=1)
    )
    if not listed:
        return None
    answer = translation._call_model(
        _PROMPT.format(max_items=MAX_ITEMS, icons=", ".join(sorted(UPDATE_ICON_EMOJI)), changes=listed),
        schema=_SCHEMA,
        for_visitor=False,  # our own release notes, no user content
    )
    # Enforced here too: the model sometimes lists a change as internal
    # and still writes a line for it.
    internal = {str(n).strip().strip(".") for n in answer.get("internal") or []}
    english = _lines(answer.get("items_en"), internal)
    hebrew = _lines(answer.get("items_he"), internal)
    if not english:
        return None
    title = " ".join((answer.get("title") or "").split())[:60]
    subject = f"{SUBJECT_PREFIX}{title} 🧶" if title else "What's new on Yarnboard 🧶"
    letters = [_letter("en", english)] + ([_letter("he", hebrew)] if hebrew else [])
    return {"subject": subject, "body": "\n\n".join(letters + [SIGNATURE])}


def _letter(language: str, sections: list[str]) -> str:
    return "\n\n".join([_OPENING[language], *sections, _CLOSING[language]])


def _lines(items, internal: set[str]) -> list[str]:
    """One section per item: `[icon] heading` and the text on the line
    below (just `[icon] text` when there's no heading), dropping empty
    text. An icon that isn't in the list becomes DEFAULT_ICON, so every
    section gets its icon drawn."""
    lines = []
    for item in items or []:
        if not isinstance(item, dict) or str(item.get("change", "")).strip().strip(".") in internal:
            continue
        text = " ".join(str(item.get("text") or "").split())
        if not text:
            continue
        icon = str(item.get("icon") or "").strip().lower()
        tag = f"[{icon if icon in UPDATE_ICON_EMOJI else DEFAULT_ICON}]"
        heading = " ".join(str(item.get("heading") or "").split()).rstrip(".")
        lines.append(f"{tag} {heading}\n{text}" if heading else f"{tag} {text}")
    return lines[:MAX_ITEMS]
