"""Grouping into stories, end to end against the local database, with made-up embeddings so the
geometry is exact. Skipped when the database isn't running (`npx supabase start`)."""

from datetime import UTC, datetime, timedelta

import numpy as np
import psycopg
import pytest
from pgvector.psycopg import register_vector

from verilo_workers.cluster.stories import (
    Member,
    Story,
    cluster_pending,
    headline_numbers,
    merge_close,
)
from verilo_workers.config import DATABASE_URL
from verilo_workers.ingest import store
from verilo_workers.ingest.registry import parse

try:
    psycopg.connect(DATABASE_URL, connect_timeout=2).close()
except psycopg.OperationalError:
    pytest.skip("local database not running", allow_module_level=True)

SLUGS = ["test-story-wire", "test-story-paper", "test-story-tabloid"]
NOW = datetime.now(UTC).replace(microsecond=0)
RNG = np.random.default_rng(42)


def unit(v):
    v = np.asarray(v, dtype=np.float32)
    return v / np.linalg.norm(v)


def near(base, similarity):
    """A unit vector with the given cosine similarity to `base`."""
    other = unit(RNG.normal(size=base.shape))
    other = unit(other - (other @ base) * base)
    return unit(similarity * base + np.sqrt(1 - similarity**2) * other)


def source(slug, tier, lean):
    return {
        "slug": slug,
        "name": slug,
        "homepage": "https://test.example",
        "country": "GB",
        "kind": "newspaper",
        "tier": tier,
        "lean": lean,
        "basis": "Test.",
        "feeds": [{"url": f"https://test.example/{slug}"}],
    }


@pytest.fixture
def conn():
    with store.connect() as c:
        register_vector(c)
        cleanup(c)
        store.sync_sources(
            parse(
                {
                    "source": [
                        source("test-story-wire", 1, "center"),
                        source("test-story-paper", 2, "lean_left"),
                        source("test-story-tabloid", 3, "lean_right"),
                    ]
                }
            ),
            c,
            scope=SLUGS,
        )
        c.commit()
        yield c
        cleanup(c)


def cleanup(c):
    with c.transaction():
        c.execute(
            """delete from public.stories where id in (select story_id from public.articles a
                 join public.sources s on s.id = a.source_id where s.slug = any(%s))""",
            (SLUGS,),
        )
        c.execute("delete from public.sources where slug = any(%s)", (SLUGS,))


def ids(conn):
    rows = conn.execute("select id, slug from public.sources where slug = any(%s)", (SLUGS,))
    return {r["slug"]: r["id"] for r in rows.fetchall()}


def add(conn, slug, title, vector, hours_ago, kind="news"):
    src = ids(conn)[slug]
    return conn.execute(
        """insert into public.articles (source_id, url, title, published_at, content_hash,
             kind, embedding, enriched_at)
           values (%s, %s, %s, %s, %s, %s, %s, now()) returning id""",
        (
            src,
            f"https://test.example/{slug}/{RNG.integers(1e12)}",
            title,
            NOW - timedelta(hours=hours_ago),
            format(int(RNG.integers(1 << 62)), "064x"),
            kind,
            vector,
        ),
    ).fetchone()["id"]


def story_of(conn, article_id):
    return conn.execute(
        "select story_id from public.articles where id = %s", (article_id,)
    ).fetchone()["story_id"]


def test_same_event_joins_and_a_different_one_does_not(conn):
    summit = unit(RNG.normal(size=384))
    other = unit(RNG.normal(size=384))
    a = add(conn, "test-story-wire", "Leaders meet for summit", summit, 5)
    b = add(conn, "test-story-paper", "Summit opens", near(summit, 0.88), 4)
    c = add(conn, "test-story-tabloid", "Summit: what to know", near(summit, 0.86), 3)
    d = add(conn, "test-story-paper", "Football final", other, 3)
    conn.commit()

    result = cluster_pending(conn, NOW, sources=list(ids(conn).values()))
    assert result == {"placed": 4, "new stories": 2}
    assert story_of(conn, a) == story_of(conn, b) == story_of(conn, c)
    assert story_of(conn, d) != story_of(conn, a)

    story = conn.execute(
        "select title, article_count, outlet_count from public.stories where id = %s",
        (story_of(conn, a),),
    ).fetchone()
    assert (story["article_count"], story["outlet_count"]) == (3, 3)


