"""Checks in code, run on every summary whatever model wrote it.

Each point must cite at least one of the excerpts the writer was given, and every number, quoted
phrase and name in a point must appear in the excerpts it cites. A model can be fluent and wrong;
these checks don't depend on any model being right.
"""

import re
import unicodedata
from dataclasses import dataclass, field

from verilo_workers.summarize import figures

MIN_BULLETS, MAX_BULLETS = 2, 6
MAX_BULLET_CHARS = 400


@dataclass
class Check:
    name: str
    passed: bool
    detail: dict = field(default_factory=dict)


# Characters that print as nothing: zero-width spaces and joiners, the word joiner, the byte-order
# mark, soft hyphens. Outlets' feeds carry them (RTE's "\u2060verge of..."); they're removed from
# both sides before comparing, and from published text (`invisible`).
INVISIBLE = re.compile("[\u00ad\u200b-\u200f\u2060-\u2064\ufeff]")


def invisible(text: str) -> str:
    return INVISIBLE.sub("", text)


def normalise(text: str) -> str:
    text = unicodedata.normalize("NFKC", invisible(text))
    text = text.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    text = re.sub(r"[‐-―−]", "-", text)  # dashes and minus signs
    return re.sub(r"\s+", " ", text).strip().lower()


def plain_words(text: str) -> str:
    """Only the words, to find copied ones whatever the punctuation around them."""
    return " ".join(re.findall(r"\w+", normalise(text)))


_NUMBER = re.compile(r"(?<![\w.])\d[\d,]*(?:\.\d+)?")


def numbers(text: str) -> set[str]:
    """Numbers as written, without thousands separators: "81.3", "1500", "2026"."""
    return {m.group().replace(",", "").rstrip(".") for m in _NUMBER.finditer(text)}


_QUOTE = re.compile(r'["“]([^"”]{8,})["”]')


def quotes(text: str) -> list[str]:
    """Quoted phrases of three words or more (shorter ones are often just terms in quotes), without
    the punctuation a writer puts inside the closing quotation mark ("...uncertainty,")."""
    found = (q.strip().rstrip(".,;:!?").strip() for q in _QUOTE.findall(text))
    return [q for q in found if len(q.split()) >= 3]


# Capitalised words that start sentences or are ordinary words, not names.
NOT_NAMES = {
    "the", "a", "an", "he", "she", "it", "they", "we", "this", "that", "these", "those", "his",
    "her", "its", "their", "in", "on", "at", "after", "before", "meanwhile", "however",
    "according", "but", "and", "or", "as", "while", "both", "some", "several", "officials",
    "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "january",
    "february", "march", "april", "may", "june", "july", "august", "september", "october",
    "november", "december", "outlets", "reports", "report", "other", "others", "one", "two",
    "three", "four", "five", "if", "when", "where", "who", "what", "with", "for", "from", "of",
    "to", "by", "also", "still", "there", "here", "ai",
}  # fmt: skip

# Titles and honorifics: a writer may add one to a name the excerpts give ("President Lula").
TITLES = {
    "president", "vice", "pm", "prime", "minister", "secretary", "senator", "sen", "rep",
    "representative", "governor", "gov", "chancellor", "king", "queen", "prince", "princess",
    "mr", "mrs", "ms", "dr", "jr", "sr", "sir", "dame", "lord", "lady", "general", "gen",
    "chief", "mayor", "judge", "justice", "speaker", "pope", "ambassador", "commissioner",
}  # fmt: skip

# Abbreviations in the excerpts that a writer may spell out, and the words that then count.
EXPANSIONS = [
    (
        re.compile(
            r"\bU\.?S\.?(?:A\.?)?(?![a-z])|\bUnited States"
            r"|(?<!Latin )(?<!South )(?<!Central )(?<!North )\bAmerica"
        ),
        "United States America American US",
    ),
    (
        re.compile(r"\bU\.?K\.?(?![a-z])|\bUnited Kingdom|\bBritain|\bBritish"),
        "United Kingdom Britain British UK",
    ),
    (re.compile(r"\bU\.?N\.?(?![a-z])|\bUnited Nations"), "United Nations UN"),
    (re.compile(r"\bE\.?U\.?(?![a-z])|\bEuropean Union"), "European Union EU"),
    # Other spellings of the same name.
    (re.compile(r"\bT(?:urkey|ürkiye|urkiye)\b"), "Turkey Turkiye"),
    (re.compile(r"\bK(?:yiv|iev)\b"), "Kyiv Kiev"),
    (re.compile(r"\bZelensk(?:y|yy|iy)\b"), "Zelensky Zelenskyy Zelenskiy"),
]

