"""Dates and numbers in a summary, compared by what they mean rather than how they are written.

A date is right only when a cited excerpt's own words give it: written out, or as a weekday or
"yesterday" counted from the day the excerpt was published. The publication date itself proves
nothing about when an event happened (Dec 2026: 55 of 72 dates that were only publication dates had
no support in the excerpts; one summary gave the same report two dates)."""

import re
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime, timedelta

_MONTHS = [
    "january", "february", "march", "april", "may", "june", "july", "august", "september",
    "october", "november", "december",
]  # fmt: skip
MONTHS = {m: i for i, m in enumerate(_MONTHS, 1)} | {m[:3]: i for i, m in enumerate(_MONTHS, 1)}
MONTHS["sept"] = 9
_M = "|".join(sorted(MONTHS, key=len, reverse=True))
DATE = re.compile(
    rf"\b(?P<d>\d{{1,2}})(?:st|nd|rd|th)?(?: of)? (?P<m>{_M})\b\.?(?:,? (?P<y>(?:19|20)\d\d)\b)?"
    rf"|\b(?P<m2>{_M})\b\.? (?P<d2>\d{{1,2}})(?:st|nd|rd|th)?\b(?![:.]?\d)"
    rf"(?:,? (?P<y2>(?:19|20)\d\d)\b)?",
    re.IGNORECASE,
)
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
WEEKDAY = re.compile(r"\b(" + "|".join(WEEKDAYS) + r")\b", re.IGNORECASE)
# Words that mean a day counted from publication, and how many days.
NEAR = {"today": 0, "tonight": 0, "overnight": 0, "yesterday": -1, "last night": -1, "tomorrow": 1}
RELATIVE = re.compile(
    r"\b(today|tonight|yesterday|tomorrow|last night|(?:last|next|this) (?:week|month|"
    + "|".join(WEEKDAYS)
    + r"))\b",
    re.IGNORECASE,
)
# "GENEVA, Dec 2 (Reuters) -" says when it was filed, not when something happened.
DATELINE = re.compile(rf"\b(?:{_M})\.? \d{{1,2}} ?(?:\([^)]*\) ?)?[-–—]", re.IGNORECASE)
HEAD = re.compile(r"^(.*?), (\d{1,2} [A-Z][a-z]+ \d{4}): (.*)$", re.DOTALL)
QUOTED = re.compile(r'["“][^"”]*["”]')


def plain(text: str) -> str:
    """Ordinary spaces, dashes and digits: models write thin spaces inside dates ("2 December")
    and numbers ("1 600")."""
    text = re.sub(r"(?<=\d)[   ](?=\d{3}\b)", "", text)
    text = unicodedata.normalize("NFKC", text)
    return re.sub(r"[‐-―−]", "-", text)


def split(passage: str) -> tuple[date | None, str]:
    """An excerpt's publication date and its own words (`prompts.passage_text`'s form)."""
    m = HEAD.match(passage)
    if not m:
        return None, passage
    try:
        return datetime.strptime(m[2], "%d %B %Y").date(), m[3]
    except ValueError:
        return None, m[3]


def _parse(m: re.Match) -> tuple[int | None, int, int]:
    g = m.groupdict()
    year = g["y"] or g["y2"]
    return int(year) if year else None, MONTHS[(g["m"] or g["m2"]).lower()], int(g["d"] or g["d2"])


def supported_dates(passage: str) -> tuple[set[tuple[int | None, int, int]], date | None]:
    published, body = split(passage)
    body = DATELINE.sub(" ", body)
    found = {_parse(m) for m in DATE.finditer(body)}
    if published:
        days = []
        for name in WEEKDAY.findall(body):
            # The nearest one on either side; the checker model judges which is meant.
            back = (published.weekday() - WEEKDAYS.index(name.lower())) % 7
            days += [published - timedelta(days=back), published + timedelta(days=7 - back)]
        for word, offset in NEAR.items():
            if re.search(rf"\b{word}\b", body, re.IGNORECASE):
                days.append(published + timedelta(days=offset))
        found |= {(d.year, d.month, d.day) for d in days}
    return found, published


def _same(d, known, published: list[date]) -> bool:
    for k in known:
        if k[1:] != d[1:]:
            continue
        if d[0] is None or (k[0] is None and not published) or d[0] == k[0]:
            return True
        # The excerpt gives no year: the one nearest its publication is meant.
        if k[0] is None:
            try:
                day = date(*d)
            except ValueError:
                continue
            if any(abs((day - p).days) < 183 for p in published):
                return True
    return False


MONTH_AFTER = {"in", "of", "since", "until", "by", "from", "last", "early", "late"}


