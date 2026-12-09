"""
The weekly product update, drafted by AI from what reached production.

A scheduled GitHub Action (.github/workflows/weekly-newsletter.yml) lists
the pull requests merged into `main` since the newest update on the
Updates page and posts them to POST /api/newsletter/weekly/draft; this
module turns them into an update in the house style -- a short title and
one plain-language line per change, each starting with an icon tag (see
email.UPDATE_ICON_EMOJI), English lines first and the same lines in Hebrew
after a blank line. Internal-only work (tests, CI, deploys, refactors)
is left out; a week with nothing a user would notice gets no update.
"""

from datetime import datetime, timezone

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
        "properties": {"change": {"type": "STRING"}, "icon": {"type": "STRING"}, "text": {"type": "STRING"}},
        "required": ["change", "icon", "text"],
    },
}
_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        # Asked for first, so the model sorts each change before writing.
        "internal": {"type": "ARRAY", "items": {"type": "STRING"}},
        "title": {"type": "STRING"},
        "items_en": _ITEMS,
        "items_he": _ITEMS,
    },
    "required": ["internal", "title", "items_en", "items_he"],
}

_PROMPT = """\
You write the weekly "What's new" update for Yarnboard, a website where \
people save knitting and crochet patterns as checklists, import Stitch \
Fiddle charts, share patterns and use the site in English or Hebrew.

Below are the numbered changes (pull requests) that went live this week. \
Write the update for ordinary users:
- "internal": first, the numbers of the changes users can't see -- \
tests and test screenshots, CI, deploys, code clean-up, logging, \
developer tools, documentation. These get no line at all.
- "items_en": go through the changes one by one. Every change a user \
would notice -- new features and fixes alike -- gets exactly one line \
saying what the user can now do or what works better, not how it was \
built. At most {max_items} lines, most important first. Each line is one \
short, plain sentence (under 12 words), no technical words (no "API", \
"PR", "backend", "endpoint", "refactor", "tags").
- Security or reliability work on the server gets at most one plain line \
like "Behind-the-scenes security improvements." -- never suggest users' \
own data or keys were at risk.
- If every change is internal, return empty lists.
- "change": the number of the change the line is about.
- "icon": the best fitting name from this list only: {icons}.
- "items_he": the same lines in natural Hebrew, same order, same icons.
- "title": a short English title for the whole update (under 50 \
characters), naming the main changes.

Changes:
{changes}
"""


def draft_weekly_update(changes: list[dict], today: datetime | None = None) -> dict | None:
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
    )
    # Enforced here too: the model sometimes lists a change as internal
    # and still writes a line for it.
    internal = {str(n).strip().strip(".") for n in answer.get("internal") or []}
    english = _lines(answer.get("items_en"), internal)
    hebrew = _lines(answer.get("items_he"), internal)
    if not english:
        return None
    day = (today or datetime.now(timezone.utc)).strftime("%d/%m/%y")
    title = " ".join((answer.get("title") or "What's new").split())[:60]
    body = "\n".join(english) + ("\n\n" + "\n".join(hebrew) if hebrew else "")
    return {"subject": f"{day} · {title}", "body": body}


def _lines(items, internal: set[str]) -> list[str]:
    """`[icon] text` lines, dropping empty text. An icon that isn't in the
    list becomes DEFAULT_ICON: the Updates page only draws icons when every
    line of a paragraph has one."""
    lines = []
    for item in items or []:
        if not isinstance(item, dict) or str(item.get("change", "")).strip().strip(".") in internal:
            continue
        text = " ".join(str(item.get("text") or "").split())
        if not text:
            continue
        icon = str(item.get("icon") or "").strip().lower()
        lines.append(f"[{icon if icon in UPDATE_ICON_EMOJI else DEFAULT_ICON}] {text}")
    return lines[:MAX_ITEMS]
