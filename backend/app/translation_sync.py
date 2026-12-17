"""
Keep a pattern's translations in step with its original when the original
is edited (see edit_pattern in patterns/routes.py).

A translation mirrors the original line for line: the same instruction
parts (keyed by the original's part names), the same number of steps in
each, and the same materials/abbreviations lines -- the page pairs each
translated line with its original by position. So when the original
changes shape, the translation has to change the same way, or the page
shows the wrong translation next to a step (or none at all).

sync_translation works out what happened to each original line by
matching the old original against the new one:

  - unchanged lines keep their translation, wherever they moved to;
  - deleted lines and parts lose theirs;
  - a part that was renamed keeps its steps' translations;
  - a line whose row type changed (step <-> "## heading" <-> "> note") but
    whose text didn't keeps its translation, with the new marker;
  - new and edited lines need translating -- they're collected and sent to
    the AI in one call (translation.translate_lines). If that fails, an
    edited line keeps its old translation and a new one shows the
    original's text, and the translation is marked not reviewed.

Lines left like that are "stale": SyncResult.stale lists where they are,
and edit_pattern stores it (Pattern.translation_stale) so they can be
translated later (retranslate below, POST /api/patterns/<id>/retranslate).
A stale line stays stale through later edits -- moved along with its
line -- until it's translated, or the editor corrects it themselves.

A translated line always gets its original line's row-type marker, so a
heading stays a heading in every language.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from . import translation

logger = logging.getLogger(__name__)

# Row-type markers, as utils/patternText.tsx reads them: "# ".."###### "
# for a heading, "> " for a note. Anything else is a plain step.
_MARKER = re.compile(r"^(#{1,6}\s+|>\s?)")


def _split_marker(line: str) -> tuple[str, str]:
    match = _MARKER.match(line)
    if not match:
        return "", line
    return match.group(1), line[match.end():]


def _with_marker(marker: str, line: str) -> str:
    """`line`'s text with `marker` in place of whatever marker it had."""
    return marker + _split_marker(line)[1]


def _lines(text: str | None) -> list[str]:
    return [line.strip() for line in (text or "").split("\n") if line.strip()]


# Where a translated line is, for the stale list:
#   ("title",), ("materials", i), ("abbreviations", i),
#   ("heading", part), ("step", part, i)
Location = tuple


def stale_from_dict(stale: dict | None) -> set[Location]:
    """Pattern.translation_stale[lang] as a set of locations."""
    out: set[Location] = set()
    if not isinstance(stale, dict):
        return out
    if stale.get("title"):
        out.add(("title",))
    for name in ("materials", "abbreviations"):
        out.update((name, i) for i in stale.get(name) or [] if isinstance(i, int))
    for part, marks in (stale.get("instructions") or {}).items():
        if not isinstance(marks, dict):
            continue
        if marks.get("heading"):
            out.add(("heading", part))
        out.update(("step", part, i) for i in marks.get("steps") or [] if isinstance(i, int))
    return out


def stale_to_dict(locations: set[Location]) -> dict | None:
    """The stored shape of `locations` (see Pattern.translation_stale), or
    None when there's nothing left to translate."""
    if not locations:
        return None
    out: dict = {}
    instructions: dict = {}
    for loc in locations:
        kind = loc[0]
        if kind == "title":
            out["title"] = True
        elif kind in ("materials", "abbreviations"):
            out.setdefault(kind, []).append(loc[1])
        elif kind == "heading":
            instructions.setdefault(loc[1], {})["heading"] = True
        elif kind == "step":
            instructions.setdefault(loc[1], {}).setdefault("steps", []).append(loc[2])
    for name in ("materials", "abbreviations"):
        if name in out:
            out[name].sort()
    for marks in instructions.values():
        if "steps" in marks:
            marks["steps"].sort()
    if instructions:
        out["instructions"] = instructions
    return out


@dataclass
class _Pending:
    """New or edited original lines waiting for a translation: each is
    (original text without its marker, a setter for the translated
    text, where the line is)."""

    items: list[tuple[str, callable, Location]] = field(default_factory=list)

    def add(self, text: str, setter, location: Location) -> None:
        self.items.append((text, setter, location))


