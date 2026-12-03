"""Summaries for the stories that are due: write, check, publish or log the failure.

A story is due when it's eligible (eligibility.py) and has no summary yet; when a published
summary is over RESUMMARISE_AFTER old and MIN_NEW trusted reports have arrived since; or when its
last attempt failed and MIN_NEW trusted reports have arrived since. Each attempt: the writer
drafts points citing excerpts, code checks them (checks.py), then a different model checks every
point. Anything failing gets one rewrite with the problems named; failing again, the story keeps
headlines and links only and the failure is stored with every check.
"""

import os
import re
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import psycopg
from psycopg.types.json import Jsonb

from verilo_workers.ai import AIError, RateLimited, complete
from verilo_workers.ai import config as ai_config
from verilo_workers.summarize import checks, eligibility, prompts
from verilo_workers.summarize.eligibility import Article

WINDOW = timedelta(hours=48)
RESUMMARISE_AFTER = timedelta(hours=2)
MIN_NEW = 3
ATTEMPTS = 3  # drafts a story may take: the first, a rewrite for code, a rewrite for the checker
RETRY_FAILED = timedelta(hours=1)
# A provider's trouble isn't the story's: it waits this long and tries again, uncounted.
TROUBLE_WAITS = [timedelta(minutes=m) for m in (1, 5, 30)]
TROUBLE_STOP = 3  # this many in a row, across stories, and summaries rest
TROUBLE_REST = timedelta(minutes=30)


def _limit(name: str, default: int) -> int:
    """VERILO_SUMMARIES_PER_ROUND / _PER_DAY, read when used (after workers/.env is loaded)."""
    ai_config._env()
    return int(os.environ.get(f"VERILO_SUMMARIES_{name}", default))


VERDICTS = {"supported", "not_supported", "contradicted"}
MAX_FAILED_PER_DAY = 2


class Trouble(Exception):
    """The model or its provider failed, so nothing is known about the summary."""


# Kept while the process runs (`pipeline --loop`); a restart just tries again.
_story_waits: dict[int, tuple[int, datetime]] = {}  # story: times in a row, not before
_trouble = {"in a row": 0, "until": None}
# Drafts that passed the code checks when the checker model was rate-limited, by their excerpts.
_parked: dict[tuple[int, ...], dict] = {}

Complete = Callable[..., object]


def _candidates(conn: psycopg.Connection, now: datetime, story_ids: list[int] | None):
    return conn.execute(
        """select st.id, st.outlet_count,
                  ss.status as last_status, ss.created_at as last_at, ss.article_ids as last_ids,
                  (select count(*) from public.story_summaries f
                   where f.story_id = st.id and f.status = 'failed'
                     and f.created_at > %s - interval '1 day') as failed_recently
           from public.stories st
           left join lateral (
             select status, created_at, article_ids from public.story_summaries
             where story_id = st.id and status <> 'superseded'
             order by created_at desc limit 1) ss on true
           where st.merged_into is null and st.outlet_count >= %s
             and st.last_published_at > %s
             and (%s::bigint[] is null or st.id = any(%s::bigint[]))
           order by st.outlet_count desc, st.last_published_at desc""",
        (now, eligibility.MIN_OUTLETS, now - WINDOW, story_ids, story_ids),
    ).fetchall()


def _articles(conn: psycopg.Connection, story_id: int) -> list[Article]:
    rows = conn.execute(
        """select a.id, a.source_id, s.name as source, s.tier, s.lean::text as lean, a.kind,
                  a.title, a.snippet, coalesce(a.published_at, a.fetched_at) as published_at,
                  a.fetched_at
           from public.articles a join public.sources s on s.id = a.source_id
           where a.story_id = %s""",
        (story_id,),
    ).fetchall()
    return [Article(**r) for r in rows]


def _topics(conn: psycopg.Connection, story_id: int) -> set[str]:
    rows = conn.execute(
        """select t.slug from public.story_topics st join public.topics t on t.id = st.topic_id
           where st.story_id = %s and st.articles >= 2""",
        (story_id,),
    ).fetchall()
    return {r["slug"] for r in rows}