_WORD = re.compile(r"[A-Z][\w'’.-]*[A-Za-z0-9]|[A-Z]{2,}")


def _token(word: str) -> str:
    return re.sub(r"['’]s$", "", word.strip("\"“”'‘’()[],.;:!?"))


def name_runs(text: str) -> list[list[str]]:
    """Runs of capitalised words that look like names ("Vice President JD Vance"). The first word
    of a sentence counts only when a name follows it, and ordinary words never count."""
    found: list[tuple[int, list[str]]] = []  # (position of the run's first word, its words)
    for sentence in re.split(r"(?<=[.!?:;])\s+", text):
        run: list[str] = []
        start = 0
        for i, word in enumerate(sentence.split()):
            token = _token(word)
            if token and _WORD.fullmatch(token) and token.lower() not in NOT_NAMES:
                if not run:
                    start = i
                run.append(token)
            elif run:
                found.append((start, run))
                run = []
            # A run ends at punctuation: "Paris, France" is two names.
            if run and re.search(r"[,;:()\"”]$", word):
                found.append((start, run))
                run = []
        if run:
            found.append((start, run))
    # A sentence's first word alone is just a capital letter, not a name.
    return [run for start, run in found if not (start == 0 and len(run) == 1)]


def names(text: str) -> set[str]:
    """Every word of every name run."""
    return {t for run in name_runs(text) for t in run}


def named(text: str) -> bool:
    """Whether a point names anyone or anywhere (a month or weekday is no name)."""
    text = figures.DATE.sub(" , ", text)
    runs = [r for r in name_runs(text) if any(t.lower() not in NOT_NAMES for t in r)]
    if runs:
        return True
    # A place may open the sentence: "Australia's inflation rose."
    first = _token((text.split() or [""])[0]).lower()
    return first in DEMONYMS or first in DEMONYMS.values() or first.endswith(("ian", "ia", "land"))


def _flat(text: str) -> str:
    return normalise(text).replace(".", "")


def _fold(text: str) -> str:
    """Without accents, for names only: "Peña" and "Pena" are the same person."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def _present(needle: str, haystack: str) -> bool:
    return _flat(needle) in _flat(haystack)


# Adjectives of places that don't start like the place ("French" for France); the rest are found
# by their shared beginning ("Iranian" for Iran).
DEMONYMS = {
    "french": "france", "british": "britain", "dutch": "netherlands", "swiss": "switzerland",
    "greek": "greece", "spanish": "spain", "danish": "denmark", "swedish": "sweden",
    "finnish": "finland", "polish": "poland", "turkish": "turkey", "thai": "thailand",
    "filipino": "philippines", "emirati": "uae", "welsh": "wales", "scottish": "scotland",
    "irish": "ireland", "norwegian": "norway", "portuguese": "portugal", "belgian": "belgium",
    "peruvian": "peru", "chilean": "chile", "malagasy": "madagascar", "lebanese": "lebanon",
    "sudanese": "sudan", "vietnamese": "vietnam", "japanese": "japan", "chinese": "china",
    "congolese": "congo", "nepalese": "nepal", "kiwi": "zealand", "afghan": "afghanistan",
    "kurdish": "kurd", "yemeni": "yemen", "omani": "oman", "iraqi": "iraq",
}  # fmt: skip


PLACES: dict[str, set[str]] = {}
for _adjective, _place in DEMONYMS.items():
    PLACES.setdefault(_place, set()).add(_adjective)

# Endings that turn a name into its adjective or plural: Iran, Iranian; Democrat, Democrats.
ENDINGS = {"s", "n", "an", "ian", "i", "ese", "ish", "ns", "ans", "ians", "is"}
DIFFERENT = {frozenset(p) for p in (("niger", "nigerian"), ("niger", "nigerians"))}


def _same_stem(a: str, b: str) -> bool:
    short, long = sorted((a, b), key=len)
    if len(short) < 4 or frozenset((a, b)) in DIFFERENT:
        return False
    stems = {short, short[:-1]} if short[-1] in "aeioy" else {short}
    if any(long.startswith(s) and long[len(s) :] in ENDINGS for s in stems):
        return True
    return short.endswith("y") and long == short[:-1] + "ies"


_ACRONYM = re.compile(r"\b[A-Z]{3,6}\b")
_FULL_NAME = re.compile(r"[A-Z][\w'-]+(?:\s+(?:(?:of|the|and|for|on|in)\s+){0,2}[A-Z][\w'-]+)+")


def without_spelled_acronyms(text: str, cited: str) -> str:
    """The text without full names whose initials are an abbreviation the excerpts use (NTSB for
    "National Transportation Safety Board"); the checker model judges whether it's the right one."""
    acronyms = set(_ACRONYM.findall(cited))

    def drop(m: re.Match) -> str:
        words = [w for w in m.group().split() if w[0].isupper()]
        for i in range(len(words)):
            if "".join(w[0] for w in words[i:]) in acronyms:
                return " ".join(words[:i]) + " ,"
        return m.group()

    return _FULL_NAME.sub(drop, text)