@dataclass
class SyncResult:
    title: str | None
    materials: str | None
    abbreviations: str | None
    instructions: dict
    # True when any line was machine-translated (or couldn't be) -- the
    # translation then needs a human look again.
    machine_lines: bool
    # True when translating changed lines failed and fallbacks were used.
    failed: bool
    # Lines still needing a translation (see the module docstring).
    stale: set = field(default_factory=set)


def _align_lines(
    old: list[str],
    new: list[str],
    translated: list[str],
    pending: _Pending,
    edited: list[str] | None = None,
    *,
    where=lambda j: None,
    old_stale: set[int] = frozenset(),
    carried: set | None = None,
) -> list[str]:
    """The translation of `new`, built from `translated` (the translation
    of `old`, line for line). Lines that need translating are filled in
    with a fallback now and queued on `pending` to be replaced.

    `edited`, when given, is the translation as the editor just sent it
    (same shape as `translated`): a translated line the editor changed
    themselves is kept as they wrote it rather than re-translated.

    `where(j)` is new line j's location; `old_stale` the old lines that
    were stale. A stale line kept as it was stays stale: its new location
    is added to `carried`."""
    if len(translated) != len(old):
        # Doesn't mirror the old original (an older translation made
        # before materials were kept line for line): start over.
        translated = [None] * len(old)
        edited = None
        old_stale = frozenset()
    if carried is None:
        carried = set()

    result: list[str] = [""] * len(new)

    def keep(j: int, text: str) -> None:
        result[j] = _with_marker(_split_marker(new[j])[0], text)

    def keep_old(j: int, i: int) -> None:
        """New line j takes old line i's translation -- and its staleness,
        unless the editor just corrected that line themselves."""
        keep(j, source(i))
        corrected = edited is not None and edited[i] is not None and edited[i] != translated[i]
        if i in old_stale and not corrected:
            carried.add(where(j))

    def queue(j: int, fallback: str | None) -> None:
        marker, body = _split_marker(new[j])
        # Until (unless) the AI answers: the old translation if there is
        # one, else the original's own text.
        result[j] = _with_marker(marker, fallback) if fallback is not None else new[j]

        def setter(value: str) -> None:
            result[j] = _with_marker(marker, value)

        pending.add(body, setter, where(j))

    def source(i: int) -> str | None:
        """Old line i's translation -- as the editor sent it, if they did."""
        if edited is not None and edited[i] is not None:
            return edited[i]
        return translated[i]

    opcodes = SequenceMatcher(None, old, new, autojunk=False).get_opcodes()

    # Old lines not matched in place: a new line with the same text (moved,
    # or only its row type changed) takes its translation from here.
    spare: dict[str, list[int]] = {}
    for op, i1, i2, _, _ in opcodes:
        if op != "equal":
            for i in range(i1, i2):
                spare.setdefault(_split_marker(old[i])[1], []).append(i)

    def take_spare(j: int) -> bool:
        candidates = spare.get(_split_marker(new[j])[1])
        while candidates:
            i = candidates.pop(0)
            if source(i) is not None:
                keep_old(j, i)
                return True
        return False

    for op, i1, i2, j1, j2 in opcodes:
        if op == "delete":
            continue
        if op == "equal":
            for k in range(i2 - i1):
                if source(i1 + k) is not None:
                    keep_old(j1 + k, i1 + k)
                else:
                    queue(j1 + k, None)
            continue
        paired = min(i2 - i1, j2 - j1) if op == "replace" else 0
        for k in range(j2 - j1):
            j = j1 + k
            if take_spare(j):
                continue
            i = i1 + k if k < paired else None
            previous = translated[i] if i is not None else None
            if i is not None and edited is not None and previous is not None and edited[i] != previous:
                # The editor rewrote this translated line themselves.
                keep(j, edited[i])
            else:
                queue(j, previous)

    # The pending setters write into this same list later, so return it
    # rather than a copy.
    return result


def _match_parts(old_names: list[str], new_names: list[str]) -> dict[str, str | None]:
    """new part name -> the old part it came from (None for a new part).
    Same name first; the rest pair up in order, which is what a rename
    looks like."""
    matched = {name: name for name in new_names if name in old_names}
    leftover_old = [n for n in old_names if n not in matched.values()]
    leftover_new = [n for n in new_names if n not in matched]
    for new_name, old_name in zip(leftover_new, leftover_old):
        matched[new_name] = old_name
    return {name: matched.get(name) for name in new_names}