def test_the_title_comes_from_a_reputable_news_report_not_an_opinion_piece(conn):
    base = unit(RNG.normal(size=384))
    add(conn, "test-story-tabloid", "SHOCK summit", near(base, 0.99), 5)
    add(conn, "test-story-paper", "The view on the summit", base, 5, kind="opinion")
    add(conn, "test-story-paper", "Leaders agree a ceasefire at the summit", near(base, 0.9), 4)
    conn.commit()
    cluster_pending(conn, NOW, sources=list(ids(conn).values()))
    titles = conn.execute(
        """select distinct st.title from public.stories st join public.articles a
             on a.story_id = st.id join public.sources s on s.id = a.source_id
           where s.slug = any(%s)""",
        (SLUGS,),
    ).fetchall()
    assert [t["title"] for t in titles] == ["Leaders agree a ceasefire at the summit"]


def test_articles_more_than_three_days_apart_start_a_new_story(conn):
    base = unit(RNG.normal(size=384))
    old = add(conn, "test-story-wire", "First report", base, 100)
    new = add(conn, "test-story-paper", "Same words, days later", near(base, 0.95), 1)
    conn.commit()
    cluster_pending(conn, NOW, sources=list(ids(conn).values()))
    assert story_of(conn, old) != story_of(conn, new)


def test_a_story_does_not_drift_into_a_neighbouring_event(conn):
    # Close enough to the story's centre, but not to any single article in it.
    base = unit(RNG.normal(size=384))
    first = add(conn, "test-story-wire", "Event", base, 5)
    second = add(conn, "test-story-paper", "Event again", near(base, 0.97), 4)
    conn.commit()
    cluster_pending(conn, NOW, sources=list(ids(conn).values()))
    centre = unit(
        conn.execute("select centroid from public.stories where id = %s", (story_of(conn, first),))
        .fetchone()["centroid"]
        .to_numpy()
    )
    drifter = None
    for _ in range(200):  # find a vector 0.76 from the centre but under 0.8 from both members
        candidate = near(centre, 0.76)
        a_vec = base
        if candidate @ a_vec < 0.8 and candidate @ near(base, 0.97) < 0.8:
            drifter = candidate
            break
    assert drifter is not None
    d = add(conn, "test-story-tabloid", "Neighbouring event", drifter, 3)
    conn.commit()
    cluster_pending(conn, NOW, sources=list(ids(conn).values()))
    assert story_of(conn, d) != story_of(conn, first)
    assert story_of(conn, second) == story_of(conn, first)


def test_two_stories_that_turn_out_the_same_are_merged(conn):
    base = unit(RNG.normal(size=384))
    a = add(conn, "test-story-wire", "Report", base, 5)
    conn.commit()
    cluster_pending(conn, NOW, sources=list(ids(conn).values()))
    # Placed in a different story by hand, as if found before the first existed.
    b = add(conn, "test-story-paper", "Same report", near(base, 0.93), 4)
    conn.commit()
    separate = conn.execute(
        """insert into public.stories (title, first_published_at, last_published_at, centroid,
             article_count, outlet_count) values ('Same report', %s, %s, %s, 1, 1)
           returning id""",
        (NOW, NOW, near(base, 0.93)),
    ).fetchone()["id"]
    conn.execute(
        "update public.articles set story_id = %s, clustered_at = now() where id = %s",
        (separate, b),
    )
    conn.commit()
    assert story_of(conn, a) != story_of(conn, b)

    first = story_of(conn, a)
    assert merge_close(conn, NOW, sources=list(ids(conn).values())) == 1
    # Equal size: the older story (the first report, an hour earlier) keeps its id.
    assert story_of(conn, a) == story_of(conn, b) == first
    gone = conn.execute(
        "select merged_into from public.stories where id = %s", (separate,)
    ).fetchone()
    assert gone["merged_into"] == first