def _due(row, articles: list[Article], now: datetime) -> bool:
    # A story whose summaries keep failing is given a rest (one failed six times in a day, about
    # 24 model calls, as new reports kept arriving).
    if row.get("failed_recently", 0) >= MAX_FAILED_PER_DAY:
        return False
    if row["last_status"] is None:
        return True
    # Reports that arrived since: not those merely left out of the excerpts (at most 12 go in).
    new = [
        a for a in eligibility.trusted(articles) if a.fetched_at and a.fetched_at > row["last_at"]
    ]
    if row["last_status"] == "failed":
        # The same excerpts would give the same draft, so a retry needs something new.
        return bool(new) and now - row["last_at"] > RETRY_FAILED
    return len(new) >= MIN_NEW and now - row["last_at"] > RESUMMARISE_AFTER


def _ordered(rows: list) -> list:
    """Stories with no summary yet, then those whose last try failed, then updates; each by outlets
    and recency (the query's order). Every third place is for an update, so that the big stories
    of the day don't go stale behind new ones."""
    first = [r for r in rows if r["last_status"] is None]
    again = [r for r in rows if r["last_status"] == "failed"]
    updates = [r for r in rows if r["last_status"] not in (None, "failed")]
    waiting, ordered = first + again, []
    while waiting or updates:
        ordered += waiting[:2]
        del waiting[:2]
        ordered += updates[:1]
        del updates[:1]
    return ordered


_INLINE_IDS = re.compile(
    r"\s*[\[(]\s*(?:(?:excerpts?|sources?|see)\s+)?(A\d+(?:\s*(?:[,;]|and)\s*A\d+)*)\s*[\])]",
    re.IGNORECASE,
)
# A bare id typed into a sentence ("as A4 reports", "A1, A3 say").
_BARE_ID = re.compile(r"(?<![\w-])A\d{1,2}(?![\w-])")


def _points(data: dict | None, outlets: dict[str, str] | None = None) -> list[dict]:
    """The draft's points. Excerpt ids a writer put in the text move to the point's sources, so
    readers never see them and they aren't read as names: "(A1, A4)" is removed, and a bare id
    in a sentence ("as A4 reports") becomes that excerpt's outlet ("as The Guardian reports").
    `outlets` maps excerpt ids to outlet names. Invisible characters are removed."""
    outlets = outlets or {}
    points = (data or {}).get("points")
    if not isinstance(points, list):
        return []
    out = []
    for p in points:
        if isinstance(p, dict):
            given = p.get("sources")
            sources = [s for s in given if isinstance(s, str)] if isinstance(given, list) else []
            text = str(p.get("text", ""))
            text = checks.invisible(text)
            for found in _INLINE_IDS.findall(text):
                ids = re.split(r"\s*(?:[,;]|and)\s*", found, flags=re.IGNORECASE)
                sources += [s.upper() for s in ids if s.upper() not in sources]
            text = _INLINE_IDS.sub("", text)
            for bare in _BARE_ID.findall(text):
                if bare in outlets and bare not in sources:
                    sources.append(bare)
            text = _BARE_ID.sub(lambda m: outlets.get(m.group(), m.group()), text)
            text = re.sub(r"\s+([.,;])", r"\1", re.sub(r"\s{2,}", " ", text)).strip()
            out.append({"text": text, "sources": sources})
    return out


def _with_articles(points: list[dict], by_id: dict) -> list[dict]:
    return [
        {"text": p["text"], "article_ids": [by_id[s].id for s in p["sources"] if s in by_id]}
        for p in points
    ]


def _list(value) -> list:
    return value if isinstance(value, list) else []


def _elsewhere(problem: dict) -> str:
    ids = problem.get("elsewhere") or []
    if not ids:
        return ""
    return f" (it is in {', '.join(ids)}: cite that too, but only if it states this point)"


NO_DIFFERENCE = {"", "none", "None", "no", "No", "n/a", "N/A", "nothing"}