def _initials(cited: str) -> set[str]:
    """Abbreviations of the cited names: "South China Morning Post" gives SCMP,
    "International Court of Justice" gives ICJ (small words skipped)."""
    found = set()
    for run in re.findall(r"(?:[A-Z][\w'-]+(?:\s+(?:of|the|and|for)\s+|\s+))+[A-Z][\w'-]+", cited):
        words = run.split()
        if words[0] in ("The", "A", "An"):
            words = words[1:]
        letters = "".join(w[0] for w in words if w[0].isupper())
        if len(letters) >= 2:
            found.add(letters.lower())
    return found


class CitedNames:
    """What the cited excerpts allow a point to name."""

    def __init__(self, cited: str):
        extra = " ".join(words for pattern, words in EXPANSIONS if pattern.search(cited))
        self.original = _fold(cited)
        self.text = _fold(_flat(f"{cited} {extra}"))
        whole = _fold(f"{cited} {extra}")
        self.words = {w.lower() for w in re.findall(r"[A-Z][A-Za-z]{3,}", whole)}
        self.initials = _initials(cited)
        # Capitalised inside a sentence and never in lower case, so surely names.
        inner = {w.lower() for w in re.findall(r"(?<=[a-z,] )[A-Z][A-Za-z]{3,}", self.original)}
        self.inner = {w for w in inner if not re.search(rf"\b{w}\b", self.original)}

    def has(self, token: str) -> bool:
        flat = _fold(_flat(token))
        if re.search(rf"(?<![\w]){re.escape(flat)}(?![\w])", self.text):
            return True
        low = _fold(token).lower()
        parts = low.split("-")
        if len(parts) > 1 and all(
            re.search(rf"(?<!\w){re.escape(x)}(?!\w)", self.text) for x in parts
        ):
            return True
        if low in self.initials:
            return True
        place = DEMONYMS.get(low)
        if place and re.search(rf"(?<![\w]){place}", self.text):
            return True
        if PLACES.get(low, set()) & self.words:  # "Poland" where the excerpt says "Polish"
            return True
        # An adjective or plural of a cited name, or the name of a cited adjective.
        return any(_same_stem(low, w) for w in self.words)

    def other_first_name(self, first: str, last: str) -> bool:
        """The excerpts give this last name with a first name, and never with this one."""
        before = re.findall(rf"\b([A-Z][\w'-]+) {re.escape(_fold(last))}\b", self.original)
        given = {w.lower() for w in before} - TITLES - NOT_NAMES - {"van", "von", "de", "bin", "al"}
        return bool(given) and _fold(first).lower() not in given

    def problems(self, run: list[str]) -> list[str]:
        """The words of a name run the excerpts don't support. A title passes; so does a first
        name when the run's last name is cited ("Donald Trump" where the excerpt says "Trump")."""
        last_cited = self.has(run[-1])
        missing = []
        for i, token in enumerate(run):
            if self.has(token) or token.lower().rstrip(".") in TITLES:
                continue
            if last_cited and i < len(run) - 1 and not self.other_first_name(token, run[-1]):
                continue
            missing.append(token)
        return missing


