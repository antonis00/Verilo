import pytest

from verilo_workers.enrich.kind import NEWS, OPINION, SPONSORED, classify

CASES = [
    # Real headlines and links seen in the feeds (Nov 2026).
    (
        "https://www.theguardian.com/commentisfree/2026/nov/17/the-guardian-view-on-climate",
        "The Guardian view on climate and debt: a vicious cycle the world must break",
        [],
        OPINION,
    ),
    (
        "https://www.nytimes.com/2026/11/18/opinion/trump-deportation-south-sudan.html",
        "Trump ‘Disappeared’ Them in 2025. I Found Them, Locked Up and Afraid",
        [],
        OPINION,
    ),
    (
        "https://www.thehindu.com/opinion/editorial/the-hindu-editorial-on-death-penalty.ece",
        "All-too fallible: On India’s vote against moratorium on death penalty",
        [],
        OPINION,
    ),
    (
        "https://www.nytimes.com/2026/11/18/arts/grand-theft-auto-vi-review.html",
        "G.T.A. 6 Review: This Release Will Steal Your Heart",
        [],
        OPINION,
    ),
    (
        "https://example.com/news/2026/11/19/letters",
        "Ending the war in Ukraine | Letters",
        [],
        OPINION,
    ),
    (
        "https://example.com/news/x",
        "Why the bill matters",
        ["Opinion"],
        OPINION,
    ),
    (
        "https://www.nbcnews.com/select/shopping/best-early-black-friday-deals-2026-rcna6",
        "Early Black Friday deals are here, and I’m tracking the 57+ best",
        [],
        SPONSORED,
    ),
    (
        "https://example.com/news/partner",
        "Sponsored: How one bank is rethinking savings",
        [],
        SPONSORED,
    ),
    # A topic tag is not a commercial label: this is an opinion column about shopping.
    (
        "https://www.theguardian.com/commentisfree/2026/nov/18/david-beckhams-perfume",
        "David Beckham's perfume, Poundland – and a mighty, mighty stink",
        ["Shopping", "Retail industry"],
        OPINION,
    ),
    # News that merely contains trigger-like words.
    (
        "https://www.theguardian.com/world/live/2026/nov/18/apec-summit-live-updates",
        "Apec summit as it happened: Xi welcomes Trump on China visit",
        ["World news"],
        "live",  # a live blog covers many events: it joins no story (Nov 2026 review)
    ),
    (
        "https://example.com/business/2026/budget-preview",
        "Previewing the budget: what to expect on Wednesday",
        [],
        NEWS,
    ),
    (
        "https://example.com/news/review-ordered",
        "Ministers order review of hospital waiting lists",
        [],
        NEWS,
    ),
]


@pytest.mark.parametrize(("url", "title", "tags", "expected"), CASES)
def test_classify(url, title, tags, expected):
    kind, reason = classify(url, title, tags)
    assert kind == expected
    assert (reason is None) == (expected == NEWS)


def test_every_decision_names_its_rule_in_plain_words():
    _, reason = classify("https://example.com/a", "The Times view on the budget", [])
    assert reason and "editorial" in reason
    assert "\\" not in reason  # no raw regular expressions on the desk


@pytest.mark.parametrize(
    ("url", "title", "snippet", "kind"),
    [
        ("https://x.example/news/huang-nvidia-analysis", "Huang is back", "", "analysis"),
        ("https://x.example/a", "Analysis: what the ruling means", "", "analysis"),
        (
            "https://x.example/a",
            "Huang returns",
            "The deal is risky, writes Adam Maguire.",
            "analysis",
        ),
        ("https://x.example/podcasts/ep-12", "Episode 12", "", "live"),
        ("https://x.example/a", "The Bottom Line newsletter: chips", "", "live"),
        ("https://x.example/a", "Live: Ukraine latest", "", "live"),
        ("https://x.example/a", "HT Evening News Brief November 18", "", "live"),
        (
            "https://x.example/world/talks",
            "Talks end in Geneva",
            "Officials said talks ended.",
            "news",
        ),
        ("https://x.example/a", "UK papers: 'Huang returns' and 'Burnham opens door'", "", "live"),
        # A video report is about one event: news, not a roundup.
        ("https://x.example/video/ipo", "Anthropic goes public after record IPO", "", "news"),
        ("https://x.example/a", "Quad meetings explained | The Hindu Editorial", "", "opinion"),
        # A news report quoting someone who "writes" lower-case isn't signed analysis.
        ("https://x.example/a", "Author dies", "She writes novels about the sea.", "news"),
    ],
)
def test_analysis_and_live_pieces_are_told_from_news(url, title, snippet, kind):
    assert classify(url, title, (), snippet)[0] == kind


# Opinion that had passed as news (Dec 2026): an editorial and a column had fed a summary.
SIGNS = [
    ("https://www.dawn.com/news/1/cop-collapse", "COP collapse", "THE collapse of talks", OPINION),
    ("https://www.dawn.com/news/2/climate", "World crosses 2C", "PARIS: Global heat rose", NEWS),
    ("https://www.stuff.co.nz/sport/1/x", "Get nasty", "OPINION: The people demand", OPINION),
    ("https://www.stuff.co.nz/biz/1/x", "Too big to fail", "ANALYSIS: Reports of", "analysis"),
    ("https://www.dailymaverick.co.za/opinionista/x/", "Baboons", "The decision", OPINION),
    ("https://www.dailymaverick.co.za/article/x/", "FALLING FLAT OP-ED: Beer", "Tax", OPINION),
    ("https://nation.africa/kenya/blogs-opinion/blogs/x", "Why it matters", "The", OPINION),
    ("https://www.bloomberg.com/news/videos/opinion-gta-video", "GTA Blurs", "Once", OPINION),
    ("https://www.theguardian.com/business/x", "Burnham must choose | Nils Pratley", "", OPINION),
    ("https://www.bloomberg.com/news/videos/y", "Dell Raises Outlook | Closing Bell", "", NEWS),
    ("https://www.cbsnews.com/video/z", "Trump meets Xi | Special Report", "", NEWS),
    ("https://en.yna.co.kr/1", "(EDITORIAL from The Korea Times on Dec. 3)", "", OPINION),
    ("https://x.test/2", "Editorial board of the paper resigns", "", NEWS),
    ("https://x.test/3", "Best of cartoons: the week in pictures", "", OPINION),
    ("https://x.test/4", "Cartoon Network owner sells studio", "", NEWS),
    ("https://www.premiumtimesng.com/x", "Naira's long road, By Tope Fasua", "", OPINION),
    ("https://www.premiumtimesng.com/y", "Court jails man, by 2027", "", NEWS),
    ("https://www.bloomberg.com/news/w", "Dollar Gains: Market Analysis", "", "analysis"),
]


def test_a_paper_s_company_press_releases_are_sponsored():
    release = ("https://cyprus-mail.com/2026/12/03/x", "Firm wins award")
    assert classify(*release, ["Company News"])[0] == "sponsored"
    assert classify(*release, ["Cyprus News"])[0] == NEWS


@pytest.mark.parametrize(("url", "title", "snippet", "expected"), SIGNS)
def test_signs_of_opinion_in_links_headlines_and_excerpts(url, title, snippet, expected):
    assert classify(url, title, [], snippet)[0] == expected
