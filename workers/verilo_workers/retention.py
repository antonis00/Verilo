"""Keeping only what is needed, once a day (`pipeline` runs it; `python -m verilo_workers prune`).

- Article embeddings older than EMBEDDING_DAYS are dropped: grouping reaches back about 9 days,
  and an embedding is half an article's row (Nov 2026: about 2 GB a year without this).
- Stories with a single article older than SINGLE_STORY_DAYS are deleted (most stories have one
  article; nobody looks for them later). Their article stays until it is NEWS_DAYS old.
- Stories whose last article is older than NEWS_DAYS are deleted with their summaries, except those
  a reader saved or reported, those with a public correction, and those such a story merged into.
- Articles older than NEWS_DAYS that are in no story are deleted. Feeds skip old and undated items,
  so they aren't collected again.
- Summary check logs older than CHECK_DAYS are deleted (the summaries themselves stay).
- Each reader's briefing history older than BRIEFING_DAYS is deleted (privacy: it records what
  each reader was sent).
- Readers' own sources: items after 14 days, and sources nobody follows (`own.run.prune`).
"""

from datetime import UTC, datetime, timedelta

import psycopg

from verilo_workers.own.run import prune as prune_own

EMBEDDING_DAYS = 10  # longer than grouping can still reach back (a 3-day story, 6 days ago)
SINGLE_STORY_DAYS = 30
NEWS_DAYS = 90
CHECK_DAYS = 90
BRIEFING_DAYS = 90


def prune(conn: psycopg.Connection, now: datetime | None = None) -> dict[str, int]:
    now = now or datetime.now(UTC)
    days = lambda n: now - timedelta(days=n)  # noqa: E731
    counts = {}
    with conn.transaction():
        counts["embeddings"] = conn.execute(
            """update public.articles set embedding = null
               where embedding is not null and coalesce(published_at, fetched_at) < %s""",
            (days(EMBEDDING_DAYS),),
        ).rowcount
        # Repeated: a story kept because another follows it can go once that one has gone.
        counts["single-article stories"] = 0
        for _ in range(10):
            deleted = conn.execute(
                """delete from public.stories
               where article_count <= 1 and merged_into is null and last_published_at < %s
                 and not exists (select 1 from public.corrections c where c.story_id = stories.id)
                 and not exists (select 1 from public.stories f where f.follows = stories.id)
                 and not exists (select 1 from public.saved_stories v
                                 where v.story_id = stories.id)
                 and not exists (select 1 from public.reader_follows r
                                 where r.story_id = stories.id)""",
                (days(SINGLE_STORY_DAYS),),
            ).rowcount
            counts["single-article stories"] += deleted
            if not deleted:
                break
        # Repeated: a story that others merged into can go once those have gone.
        counts["old stories"] = 0
        for _ in range(10):
            deleted = conn.execute(
                """delete from public.stories
               where last_published_at < %s
                 and not exists (select 1 from public.corrections c where c.story_id = stories.id)
                 and not exists (select 1 from public.summary_reports r
                                 where r.story_id = stories.id)
                 and not exists (select 1 from public.saved_stories v
                                 where v.story_id = stories.id)
                 and not exists (select 1 from public.stories m
                                 where m.merged_into = stories.id)""",
                (days(NEWS_DAYS),),
            ).rowcount
            counts["old stories"] += deleted
            if not deleted:
                break
        counts["old articles"] = conn.execute(
            """delete from public.articles
               where story_id is null and coalesce(published_at, fetched_at) < %s""",
            (days(NEWS_DAYS),),
        ).rowcount
        counts["summary checks"] = conn.execute(
            "delete from public.summary_checks where created_at < %s", (days(CHECK_DAYS),)
        ).rowcount
        counts["pipeline runs"] = conn.execute(
            "delete from public.pipeline_runs where started_at < %s", (days(30),)
        ).rowcount
        counts["briefings"] = conn.execute(
            "delete from public.digests where created_at < %s", (days(BRIEFING_DAYS),)
        ).rowcount
        counts.update(prune_own(conn, now))
    return counts