def _fault(v: dict) -> str:
    """What the checker found wrong with a point: linked differently, or misleading on its own."""
    said = [v.get(k) for k in ("differs", "alone")]
    return "; ".join(
        x.strip() for x in said if isinstance(x, str) and x.strip(" .\"'") not in NO_DIFFERENCE
    )


def _shown(v: dict, point: dict, texts: dict[str, str]) -> bool:
    """The checker's proof is real: the words it copied are in the point's cited excerpts."""
    words = v.get("words")
    found = 0
    for source, quoted in (words if isinstance(words, dict) else {}).items():
        if source not in point.get("sources", []) or not isinstance(quoted, str):
            continue
        text = checks.plain_words(texts.get(source, ""))
        pieces = [checks.plain_words(x) for x in re.split(r"\.\.\.|…|\|", quoted)]
        pieces = [x for x in pieces if x]
        if not pieces or not all(x in text for x in pieces):
            return False
        found += 1
    return found > 0


def _model_check(
    data: dict | None, points: list[dict], texts: dict[str, str] | None = None
) -> checks.Check:
    """The checker model's verdicts as one check: every point supported, nothing loaded. A loaded
    word counts only if the summary really uses it (checkers also list the excerpts' words)."""
    n_points = len(points)
    summary = checks.normalise(" ".join(p["text"] for p in points))
    data = data if isinstance(data, dict) else {}
    verdicts = data.get("points")
    problems = []
    if not isinstance(verdicts, list):
        return checks.Check("model", False, {"problems": ["no verdicts in the reply"]})
    by_point = {}
    for v in verdicts:
        if isinstance(v, dict) and isinstance(v.get("point"), int):
            by_point[v["point"]] = v
    for i in range(1, n_points + 1):
        v = by_point.get(i)
        verdict = v.get("verdict") if v else None
        if not isinstance(verdict, str) or verdict not in VERDICTS:
            problems.append({"point": i, "verdict": "missing"})
        elif verdict != "supported":
            reason = v.get("reason") or _fault(v)
            problems.append({"point": i, "verdict": verdict, "reason": reason})
        elif fault := _fault(v):
            # It named a fault and passed the point all the same.
            problems.append({"point": i, "verdict": "not_supported", "reason": fault})
        elif texts is not None and not _shown(v, points[i - 1], texts):
            problems.append({"point": i, "verdict": "missing", "reason": "its proof isn't there"})
    places = {
        i: v["place"].strip().lower()
        for i, v in by_point.items()
        if 1 <= i <= n_points and isinstance(v.get("place"), str) and v["place"].strip()
    }
    if len(set(places.values())) > 1:
        for i in sorted(places):
            # Two countries in one summary: a point that names nobody and nowhere could be either.
            if not checks.named(points[i - 1]["text"]):
                reason = "it doesn't say which country it is about, and the summary covers several"
                problems.append({"point": i, "verdict": "not_supported", "reason": reason})
    for pair in _list(data.get("conflicts")):
        if (
            isinstance(pair, list)
            and len(pair) == 2
            and all(isinstance(n, int) and 1 <= n <= n_points for n in pair)
            and pair[0] != pair[1]
        ):
            reason = (
                f"points {pair[0]} and {pair[1]} can't both be true: keep the newer, or say who"
            )
            problems.append({"point": max(pair), "verdict": "not_supported", "reason": reason})
    loaded = [
        w
        for w in _list(data.get("loaded_words"))
        if isinstance(w, str) and w.strip() and checks.normalise(w) in summary
    ]
    unattributed = [c for c in _list(data.get("unattributed_claims")) if c]
    detail = {
        "problems": problems,
        "loaded_words": loaded,
        "unattributed": unattributed,
        "verdicts": verdicts,
        "repeats": [n for n in _list(data.get("repeats")) if isinstance(n, int)],
    }
    return checks.Check("model", not (problems or loaded or unattributed), detail)