def date_problems(text: str, passages: list[str]) -> list[str]:
    """What's wrong with a point's dates, in words for the rewrite."""
    text, passages = plain(text), [plain(p) for p in passages]
    known, published = set(), []
    for p in passages:
        dates, day = supported_dates(p)
        known |= dates
        published += [day] if day else []
    problems = []
    for m in DATE.finditer(text):
        d = _parse(m)
        if not _same(d, known, published):
            problems.append(
                f'the date "{m.group()}" is not stated in its cited excerpts (the day an excerpt '
                "was published doesn't count): leave the date out"
            )
            continue
        named = WEEKDAY.search(text[max(0, m.start() - 13) : m.start()])
        year = d[0] or (published[0].year if published else None)
        if named and year:
            try:
                weekday = date(year, d[1], d[2]).weekday()
            except ValueError:
                weekday = -1
            if weekday != WEEKDAYS.index(named[1].lower()):
                problems.append(f'"{named[1]}" is not the weekday of {m.group()}')
    # A weekday written with its date ("Tuesday, 24 November") goes with it; one alone stays.
    dated = re.sub(rf"{WEEKDAY.pattern},? (?={DATE.pattern})", "", text, flags=re.IGNORECASE)
    rest = QUOTED.sub(" ", DATE.sub(" ", dated))
    if RELATIVE.search(rest):
        problems.append(
            f'"{RELATIVE.search(rest).group()}" means nothing to someone reading later: give the '
            "date only if a cited excerpt states it, or leave the timing out"
        )
    elif WEEKDAY.search(rest):
        problems.append(
            f'"{WEEKDAY.search(rest).group()}" means nothing to someone reading later: leave it out'
        )
    body = " ".join(split(p)[1] for p in passages)
    for m in re.finditer(r"\b(" + "|".join(x.title() for x in _MONTHS) + r")\b", rest):
        # A month with no day, "in October". "May" and "March" only where they can't be verbs.
        before = rest[: m.start()].rstrip().rsplit(" ", 1)[-1].lower()
        after = rest[m.end() :].lstrip()[:4]
        if before not in MONTH_AFTER and not after.isdigit():
            continue
        short = m[1][:3]
        if not re.search(rf"\b{short}(?:{m[1][3:]}|t)?\b", body):
            problems.append(f'"{m[1]}" is not stated in its cited excerpts')
    return problems


_ONES = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
    "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19,
}  # fmt: skip
_TENS = {
    "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70,
    "eighty": 80, "ninety": 90,
}  # fmt: skip
_SPELLED = re.compile(
    rf"\b(?:({'|'.join(_TENS)})(?:[- ]({'|'.join(list(_ONES)[1:10])}))?|({'|'.join(_ONES)}))\b",
    re.IGNORECASE,
)
_SIZE = {
    "thousand": 1e3, "k": 1e3, "m": 1e6, "mn": 1e6, "million": 1e6, "bn": 1e9, "b": 1e9,
    "billion": 1e9, "tn": 1e12, "trillion": 1e12, "crore": 1e7, "lakh": 1e5,
}  # fmt: skip
_NUMBER = re.compile(
    r"(?<![\w.])(?P<cur>[$€£¥₹] ?)?(?P<n>\d[\d,]*(?:\.\d+)?)"
    r"(?P<word>⁣)?(?:[ -]?(?P<size>thousand|million|billion|trillion|crore|lakh|mn|bn|tn|[mkb])\b)?"
    r"(?P<pct> ?%|[ -]?per ?cent(?:age)?)?",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Number:
    value: float
    percent: bool
    currency: str
    text: str
    spelled: bool


def numbers(text: str) -> list[Number]:
    """Every number, in digits or words, without the dates: 2.5m is 2,500,000."""
    text = DATE.sub(" ", text)

    def digits(m: re.Match) -> str:
        if m[1]:
            value = _TENS[m[1].lower()] + (_ONES[m[2].lower()] if m[2] else 0)
        else:
            value = _ONES[m[3].lower()]
        return f"{value}⁣"  # marked, so a spelled number can be told apart

    found = []
    for m in _NUMBER.finditer(_SPELLED.sub(digits, text)):
        size = (m["size"] or "").lower()
        found.append(
            Number(
                round(float(m["n"].replace(",", "").rstrip(".")) * _SIZE.get(size, 1), 6),
                bool(m["pct"]),
                (m["cur"] or "").strip(),
                m.group().replace("⁣", "").strip(),
                bool(m["word"]),
            )
        )
    return found


def number_problems(text: str, passages: list[str]) -> list[str]:
    """The numbers in a point that its excerpts don't give: value, size, percent and currency. One
    and two in words are left alone ("one of the two"), being as often grammar as counts."""
    text, passages = plain(text), [plain(p) for p in passages]
    cited: list[Number] = []
    years = set()
    for p in passages:
        published, body = split(p)
        cited += numbers(body)
        # A date's day is no count, but its year may be named alone; so may the year of publication.
        years |= {_parse(m)[0] for m in DATE.finditer(body)}
        years |= {published.year} if published else set()
    problems = []
    for n in numbers(text):
        if (n.spelled and n.value <= 2) or (n.value in years and not (n.percent or n.currency)):
            continue
        if not any(
            n.value == c.value
            and (not n.percent or c.percent)
            and not (n.currency and c.currency and n.currency != c.currency)
            and not (n.currency and c.percent)
            for c in cited
        ):
            problems.append(n.text)
    return problems