def sync_translation(
    lang: str,
    old: dict,
    new: dict,
    current: dict,
    edited: dict | None = None,
    stale: dict | None = None,
) -> SyncResult:
    """
    The translation into `lang` ("he" or "en") for the pattern's new
    original content.

    `old` and `new` are the original before and after the edit, and
    `current` the stored translation of `old`; each is a dict with
    title, materials, abbreviations and instructions (`current`'s
    instructions in the stored {part: {heading_<lang>, steps_<lang>}}
    shape). `edited` is the same as `current` but as the editor sent it,
    when they edited the translation in the same save -- their changes to
    it win over re-translating. `stale` is the translation's stored
    stale lines (Pattern.translation_stale[lang]), carried over to where
    those lines are now.
    """
    heading_key, steps_key = f"heading_{lang}", f"steps_{lang}"
    pending = _Pending()
    base = edited or current
    old_stale = stale_from_dict(stale)
    carried: set = set()

    # Title.
    holder = {"title": base.get("title")}
    user_edited_title = bool(edited) and edited.get("title") != current.get("title")
    if new.get("title") != old.get("title") and not user_edited_title:
        holder["title"] = current.get("title")
        pending.add(new.get("title") or "", lambda value: holder.__setitem__("title", value), ("title",))
    elif ("title",) in old_stale and not user_edited_title:
        carried.add(("title",))

    # Materials and abbreviations, line for line.
    text_fields = {}
    for name in ("materials", "abbreviations"):
        new_lines = _lines(new.get(name))
        if not new_lines:
            text_fields[name] = new.get(name)
            continue
        aligned = _align_lines(
            _lines(old.get(name)),
            new_lines,
            _lines(current.get(name)),
            pending,
            _lines(edited.get(name)) if edited else None,
            where=lambda j, name=name: (name, j),
            old_stale={loc[1] for loc in old_stale if loc[0] == name},
            carried=carried,
        )
        text_fields[name] = aligned

    # Instructions, part by part.
    old_parts = old.get("instructions") or {}
    new_parts = new.get("instructions") or {}
    current_parts = current.get("instructions") or {}
    edited_parts = (edited or {}).get("instructions") if edited else None
    origin = _match_parts(list(old_parts), list(new_parts))
    instructions: dict[str, dict] = {}
    for name, steps in new_parts.items():
        source = origin[name]
        entry = current_parts.get(source) if source else None
        edited_entry = edited_parts.get(source) if (edited_parts and source) else None
        old_steps = old_parts.get(source, []) if source else []
        translated_steps = (entry or {}).get(steps_key) or []
        if entry is None:
            translated_steps = [None] * len(old_steps)
        new_entry = {
            heading_key: (edited_entry or entry or {}).get(heading_key),
            steps_key: _align_lines(
                old_steps,
                steps,
                translated_steps,
                pending,
                (edited_entry or {}).get(steps_key) if edited_entry else None,
                where=lambda j, name=name: ("step", name, j),
                old_stale={loc[2] for loc in old_stale if loc[0] == "step" and loc[1] == source},
                carried=carried,
            ),
        }
        if source != name or not new_entry[heading_key]:
            # New or renamed part: its heading needs translating.
            fallback = (entry or {}).get(heading_key)
            new_entry[heading_key] = fallback or name

            def set_heading(value, entry=new_entry):
                entry[heading_key] = value

            pending.add(name, set_heading, ("heading", name))
        elif ("heading", source) in old_stale and not (
            edited_entry and entry and edited_entry.get(heading_key) != entry.get(heading_key)
        ):
            carried.add(("heading", name))
        instructions[name] = new_entry

    failed = False
    if pending.items:
        texts = [text for text, _, _ in pending.items]
        try:
            translated = translation.translate_lines(texts, lang)
        except translation.TranslationError as exc:
            logger.warning("Couldn't translate %d edited lines into %s: %s", len(texts), lang, exc)
            failed = True
        else:
            for (_, setter, _), value in zip(pending.items, translated):
                setter(value)

    # _align_lines' queued setters write into lists it already returned,
    # so read the line lists only now.
    def joined(name):
        lines = text_fields[name]
        return "\n".join(lines) if isinstance(lines, list) else lines

    return SyncResult(
        title=holder["title"],
        materials=joined("materials"),
        abbreviations=joined("abbreviations"),
        instructions=instructions,
        machine_lines=bool(pending.items),
        failed=failed,
        stale=carried | ({loc for _, _, loc in pending.items} if failed else set()),
    )