def feedback(failed: list[checks.Check]) -> list[str]:
    """The problems in plain words, for the rewrite."""
    lines = []
    for c in failed:
        d = c.detail
        if c.name == "shape":
            lines += [f"format: {p}" for p in d.get("problems", [])]
        elif c.name == "citations":
            lines += [
                f"point {p['point']} must cite only the excerpt ids given"
                for p in d.get("problems", [])
            ]
        elif c.name == "numbers":
            lines += [
                f"point {p['point']}: the number {p['number']} is not in its cited excerpts"
                + _elsewhere(p)
                for p in d.get("problems", [])
            ]
        elif c.name == "dates":
            lines += [f"point {p['point']}: {p['date']}" for p in d.get("problems", [])]
        elif c.name == "quotes":
            lines += [
                f'point {p["point"]}: the quotation "{p["quote"]}" is not word for word '
                "in its cited excerpts"
                for p in d.get("problems", [])
            ]
        elif c.name == "speaker":
            lines += [
                f"point {p['point']}: {', '.join(p['words'])} are the outlet's words about the "
                "person, not something they said: leave that part out"
                for p in d.get("problems", [])
            ]
        elif c.name == "names":
            lines += [
                f'point {p["point"]}: "{p["name"]}" is not named in its cited excerpts'
                + _elsewhere(p)
                for p in d.get("problems", [])
            ]
        elif c.name == "model":
            for p in d.get("problems", []):
                if isinstance(p, str):  # about the whole reply, not one point
                    lines.append(p)
                    continue
                why = f": {p['reason']}" if p.get("reason") else ""
                lines.append(f"point {p['point']} was judged {p['verdict']}{why}")
            lines += [f"loaded wording: {w}" for w in d.get("loaded_words", [])]
            lines += [
                f"claim stated as fact without saying who claims it: {u}"
                for u in d.get("unattributed", [])
            ]
        elif c.name in ("writer", "checker"):
            lines.append(f"{c.name}: {d.get('error', 'failed')}")
    return lines


def _ask(complete_fn: Complete, facts: dict, role: str, system: str, message: str):
    """One model call. Its provider failing is Trouble, not a verdict on the summary."""
    try:
        reply = complete_fn(role, system, message, max_tokens=1500)
    except RateLimited:
        raise
    except AIError as exc:
        raise Trouble(f"{role}: {exc}"[:500]) from None
    facts[role] = reply.label
    used = facts["usage"].setdefault(role, {"calls": 0, "input": 0, "output": 0})
    used["calls"] += 1
    used["input"] += getattr(reply, "input_tokens", 0) or 0
    used["output"] += getattr(reply, "output_tokens", 0) or 0
    return reply


def _without_repeats(points: list[dict], check: checks.Check) -> list[dict]:
    """Only for a summary that passed: points the checker says repeat another, left out while at
    least MIN_BULLETS stay. Nothing is written anew, and nothing said is lost."""
    again = [n for n in check.detail.get("repeats", []) if 1 <= n <= len(points)]
    keep = [p for i, p in enumerate(points, 1) if i not in again]
    return keep if len(keep) >= checks.MIN_BULLETS else points


def _missing(check: checks.Check) -> bool:
    """The checker left some verdicts out and objected to nothing else."""
    d = check.detail
    problems = d.get("problems", [])
    return bool(problems) and all(
        p == "no verdicts in the reply" or (isinstance(p, dict) and p["verdict"] == "missing")
        for p in problems
    )


