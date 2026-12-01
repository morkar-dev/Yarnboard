"""Hebrew PDFs that store their text in visual order (scraper.
_is_visual_order_hebrew): pdfplumber returns every Hebrew line reversed,
and parse_pattern_pdf turns it back into reading order. The lines below
are what pdfplumber really returned for patterns in the wild."""
import pytest

from app import scraper
from app.scraper import _is_visual_order_hebrew, _needs_bracket_mirroring, _reverse_visual_line

# What pdfplumber gave for a socks pattern that showed up reversed on the site.
REVERSED_SOCKS = [
    "תוליחתמל םייברג תגירס תוארוה",
    ":םיכרצנ",
    "םירטמ 400-כ( םרג 100-כ(",
    "2.5 סמ תולוגע תוגרסמ",
    "בקעה תגירסל תוארוה",
    "ןיע גורסנ הרוש לכב ,לאמש הרוש ,ןימי הרוש",
]


def test_reversed_hebrew_is_detected_and_normal_hebrew_is_not():
    assert _is_visual_order_hebrew(REVERSED_SOCKS)
    assert not _is_visual_order_hebrew([_reverse_visual_line(line) for line in REVERSED_SOCKS])
    assert not _is_visual_order_hebrew(["Cozy Beanie", "Materials:", "1 skein worsted yarn"])


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        pytest.param("בקעה תגירסל תוארוה", "הוראות לסריגת העקב", id="plain-hebrew"),
        pytest.param("2.5 סמ תולוגע תוגרסמ", "מסרגות עגולות מס 2.5", id="decimal-number-kept"),
        pytest.param("2 עבצ 6-ו 5 ,4 ,3 תורוש", "שורות 3, 4, 5 ו-6 צבע 2", id="number-list-in-reading-order"),
        pytest.param("STITICH BOX המשב וא אספוק ןיע תכימש", "שמיכת עין קופסא או בשמה STITICH BOX",
                     id="latin-words-keep-their-order"),
        pytest.param("Cast on 88 stitches.", "Cast on 88 stitches.", id="no-hebrew-untouched"),
    ],
)
def test_a_reversed_line_comes_back_in_reading_order(raw, expected):
    assert _reverse_visual_line(raw) == expected


def test_brackets_are_swapped_only_when_the_file_needs_it():
    wanted = "(או זנבות של חוטים בצבע שונה)"
    drawn = [wanted[::-1]]  # the file stores the bracket that's drawn
    logical = [wanted[::-1].translate(str.maketrans("()", ")("))]  # stores the logical one
    assert not _needs_bracket_mirroring(drawn)
    assert _needs_bracket_mirroring(logical)
    assert _reverse_visual_line(drawn[0]) == wanted
    assert _reverse_visual_line(logical[0], mirror=True) == wanted


class _FakePage:
    def __init__(self, lines):
        self._lines = lines

    def extract_text_lines(self):
        return [{"text": text, "chars": []} for text in self._lines]


class _FakePdf:
    metadata = {}

    def __init__(self, lines):
        self.pages = [_FakePage(lines)]

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_parse_pattern_pdf_reads_a_reversed_hebrew_pdf_in_reading_order(monkeypatch):
    monkeypatch.setattr(scraper.pdfplumber, "open", lambda _: _FakePdf(REVERSED_SOCKS))
    monkeypatch.setattr(scraper, "_pdf_xmp_creators", lambda _: [])
    draft = scraper.parse_pattern_pdf(b"%PDF-1.4", None)
    assert draft["title"] == "הוראות סריגת גרביים למתחילות"
    text = "\n".join([draft["materials"] or "", *sum(draft["instructions"].values(), [])])
    assert "שורה ימין, שורה שמאל, בכל שורה נסרוג עין" in text
    assert "תגירס" not in text  # nothing left backwards