def test_readers_cannot_read_embeddings(conn):
    with pytest.raises(psycopg.errors.InsufficientPrivilege), conn.transaction():
        conn.execute("set local role anon")
        conn.execute("select embedding from public.articles limit 1")
    with conn.transaction():
        conn.execute("set local role anon")
        conn.execute("select id, title, kind, story_id from public.articles limit 1")


def test_a_story_s_topics_need_a_share_of_its_articles(conn):
    # The front page's view (story_cards) counts a topic for a story only when at least 20% of
    # its articles, and at least two, carry it; a one-article story keeps its article's topic.
    topic_ids = [
        r["id"]
        for r in conn.execute(
            "select id from public.topics where active order by position limit 2"
        ).fetchall()
    ]
    if len(topic_ids) < 2:
        pytest.skip("needs topics: run sync-topics")
    main, stray = topic_ids
    base = unit(RNG.normal(size=384))
    ids_ = [add(conn, "test-story-wire", f"Big story {i}", near(base, 0.95), 5) for i in range(10)]
    single = add(conn, "test-story-paper", "Lonely story", unit(RNG.normal(size=384)), 5)
    conn.commit()
    cluster_pending(conn, NOW, sources=list(ids(conn).values()))
    with conn.transaction():
        for a in ids_[:3]:  # 3 of 10: counts
            conn.execute(
                "insert into public.article_topics values (%s, %s, 0.9, 'embedding')", (a, main)
            )
        conn.execute(  # 1 of 10: doesn't
            "insert into public.article_topics values (%s, %s, 0.9, 'embedding')", (ids_[5], stray)
        )
        conn.execute(  # the only article of its story: counts
            "insert into public.article_topics values (%s, %s, 0.9, 'embedding')", (single, stray)
        )

    def topics_of(article_id):
        return conn.execute(
            "select topic_ids from public.story_cards where id = %s", (story_of(conn, article_id),)
        ).fetchone()["topic_ids"]

    assert topics_of(ids_[0]) == [main]
    assert topics_of(single) == [stray]


def test_a_story_closes_after_its_life_and_later_coverage_follows_it(conn):
    base = unit(RNG.normal(size=384))
    first = add(conn, "test-story-wire", "Talks open in Geneva", base, 100)
    second = add(conn, "test-story-paper", "Geneva talks continue", near(base, 0.95), 60)
    later = add(conn, "test-story-wire", "Geneva talks resume after break", near(base, 0.95), 1)
    conn.commit()
    cluster_pending(conn, NOW, sources=list(ids(conn).values()))
    assert story_of(conn, first) == story_of(conn, second)
    # 99 hours after the story's first article: past its 72-hour life, so a new story...
    assert story_of(conn, later) != story_of(conn, first)
    # ...that says which story it continues.
    follows = conn.execute(
        "select follows from public.stories where id = %s", (story_of(conn, later),)
    ).fetchone()["follows"]
    assert follows == story_of(conn, first)


def test_a_story_does_not_drift_away_from_what_it_opened_with(conn):
    a = unit(RNG.normal(size=384))
    b = unit(RNG.normal(size=384))
    # A chain: each step close to the last one, but the end far from the start.
    steps = [unit((1 - t) * a + t * b) for t in (0.0, 0.25, 0.5, 0.75, 1.0)]
    placed = [
        add(conn, ["test-story-wire", "test-story-paper"][i % 2], f"Step {i}", v, 10 - i)
        for i, v in enumerate(steps)
    ]
    conn.commit()
    cluster_pending(conn, NOW, sources=list(ids(conn).values()))
    assert story_of(conn, placed[0]) == story_of(conn, placed[1])
    assert story_of(conn, placed[-1]) != story_of(conn, placed[0])