def summarise(
    articles: list[Article], complete_fn: Complete = complete
) -> tuple[list[dict], list[tuple[int, checks.Check]], dict]:
    """Write and check one story's summary. Returns (points or [] on failure, every check with
    its attempt, facts for the record). RateLimited and Trouble propagate: nothing is decided."""
    chosen = eligibility.passages(articles)
    by_id = prompts.passage_ids(chosen)
    texts = {pid: prompts.passage_text(a) for pid, a in by_id.items()}
    outlets = {pid: a.source for pid, a in by_id.items()}
    key = tuple(a.id for a in chosen)
    record: list[tuple[int, checks.Check]] = []
    facts = {
        "article_ids": [a.id for a in chosen],
        "writer": None,
        "checker": None,
        "attempts": 0,
        "draft": [],  # the last draft, kept with a failure so it can be looked at
        "usage": {},
    }
    notes: list[str] = []
    points: list[dict] = []
    parked = _parked.pop(key, None)
    if parked:
        record, facts, points = parked["record"], parked["facts"], parked["points"]
    for attempt in range(facts["attempts"] or 1, ATTEMPTS + 1):
        facts["attempts"] = attempt
        if not (parked and attempt == parked["facts"]["attempts"]):
            draft = _ask(
                complete_fn,
                facts,
                "writer",
                prompts.WRITER_SYSTEM,
                prompts.writer_message(by_id, notes, points),
            )
            points = _points(draft.data, outlets)
        parked = None
        facts["draft"] = _with_articles(points, by_id)
        results = checks.run(points, texts)
        if all(c.passed for c in results):
            for _ in range(2):  # again, once, when it leaves verdicts out
                try:
                    verdict = _ask(
                        complete_fn,
                        facts,
                        "checker",
                        prompts.CHECKER_SYSTEM,
                        prompts.checker_message(by_id, points),
                    )
                except RateLimited:
                    if len(_parked) >= 20:
                        _parked.clear()
                    _parked[key] = {"record": record, "facts": facts, "points": points}
                    raise
                if verdict.label == facts["writer"]:
                    check = checks.Check(
                        "model",
                        False,
                        {"problems": ["the checker must be a different model from the writer"]},
                    )
                    break
                check = _model_check(verdict.data, points, texts)
                if not _missing(check):
                    break
            else:
                raise Trouble("checker: verdicts or proof missing twice")
            results.append(check)
            if check.passed:
                points = _without_repeats(points, check)
                facts["draft"] = _with_articles(points, by_id)
        results.append(checks.Check("draft", True, {"points": facts["draft"]}))
        record += [(attempt, c) for c in results]
        failed = [c for c in results if not c.passed]
        if not failed:
            record.append((attempt, checks.Check("usage", True, facts["usage"])))
            return _with_articles(points, by_id), record, facts
        notes = feedback(failed)
    record.append((facts["attempts"], checks.Check("usage", True, facts["usage"])))
    return [], record, facts


def bullet_topics(points: list[dict]) -> list[dict]:
    """Each point's topics (the embedding matcher, as for articles), so a topic page can show the
    points about its topic first. Same summary, nothing left out; no model call."""
    if not points:
        return points
    from verilo_workers.enrich import topics as topic_tags
    from verilo_workers.enrich.embed import embed

    catalog = topic_tags.load()
    vectors = embed([p["text"] for p in points])
    found = topic_tags.assign(vectors, [None] * len(points), catalog)
    return [{**p, "topics": [slug for slug, _, _ in f]} for p, f in zip(points, found, strict=True)]


def _store(conn, story_id: int, points, record, facts) -> int:
    last = max((attempt for attempt, _ in record), default=0)
    failed = [c for attempt, c in record if attempt == last and not c.passed]
    status = "published" if points else "failed"
    points = bullet_topics(points)
    failure = None if points else "; ".join(feedback(failed))[:2000] or "no usable draft"
    with conn.transaction():
        if points:
            conn.execute(
                """update public.story_summaries set status = 'superseded'
                   where story_id = %s and status = 'published'""",
                (story_id,),
            )
        summary_id = conn.execute(
            """insert into public.story_summaries
                 (story_id, status, bullets, article_ids, writer, checker, attempts, failure)
               values (%s, %s, %s, %s, %s, %s, %s, %s) returning id""",
            (
                story_id,
                status,
                Jsonb(points or facts["draft"]),
                facts["article_ids"],
                facts["writer"] or ai_config.describe("writer"),
                facts["checker"],
                max(1, facts["attempts"]),
                failure,
            ),
        ).fetchone()["id"]
        for attempt, c in record:
            conn.execute(
                """insert into public.summary_checks (summary_id, attempt, check_name, passed,
                     detail) values (%s, %s, %s, %s, %s)""",
                (summary_id, attempt, c.name, c.passed, Jsonb(c.detail)),
            )
    if points:
        # A headline with a number the new summary has overtaken gives way to another.
        from verilo_workers.cluster.stories import retitle

        retitle(conn, [story_id])
    return summary_id


