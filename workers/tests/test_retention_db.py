"""Retention against the local database, inside a transaction that is rolled back."""

from datetime import UTC, datetime, timedelta
from hashlib import sha256

import psycopg
import pytest

from verilo_workers.config import DATABASE_URL
from verilo_workers.ingest.store import connect
from verilo_workers.retention import prune

try:
    psycopg.connect(DATABASE_URL, connect_timeout=2).close()
except psycopg.OperationalError:
    pytest.skip("local database not running", allow_module_level=True)


def test_old_embeddings_stories_and_logs_go_and_recent_ones_stay():
    with connect() as conn:
        now = datetime.now(UTC) + timedelta(days=400)  # everything existing is old by then
        counts_before = conn.execute(
            """select count(*) filter (where embedding is not null) as embedded,
                      count(*) as articles from public.articles"""
        ).fetchone()
        # The running pipeline may add stories meanwhile: only those that existed are checked.
        last_id = conn.execute("select coalesce(max(id), 0) as m from public.stories").fetchone()[
            "m"
        ]
        counts = prune(conn, now)
        after = conn.execute(
            """select count(*) filter (where embedding is not null) as embedded,
                      count(*) as articles from public.articles"""
        ).fetchone()
        assert after["embedded"] == 0
        assert counts["embeddings"] == counts_before["embedded"]
        # The running pipeline may add articles meanwhile, so at least as many have gone.
        assert after["articles"] >= counts_before["articles"] - counts["old articles"]
        assert not conn.execute(
            """select 1 from public.stories where id <= %s and article_count <= 1
               and merged_into is null
               and not exists (select 1 from public.corrections c where c.story_id = stories.id)
               and not exists (select 1 from public.stories f where f.follows = stories.id)
               and not exists (select 1 from public.saved_stories v where v.story_id = stories.id)
               limit 1""",
            (last_id,),
        ).fetchone()
        conn.rollback()


def test_news_goes_after_90_days_but_not_saved_reported_or_corrected_stories():
    now = datetime.now(UTC)
    with connect() as conn:
        # Its own outlet and reader: a fresh database (CI's) has none.
        source = conn.execute(
            """insert into public.sources (slug, name, homepage, country, region, kind, tier,
                 lean, rating_basis)
               values ('test-retention', 'Test Retention', 'https://retention.example', 'GB',
                 'uk-ireland', 'newspaper', 2, 'center', 'Made for this test.') returning id"""
        ).fetchone()["id"]
        reader = conn.execute(
            """insert into auth.users (id, email)
               values (gen_random_uuid(), 'retention@example.com') returning id"""
        ).fetchone()
        stories: dict[str, int] = {}
        articles: dict[str, int] = {}

        def add(name, days, merged_into=None):
            when = now - timedelta(days=days)
            stories[name] = conn.execute(
                """insert into public.stories (title, first_published_at, last_published_at,
                     centroid, article_count, outlet_count, merged_into)
                   values (%s, %s, %s, array_fill(0.1::real, array[384])::extensions.vector, 2, 2,
                     %s) returning id""",
                (name, when, when, merged_into),
            ).fetchone()["id"]
            add_article(name, days, stories[name])

        def add_article(name, days, story):
            when = now - timedelta(days=days)
            articles[name] = conn.execute(
                """insert into public.articles (source_id, url, title, snippet,
                     published_at, fetched_at, content_hash, kind, story_id)
                   values (%s, %s, %s, '', %s, %s, %s, 'news', %s) returning id""",
                (
                    source,
                    f"https://retention.example/{name}",
                    name,
                    when,
                    when,
                    sha256(f"retention-{name}".encode()).hexdigest(),
                    story,
                ),
            ).fetchone()["id"]

        for name in ("old", "saved", "reported", "corrected", "target"):
            add(name, 91)
        add("recent", 89)
        add("merged-saved", 91, merged_into=stories["target"])
        add("merged", 91, merged_into=stories["recent"])
        add_article("loose-old", 91, None)
        add_article("loose-recent", 89, None)
        add_article("earlier-in-recent", 92, stories["recent"])
        for name in ("saved", "merged-saved"):
            conn.execute(
                "insert into public.saved_stories (user_id, story_id) values (%s, %s)",
                (reader["id"], stories[name]),
            )
        conn.execute(
            "insert into public.summary_reports (story_id, note) values (%s, 'A mistake')",
            (stories["reported"],),
        )
        conn.execute(
            "insert into public.corrections (story_id, note) values (%s, 'A correction')",
            (stories["corrected"],),
        )

        prune(conn, now)

        def left(table, ids):
            rows = conn.execute(
                f"select id from public.{table} where id = any(%s)", (list(ids.values()),)
            ).fetchall()
            found = {r["id"] for r in rows}
            return {name for name, i in ids.items() if i in found}

        kept = {"saved", "reported", "corrected", "target", "merged-saved", "recent"}
        assert left("stories", stories) == kept
        assert left("articles", articles) == kept | {"loose-recent", "earlier-in-recent"}
        conn.rollback()