def test_headlines_lose_agency_prefixes_and_explainers_are_not_titles():
    from verilo_workers.cluster.stories import clean_headline, is_explainer

    assert clean_headline("(LEAD) S. Korea to raise rates") == "S. Korea to raise rates"
    assert clean_headline("Live: Power land Cochrane at No 1") == "Power land Cochrane at No 1"
    assert clean_headline("(2nd LD) LEET scorer found") == "LEET scorer found"
    assert clean_headline("WATCH: SUV hits taxis") == "SUV hits taxis"
    assert is_explainer("Why Trump pushed for Huang's return")
    assert is_explainer("Is the ceasefire holding?")
    assert not is_explainer("Ceasefire holds in Gaza")


def test_the_title_prefers_a_plain_report_over_a_why_headline(conn):
    base = unit(RNG.normal(size=384))
    add(conn, "test-story-wire", "Why leaders met in Geneva", base, 5)
    add(conn, "test-story-paper", "(LEAD) Leaders meet in Geneva", near(base, 0.9), 4)
    conn.commit()
    cluster_pending(conn, NOW, sources=list(ids(conn).values()))
    titles = conn.execute(
        """select st.title from public.stories st join public.articles a on a.story_id = st.id
           join public.sources s on s.id = a.source_id where s.slug = any(%s)""",
        (SLUGS,),
    ).fetchall()
    assert {t["title"] for t in titles} == {"Leaders meet in Geneva"}


def test_grouping_skips_articles_whose_embedding_was_pruned(conn):
    base = unit(RNG.normal(size=384))
    old = add(conn, "test-story-wire", "Storm hits coast", base, 30)
    cluster_pending(conn, NOW - timedelta(hours=29), sources=list(ids(conn).values()))
    conn.execute("update public.articles set embedding = null where id = %s", (old,))
    new = add(conn, "test-story-paper", "Storm damage counted", near(base, 0.95), 2)
    conn.commit()
    # Used to fail: the pruned article's missing embedding broke the arithmetic.
    cluster_pending(conn, NOW, sources=list(ids(conn).values()))
    assert story_of(conn, new) is not None


def _story(members):
    """A story of (title, hours ago, similarity to the event) reports."""
    base = unit(np.ones(384))
    story = Story(1)
    for i, (title, hours, similarity) in enumerate(members):
        vector = unit(similarity * base + np.sqrt(1 - similarity**2) * np.eye(384)[i] * 1.0)
        at = NOW - timedelta(hours=hours)
        story.members.append(Member(i, i, 1, "news", title, at, vector))
    return story


def test_an_early_count_gives_way_to_a_later_headline():
    story = _story(
        [
            ("Strikes on Ukraine leave 17 dead", 30, 0.96),
            ("Strikes on Ukraine kill 25", 2, 0.95),
            ("Drones cross Estonia", 1, 0.7),
        ]
    )
    assert story.title() == "Strikes on Ukraine kill 25"


def test_a_headline_older_than_the_summary_agrees_with_its_numbers():
    story = _story([("Blast kills 17", 5, 0.96), ("Blast in city centre", 5, 0.92)])
    assert story.title() == "Blast kills 17"
    text = "The blast killed 25 people."
    assert story.headline(text, NOW).title == "Blast in city centre"
    # Newer than the summary: the headline may know more.
    assert story.headline(text, NOW - timedelta(hours=9)).title == "Blast kills 17"
    assert headline_numbers("AR-15 ban at COP31 in 2026") == set()


def test_a_story_records_which_outlet_its_headline_came_from(conn):
    e = unit(RNG.normal(size=384))
    add(conn, SLUGS[0], "Live: Leaders agree a ceasefire", near(e, 0.99), 2)
    cluster_pending(conn, NOW, sources=list(ids(conn).values()))
    row = conn.execute(
        """select st.title, s.slug from public.stories st
           join public.sources s on s.id = st.title_source_id where s.slug = %s""",
        (SLUGS[0],),
    ).fetchone()
    assert row == {"title": "Leaders agree a ceasefire", "slug": SLUGS[0]}
