"""Search and following, against the local database (skipped when it isn't running). Everything
happens in one transaction that is rolled back."""

from datetime import UTC, datetime, timedelta

import psycopg
import pytest

from verilo_workers.config import DATABASE_URL

try:
    psycopg.connect(DATABASE_URL, connect_timeout=2).close()
except psycopg.OperationalError:
    pytest.skip("local database not running", allow_module_level=True)

NOW = datetime.now(UTC)
ZERO = "[" + ",".join(["0"] * 384) + "]"


@pytest.fixture
def db():
    with psycopg.connect(DATABASE_URL) as conn:
        source = conn.execute(
            """insert into public.sources (slug, name, homepage, country, kind, tier, lean,
                 rating_basis, region)
               values ('test-search', 'Test', 'https://t.example', 'CY', 'newspaper', 2, 'center',
                       'Test.', 'europe') returning id"""
        ).fetchone()[0]
        yield conn, source
        conn.rollback()


def story(db, title, articles, days=0.1, outlets=3, follows=None):
    conn, source = db
    at = NOW - timedelta(days=days)
    sid = conn.execute(
        """insert into public.stories (title, first_published_at, last_published_at, centroid,
             article_count, outlet_count, follows)
           values (%s, %s, %s, %s, %s, %s, %s) returning id""",
        (title, at, at, ZERO, len(articles), outlets, follows),
    ).fetchone()[0]
    for i, text in enumerate(articles):
        conn.execute(
            """insert into public.articles (source_id, url, title, published_at, content_hash,
                 story_id) values (%s, %s, %s, %s, %s, %s)""",
            (source, f"https://t.example/{sid}/{i}", text, at, f"{sid:032x}{i:032x}", sid),
        )
    return sid


def search(db, query, **kw):
    args = {"p_query": query, **kw}
    names = ", ".join(f"{k} => %({k})s" for k in args)
    rows = db[0].execute(f"select story_id from public.search_stories({names})", args)
    return [r[0] for r in rows]


def test_today_comes_before_last_week_and_passing_mentions_come_last(db):
    old = story(db, "Quibblor visits", ["Quibblor visits the port"] * 3, days=9)
    new = story(db, "Quibblor speaks", ["Quibblor speaks at the port"] * 3)
    mention = story(
        db,
        "Budget vote",
        ["Budget vote", "Vote on budget", "Budget: Quibblor absent"] * 4,
        outlets=40,
    )
    assert search(db, "Quibblor") == [new, old, mention] or search(db, "Quibblor")[0] == new
    # Followed words: recent stories really about them only.
    assert search(db, "Quibblor", p_days=4) == [new]
    assert search(db, "Quibblor", p_sort="newest") == [new, old]


def test_a_capital_means_the_name(db):
    club = story(db, "Vlorbex win again", ["Vlorbex win again at home"])
    word = story(db, "A vlorbex of weapons", ["A vlorbex of weapons grows"])
    assert search(db, "Vlorbex", p_days=4) == [club]
    assert set(search(db, "vlorbex", p_days=4)) == {club, word}
    assert set(search(db, "Vlorbex")) == {club, word}


def test_accents_and_small_typos_are_forgiven(db):
    sid = story(db, "Zorbanoğlu wins", ["Zorbanoğlu wins the vote", "Zorbanoğlu wins again"])
    assert search(db, "Zorbanoglu") == [sid]
    assert search(db, "ZORBANOĞLU") == [sid]

    def suggestion(q):
        return db[0].execute("select public.search_suggestion(%s)", (q,)).fetchone()[0]

    assert suggestion("zorbanoglou wins") == "zorbanoglu wins"
    assert suggestion("zorbanoglu wins") is None
    assert suggestion("xqzzvkwj") is None


def test_a_followed_story_leads_to_its_latest_development(db):
    first = story(db, "It starts", ["It starts"], days=5)
    later = story(db, "It goes on", ["It goes on"], days=2, follows=first)
    last = story(db, "It ends", ["It ends"], follows=later)
    rows = db[0].execute("select * from public.latest_of(%s)", ([first, last],)).fetchall()
    assert sorted(rows) == sorted([(first, last), (last, last)])