def _text_at(content: dict, loc: Location, lang: str):
    """The line at `loc` in `content` (an original, or a translation in
    the stored shape), or None if it isn't there."""
    kind = loc[0]
    if kind == "title":
        return content.get("title")
    if kind in ("materials", "abbreviations"):
        lines = _lines(content.get(kind))
        return lines[loc[1]] if 0 <= loc[1] < len(lines) else None
    parts = content.get("instructions") or {}
    if kind == "heading":
        entry = parts.get(loc[1])
        if entry is None:
            return None
        # An original's heading is the part name itself.
        return entry.get(f"heading_{lang}") if isinstance(entry, dict) else loc[1]
    entry = parts.get(loc[1])
    steps = entry.get(f"steps_{lang}") if isinstance(entry, dict) else entry
    steps = steps or []
    return steps[loc[2]] if 0 <= loc[2] < len(steps) else None


def drop_corrected(stale: dict | None, current: dict, edited: dict, lang: str) -> dict | None:
    """The stale lines left after the editor saved `edited` over `current`
    (both the same shape): a line they changed themselves is done."""
    return stale_to_dict({
        loc for loc in stale_from_dict(stale)
        if _text_at(edited, loc, lang) == _text_at(current, loc, lang)
    })


def retranslate(
    lang: str,
    original: dict,
    current: dict,
    stale: dict | None,
    parts: list[str] = (),
    fields: list[str] = (),
) -> tuple[dict, dict | None, int]:
    """
    Translate again, in one AI call, the translation's stale lines plus
    every line of the named `parts` (heading and steps) and `fields`
    ("title", "materials", "abbreviations"). `original` and `current`
    are the pattern's original and its translation into `lang`, shaped
    as in sync_translation.

    Returns (the new translation, the stale lines left -- none: every
    stale line is translated or gone from the original -- and how many
    lines were translated). Raises translation.TranslationError if the AI
    doesn't answer -- nothing changes then.
    """
    heading_key, steps_key = f"heading_{lang}", f"steps_{lang}"
    wanted = set(stale_from_dict(stale))
    original_parts = original.get("instructions") or {}
    for part in parts:
        if part in original_parts:
            wanted.add(("heading", part))
            wanted.update(("step", part, i) for i in range(len(original_parts[part])))
    for name in fields:
        if name == "title":
            wanted.add(("title",))
        elif name in ("materials", "abbreviations"):
            wanted.update((name, i) for i in range(len(_lines(original.get(name)))))

    # Only lines that are still there in the original and the translation.
    todo = sorted(
        (loc for loc in wanted
         if _text_at(original, loc, lang) is not None and _text_at(current, loc, lang) is not None),
        key=repr,
    )
    result = {
        "title": current.get("title"),
        "materials": _lines(current.get("materials")),
        "abbreviations": _lines(current.get("abbreviations")),
        "instructions": {
            part: {heading_key: entry.get(heading_key), steps_key: list(entry.get(steps_key) or [])}
            for part, entry in (current.get("instructions") or {}).items()
        },
    }
    if todo:
        texts = [_split_marker(_text_at(original, loc, lang))[1] for loc in todo]
        translated = translation.translate_lines(texts, lang)
        for loc, value in zip(todo, translated):
            kind = loc[0]
            if kind == "title":
                result["title"] = value
            elif kind in ("materials", "abbreviations"):
                marker = _split_marker(_lines(original.get(kind))[loc[1]])[0]
                result[kind][loc[1]] = _with_marker(marker, value)
            elif kind == "heading":
                result["instructions"][loc[1]][heading_key] = value
            else:
                marker = _split_marker(original_parts[loc[1]][loc[2]])[0]
                result["instructions"][loc[1]][steps_key][loc[2]] = _with_marker(marker, value)

    for name in ("materials", "abbreviations"):
        result[name] = "\n".join(result[name]) if result[name] else current.get(name)
    # Stale lines that are gone from the original aren't left to do either.
    return result, None, len(todo)