def _budget(conn, now: datetime, per_round: int, per_day: int, per_hour: int):
    """How many summaries may be tried now, and when not any, until when."""
    rows = conn.execute(
        "select created_at from public.story_summaries where created_at > %s order by created_at",
        (now - timedelta(days=1),),
    ).fetchall()
    times = [r["created_at"] for r in rows]
    hour = [t for t in times if t > now - timedelta(hours=1)]
    until = None
    if times and len(times) >= per_day > 0:
        until = times[len(times) - per_day] + timedelta(days=1)
    elif len(hour) >= per_hour:
        until = hour[len(hour) - per_hour] + timedelta(hours=1)
    return max(0, min(per_round, per_day - len(times), per_hour - len(hour))), until


def _note_trouble(story_id: int, exc: Exception, now: datetime) -> None:
    times = _story_waits.get(story_id, (0, now))[0] + 1
    wait = TROUBLE_WAITS[min(times, len(TROUBLE_WAITS)) - 1]
    _story_waits[story_id] = (times, now + wait)
    _trouble["in a row"] += 1
    if _trouble["in a row"] >= TROUBLE_STOP:
        _trouble.update({"in a row": 0, "until": now + TROUBLE_REST})
    print(f"summary of story {story_id} put off: {type(exc).__name__}: {exc}"[:400], flush=True)


def summarize_due(
    conn: psycopg.Connection,
    now: datetime | None = None,
    *,
    per_round: int | None = None,
    per_day: int | None = None,
    per_hour: int | None = None,
    story_ids: list[int] | None = None,
    complete_fn: Complete = complete,
) -> dict:
    """Summarise what is due. `queue` in the result counts the stories that could have a summary
    tried and weren't, and `note` says why when something holds summaries up."""
    now = now or datetime.now(UTC)
    counts = {"published": 0, "failed": 0, "waiting": 0, "ineligible": 0, "queue": 0, "note": ""}
    if complete_fn is complete:
        try:
            ai_config.role("writer"), ai_config.role("checker")
        except (AIError, ValueError) as exc:
            print(f"summaries off: {exc}", flush=True)
            counts["note"] = "summaries off: no AI model set"
            return counts
    per_round = _limit("PER_ROUND", 3) if per_round is None else per_round
    per_day = _limit("PER_DAY", 60) if per_day is None else per_day
    per_hour = _limit("PER_HOUR", 12) if per_hour is None else per_hour
    budget, until = _budget(conn, now, per_round, per_day, per_hour)
    if until:
        counts["note"] = f"summaries at their limit until {until:%H:%M} UTC"
    if _trouble["until"] and _trouble["until"] > now and complete_fn is complete:
        budget = 0
        counts["note"] = (
            f"summaries resting until {_trouble['until']:%H:%M} UTC: the AI provider keeps failing"
        )
    ready = []
    for row in _candidates(conn, now, story_ids):
        articles = _articles(conn, row["id"])
        if not eligibility.check(articles, _topics(conn, row["id"])).eligible:
            counts["ineligible"] += 1
        elif _due(row, articles, now) and _story_waits.get(row["id"], (0, now))[1] <= now:
            ready.append({**row, "articles": articles})
    ready = _ordered(ready)
    counts["queue"] = len(ready)
    for row in ready[:budget]:
        # No transaction stays open while the models work (see llm_topics.tag_pending).
        conn.commit()
        try:
            points, record, facts = summarise(row["articles"], complete_fn)
        except RateLimited as exc:
            print(f"summaries paused: {exc}", flush=True)
            counts["waiting"] += 1
            counts["note"] = f"summaries paused: {exc}"
            break
        except Exception as exc:  # one story's trouble never stops the others
            _note_trouble(row["id"], exc, now)
            counts["note"] = f"a summary was put off: {exc}"[:200]
            continue
        _story_waits.pop(row["id"], None)
        _trouble["in a row"] = 0
        _store(conn, row["id"], points, record, facts)
        conn.commit()
        counts["published" if points else "failed"] += 1
        counts["queue"] -= 1
    return counts