# What an outlet says about a person in passing, not what they said: "Vance, whose own future has
# been jeopardized by the defeat, told students..." once became "Vance said his future was
# jeopardized".
_ASIDE = re.compile(r",\s+(?:who|whose|which)\s[^.]*?,")
_SAID = re.compile(
    r"\b(?:said|says|told|admitted|admits|acknowledged|conceded|warned|warns|called|described|"
    r"argued|claimed|claims|stated|added|believes?|thinks?|insisted|suggested)\b(.*)",
    re.DOTALL,
)
_PLAIN = {"about", "after", "before", "being", "could", "their", "there", "these", "would"}


def aside_words(text: str, cited: str) -> list[str]:
    """Words a point puts in someone's mouth that the excerpts use only in an aside about them.
    Two or more make a misattribution; one may be a coincidence."""
    said = _SAID.search(text)
    asides = " ".join(m.group() for m in _ASIDE.finditer(cited))
    if not said or not asides:
        return []
    rest = set(re.findall(r"[a-z]{5,}", normalise(_ASIDE.sub(" ", cited))))
    inside = set(re.findall(r"[a-z]{5,}", normalise(asides))) - rest - _PLAIN
    return sorted(inside & set(re.findall(r"[a-z]{5,}", normalise(said.group(1)))))


def run(bullets: list[dict], passages: dict[str, str]) -> list[Check]:
    """`bullets`: [{"text": ..., "sources": ["A1", ...]}]; `passages`: {"A1": text, ...}."""
    results: list[Check] = []
    shape_problems = []
    if not MIN_BULLETS <= len(bullets) <= MAX_BULLETS:
        shape_problems.append(f"{len(bullets)} points (expected {MIN_BULLETS}-{MAX_BULLETS})")
    for i, b in enumerate(bullets, 1):
        text = str(b.get("text", "")).strip()
        if not text or len(text) > MAX_BULLET_CHARS:
            shape_problems.append(f"point {i} is empty or too long")
    results.append(Check("shape", not shape_problems, {"problems": shape_problems}))

    said_problems = []
    citation_problems, number_problems, quote_problems, name_problems = [], [], [], []
    date_problems = []
    allowed_by = {pid: CitedNames(text) for pid, text in passages.items()}
    for i, b in enumerate(bullets, 1):
        text = str(b.get("text", ""))
        sources = [s for s in b.get("sources", []) if isinstance(s, str)]
        unknown = [s for s in sources if s not in passages]
        if not sources or unknown:
            citation_problems.append({"point": i, "unknown": unknown, "cited": sources})
            continue
        cited = " \n ".join(passages[s] for s in sources)
        given = [invisible(passages[s]) for s in sources]
        for n in figures.number_problems(invisible(text), given):
            elsewhere = [
                s
                for s, p in passages.items()
                if s not in sources and not figures.number_problems(n, [p])
            ]
            number_problems.append({"point": i, "number": n, "elsewhere": elsewhere})
        for problem in figures.date_problems(invisible(text), given):
            date_problems.append({"point": i, "date": problem})
        words = aside_words(text, cited)
        if len(words) >= 2:
            said_problems.append({"point": i, "words": words})
        for q in quotes(text):
            if not _present(q, cited):
                quote_problems.append({"point": i, "quote": q})
        allowed = CitedNames(cited)
        named = without_spelled_acronyms(figures.DATE.sub(" , ", text), cited)
        # A sentence's first word alone may be just a capital letter; but a name other excerpts
        # give and the cited ones don't is the wrong name ("Macron condemned" for Scholz).
        for sentence in re.split(r"(?<=[.!?])\s+", named):
            first = _token((sentence.split() or [""])[0])
            if len(first) < 4 or first.lower() in NOT_NAMES or allowed.has(first):
                continue
            elsewhere = [s for s, a in allowed_by.items() if _fold(first).lower() in a.inner]
            if elsewhere:
                name_problems.append({"point": i, "name": first, "elsewhere": elsewhere})
        for run in name_runs(named):
            for token in allowed.problems(run):
                elsewhere = [s for s, a in allowed_by.items() if s not in sources and a.has(token)]
                name_problems.append({"point": i, "name": token, "elsewhere": elsewhere})
    results.append(Check("citations", not citation_problems, {"problems": citation_problems}))
    results.append(Check("numbers", not number_problems, {"problems": number_problems}))
    results.append(Check("dates", not date_problems, {"problems": date_problems}))
    results.append(Check("quotes", not quote_problems, {"problems": quote_problems}))
    results.append(Check("speaker", not said_problems, {"problems": said_problems}))
    results.append(Check("names", not name_problems, {"problems": name_problems}))
    return results
