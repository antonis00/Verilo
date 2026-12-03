"""The code checks and the eligibility rule, offline."""

from datetime import UTC, datetime, timedelta

from verilo_workers.summarize import checks, eligibility
from verilo_workers.summarize.eligibility import Article
from verilo_workers.summarize.run import _model_check, feedback

PASSAGES = {
    "A1": 'Reuters: Quake kills 1,204 in Turkey. Officials said "rescue work will continue" '
    "in Hatay province.",
    "A2": "BBC News: Erdogan visits Hatay. The president said 3.5 million people were affected.",
}


def by_name(results):
    return {c.name: c for c in results}


def test_a_faithful_summary_passes_every_check():
    points = [
        {"text": "The quake killed 1204 people in Turkey, Reuters reports.", "sources": ["A1"]},
        {"text": 'Officials said "rescue work will continue" in Hatay.', "sources": ["A1"]},
        {"text": "Erdogan said 3.5 million people were affected.", "sources": ["A2"]},
    ]
    assert all(c.passed for c in checks.run(points, PASSAGES))


def test_numbers_names_and_quotes_must_be_in_the_cited_excerpt_not_just_any():
    points = [
        {"text": "The quake killed 1,300 people.", "sources": ["A1"]},
        {"text": "In Hatay, Erdogan met survivors.", "sources": ["A1"]},  # Erdogan is in A2
        {"text": 'He said "we will rebuild every home".', "sources": ["A2"]},
    ]
    r = by_name(checks.run(points, PASSAGES))
    assert [(p["point"], p["number"]) for p in r["numbers"].detail["problems"]] == [(1, "1,300")]
    assert r["names"].detail["problems"] == [{"point": 2, "name": "Erdogan", "elsewhere": ["A2"]}]
    assert r["quotes"].detail["problems"][0]["quote"] == "we will rebuild every home"
    lines = feedback([c for c in r.values() if not c.passed])
    assert any("1,300" in line for line in lines)
    assert any("it is in A2" in line for line in lines)
    assert any("Erdogan" in line for line in lines)


def test_citations_must_be_given_and_known_and_the_shape_sensible():
    r = by_name(checks.run([{"text": "Something.", "sources": ["A9"]}], PASSAGES))
    assert not r["citations"].passed
    assert not r["shape"].passed
    r = by_name(checks.run([{"text": "x", "sources": []}] * 3, PASSAGES))
    assert not r["citations"].passed


def test_curly_quotes_dashes_and_thousands_separators_are_read_alike():
    assert checks.numbers("1,204 and 3.5% on 19 Nov.") == {"1204", "3.5", "19"}
    assert checks.normalise("“rescue — work”") == '"rescue - work"'


def test_the_checker_model_must_support_every_point_and_loaded_words_must_be_its_own():
    points = [{"text": "Officials said aid arrived."}, {"text": "Rescuers searched."}]
    ok = {
        "points": [{"point": 1, "verdict": "supported"}, {"point": 2, "verdict": "supported"}],
        "loaded_words": ["slammed"],  # not in the summary: the checker read it in an excerpt
        "unattributed_claims": [],
    }
    assert _model_check(ok, points).passed
    ok["loaded_words"] = ["Rescuers"]
    assert not _model_check(ok, points).passed
    ok["loaded_words"] = []
    ok["points"][1]["verdict"] = "not_supported"
    assert not _model_check(ok, points).passed
    assert not _model_check({"points": [{"point": 1, "verdict": "supported"}]}, points).passed
    assert not _model_check(None, points).passed


NOW = datetime(2026, 11, 19, 12, tzinfo=UTC)


def art(i, source_id, tier, lean, kind="news", snippet="x"):
    return Article(
        i, source_id, f"S{source_id}", tier, lean, kind, f"T{i}", snippet, NOW - timedelta(hours=i)
    )


def test_eligibility_needs_three_reputable_outlets_a_tier_one_and_two_leans():
    good = [art(1, 1, 1, "center"), art(2, 2, 2, "lean_left"), art(3, 3, 2, "lean_right")]
    assert eligibility.check(good, set()).eligible
    # Opinion and tier 3 don't count.
    weak = [*good[:2], art(3, 3, 3, "lean_right"), art(4, 4, 2, "right", kind="opinion")]
    assert eligibility.check(weak, set()).reason == "1 more independent reputable source(s)"
    no_wire = [art(1, 1, 2, "center"), art(2, 2, 2, "lean_left"), art(3, 3, 2, "right")]
    assert "wire service" in eligibility.check(no_wire, set()).reason
    one_side = [art(1, 1, 1, "lean_left"), art(2, 2, 2, "left"), art(3, 3, 2, "lean_left")]
    assert "lean group" in eligibility.check(one_side, set()).reason
    # Sensitive topics need four.
    assert not eligibility.check(good, {"elections"}).eligible


def test_passages_take_one_per_outlet_tier_one_first_and_mix_leans():
    arts = [
        art(1, 1, 1, "center", snippet="short"),
        art(2, 1, 1, "center", snippet="longer one"),
        art(3, 2, 2, "lean_left"),
        art(4, 3, 2, "lean_left"),
        art(5, 4, 2, "right"),
        art(6, 5, 3, "right"),
    ]
    chosen = eligibility.passages(arts)
    assert chosen[0].id == 1  # the outlet's newest report (art 1 is an hour newer than art 2)
    assert len({a.source_id for a in chosen}) == len(chosen) == 4  # tier 3 left out
    assert {eligibility.LEAN_GROUP[a.lean] for a in chosen[:3]} == {"centre", "left", "right"}


def test_passages_leave_out_reports_overtaken_by_newer_coverage():
    # Art i is i hours old: art 60 is from 2.5 days before the newest report.
    arts = [art(1, 1, 1, "center"), art(2, 2, 2, "lean_left"), art(60, 3, 2, "right")]
    assert [a.id for a in eligibility.passages(arts)] == [1, 2]


def name_problems(text, cited):
    r = by_name(checks.run([{"text": text, "sources": ["A1"]}] * 2, {"A1": cited}))
    return sorted({p["name"] for p in r["names"].detail["problems"]})


def test_names_allow_titles_first_names_adjectives_and_spelled_out_abbreviations():
    cited = (
        "Reuters: Trump and Vance meet U.S. allies. Iran and Israel trade strikes; "
        "the UN calls for calm."
    )
    assert name_problems("President Donald Trump met Vice President JD Vance.", cited) == []
    assert name_problems("The United States said Iranian and Israeli forces clashed.", cited) == []
    assert name_problems("The United Nations called for calm.", cited) == []


def test_names_still_catch_people_and_places_the_excerpts_never_mention():
    cited = "Reuters: Trump meets allies in Paris."
    assert name_problems("Joe Biden met allies in Paris.", cited) == ["Biden", "Joe"]
    assert name_problems("Trump told DealBook he met allies.", cited) == ["DealBook"]
    assert name_problems("The European Union met in Paris.", cited) == ["European", "Union"]
    # A name at the start of a sentence counts when it's more than one word.
    assert name_problems("Emmanuel Macron hosted Trump.", cited) == ["Emmanuel", "Macron"]


# Real failures from the first live week (Nov 2026 review), each a false alarm, not invention.


def passing(text, cited):
    return all(c.passed for c in checks.run([{"text": text, "sources": ["A1"]}] * 2, {"A1": cited}))


def test_the_day_an_excerpt_was_published_is_not_when_it_happened():
    from verilo_workers.summarize.prompts import format_passages, passage_text

    when = datetime(2026, 11, 24, 9, 30, tzinfo=UTC)  # a Tuesday
    a = Article(1, 1, "BBC News", 1, "center", "news", "Talks end", "Talks ended.", when)
    assert not passing("Talks ended on 24 November 2026.", passage_text(a))
    assert "published 24 November 2026" in format_passages({"A1": a})
    assert "09:30" not in format_passages({"A1": a})


def dates_ok(text, body, published="24 November 2026"):
    from verilo_workers.summarize.figures import date_problems

    return not date_problems(text, [f"BBC News, {published}: {body}"])


def test_dates_are_compared_by_the_day_they_mean():
    for text in ("on 24 Nov 2026", "on Nov. 24, 2026", "on 24th November", "on 24\u202fNov 2026"):
        assert dates_ok(f"It opened {text}.", "It opened on November 24.", "25 November 2026")
    assert dates_ok("It opened on 02 Dec 2026.", "It opened on Dec 2.", "2 December 2026")
    assert not dates_ok("It opened on 24 October.", "It opened on 24 November.")
    assert not dates_ok("It opened on 24 November 2025.", "It opened on 24 November.")
    # A weekday, and "yesterday", count from the day of publication.
    assert dates_ok("It opened on 23 November.", "It opened on Monday.")
    assert dates_ok("It opened on 23 November.", "It opened yesterday.")
    assert not dates_ok("It opened on 24 November.", "It opened on Monday.")
    assert not dates_ok("On Tuesday, 25 November 2026, it opened.", "Opened on November 25.")
    # A dateline says when it was filed.
    assert not dates_ok("It opened on 24 November.", "GENEVA, Nov 24 (Reuters) - It opened.")
    # Relative dates mean nothing later, except inside a quotation; "in May" must be stated too.
    assert not dates_ok("It opened on Monday.", "It opened on Monday.")
    assert not dates_ok("It opens next week.", "It opens next week.")
    both = "It opened on Monday and closes on 30 November."
    assert not dates_ok(both, "It opened on Monday and closes on 30 November.")
    assert dates_ok("It opened on Monday, 23 November.", "It opened on 23 November.")
    assert dates_ok('He said "we open on Monday".', 'He said "we open on Monday".')
    assert not dates_ok("It opened in May.", "It opened in July.")
    assert dates_ok("It may open.", "It might open.")


def wrong_numbers(text, body):
    from verilo_workers.summarize.figures import number_problems

    return number_problems(text, [f"BBC News, 24 November 2026: {body}"])


def test_numbers_are_compared_with_their_size_kind_and_currency():
    assert not wrong_numbers("It cost $3bn.", "It cost $3 billion.")
    assert not wrong_numbers("11 were hurt.", "Eleven were hurt.")
    assert not wrong_numbers("Twenty-one were hurt.", "21 were hurt.")
    assert not wrong_numbers("2.5 million people.", "2.5m people.")
    assert not wrong_numbers("Prices rose 5 percent.", "Prices rose 5%.")
    assert not wrong_numbers("1\u202f600 left.", "1,600 left.")
    assert not wrong_numbers("One of the two left.", "A man left.")  # grammar, not a count
    assert wrong_numbers("It cost $3 million.", "It cost $3 billion.")
    assert wrong_numbers("Prices rose $5.", "Prices rose 5%.")
    assert wrong_numbers("It cost €40.", "It cost $40.")
    assert wrong_numbers("Nine died.", "Six died.")
    assert wrong_numbers("24 died.", "Dozens died on November 24.")  # a date is no count


def test_names_are_matched_however_they_are_written_and_wrong_ones_still_caught():
    assert passing("He met Peña.", "AP: He met Pena.")
    assert passing("A request by Poland failed.", "AP: A Polish request failed.")
    assert passing("The UN and UK met.", "AP: United Nations and Britain officials met.")
    assert passing(
        "The National Transportation Safety Board began it.", "AP: The NTSB began an inquiry."
    )
    assert not passing("The army of Nigeria left.", "AP: The army of Niger left.")
    assert not passing("The witness Johnson spoke.", "AP: The witness John Smith spoke.")
    assert not passing("The speech by Melania Trump ended.", "AP: Donald Trump's speech ended.")
    # A name that opens a sentence, when it belongs to another excerpt.
    r = by_name(
        checks.run(
            [{"text": "Macron condemned the strike.", "sources": ["A1"]}] * 2,
            {
                "A1": "AP: Olaf Scholz condemned the strike.",
                "A2": "BBC: It angered Macron.",
            },
        )
    )
    assert r["names"].detail["problems"][0]["elsewhere"] == ["A2"]


def test_invisible_characters_and_punctuation_inside_quotes_are_ignored():
    cited = "RTE: The region is on the ⁠verge of triggering open war, officials said."
    assert passing('Officials said the region is on the "verge of triggering open war."', cited)
    cited = 'Guardian: Residents felt a "sense of hope alongside uncertainty" on Monday.'
    assert passing(
        'Residents described a "sense of hope alongside uncertainty," the Guardian said.', cited
    )
    assert checks.invisible("Neb​al") == "Nebal"


def test_spelled_out_names_adjectives_and_abbreviations_of_cited_names_pass():
    assert passing("The United States and American officials met.", "AP: U.S. officials met.")
    assert passing("French officials spoke.", "Le Monde: France's officials spoke.")
    assert passing("The SCMP reported it.", "South China Morning Post: It happened.")
    assert passing("The ICJ ruled.", "Reuters: The International Court of Justice ruled.")
    assert not passing("Officials said Dutch ships left.", "Le Monde: France's ships left.")


def reply(data, label="groq:writer"):
    from types import SimpleNamespace

    return SimpleNamespace(data=data, label=label, input_tokens=100, output_tokens=20)


STORY = [
    Article(1, 1, "BBC News", 1, "center", "news", "Quake kills 31", "31 died in Peru.", NOW),
    Article(2, 2, "Sky News", 2, "lean_right", "news", "Peru quake", "A hospital fell.", NOW),
]
GOOD = {
    "points": [
        {"text": "The quake killed 31 people in Peru.", "sources": ["A1"]},
        {"text": "A hospital fell.", "sources": ["A2"]},
    ]
}
BAD = {"points": [{"text": "The quake killed 32 people.", "sources": ["A1"]}, GOOD["points"][1]]}
YES = {
    "points": [
        {"point": 1, "verdict": "supported", "words": {"A1": "31 died in Peru"}, "differs": ""},
        {"point": 2, "verdict": "supported", "words": {"A2": "A hospital fell."}, "differs": ""},
    ]
}


def model(writer, checker):
    """A stand-in for the models: their replies in turn (an exception is raised)."""
    seen = []

    def call(role, system, message, max_tokens):
        seen.append((role, message))
        item = (writer if role == "writer" else checker).pop(0)
        if isinstance(item, Exception):
            raise item
        return reply(item, f"groq:{role}")

    call.seen = seen
    return call


def test_a_rewrite_sees_its_draft_and_the_calls_are_counted():
    from verilo_workers.summarize.run import summarise

    fake = model([BAD, GOOD], [YES])
    points, record, _ = summarise(STORY, fake)
    assert len(points) == 2
    assert "killed 32 people" in fake.seen[1][1]
    usage = next(c for _, c in record if c.name == "usage").detail
    assert usage["writer"] == {"calls": 2, "input": 200, "output": 40}
    drafts = [c.detail["points"][0]["text"] for _, c in record if c.name == "draft"]
    assert drafts == ["The quake killed 32 people.", "The quake killed 31 people in Peru."]


def test_the_checker_is_asked_again_for_verdicts_it_left_out():
    from verilo_workers.summarize.run import summarise

    partial = {"points": YES["points"][:1]}
    fake = model([GOOD], [partial, YES])
    assert summarise(STORY, fake)[0]
    assert [r for r, _ in fake.seen] == ["writer", "checker", "checker"]


def test_the_checker_must_show_the_words_and_point_out_no_difference():
    from copy import deepcopy

    from verilo_workers.summarize.run import _without_repeats

    texts = {"A1": "BBC: Quake kills 31. 31 died in Peru.", "A2": "Sky: A hospital fell."}
    points = GOOD["points"]
    assert _model_check(YES, points, texts).passed
    for change in (
        {"words": {"A1": "32 died in Peru"}},  # not in the excerpt
        {"words": {"A2": "A hospital fell"}},  # not an excerpt the point cites
        {"words": {}},
    ):
        data = deepcopy(YES)
        data["points"][0].update(change)
        check = _model_check(data, points, texts)
        assert check.detail["problems"][0]["verdict"] == "missing"
    data = deepcopy(YES)
    data["points"][0]["differs"] = "given to the mayor"
    assert _model_check(data, points, texts).detail["problems"][0]["verdict"] == "not_supported"
    data = deepcopy(YES)
    data["points"][0]["alone"] = "which country?"
    assert _model_check(data, points, texts).detail["problems"][0]["reason"] == "which country?"
    assert not _model_check({**YES, "conflicts": [[1, 2]]}, points, texts).passed
    assert _model_check({**YES, "conflicts": [[1, 1], [1, 9], 3]}, points, texts).passed
    # Two countries, and a point that names neither.
    two = [
        {"text": "The price index rose 3.8% in October.", "sources": ["A1"]},
        {"text": "Australia's inflation rose.", "sources": ["A2"]},
    ]
    where = deepcopy(YES)
    where["points"][0]["place"], where["points"][1]["place"] = "United States", "Australia"
    found = _model_check(where, two, texts).detail["problems"]
    assert [p["point"] for p in found] == [1]
    where["points"][1]["place"] = "United States"
    assert _model_check(where, two, texts).passed
    # A repeated point is left out, never below two points.
    check = _model_check({**YES, "repeats": [2, 9, "x"]}, points, texts)
    assert len(_without_repeats(points, check)) == 2
    assert _without_repeats([*points, {"text": "Again."}], check) == [points[0], {"text": "Again."}]


def test_a_rate_limited_checker_keeps_the_draft_for_next_time():
    import pytest

    from verilo_workers.ai import RateLimited
    from verilo_workers.summarize.run import summarise

    with pytest.raises(RateLimited):
        summarise(STORY, model([GOOD], [RateLimited(5)]))
    fake = model([], [YES])  # the writer isn't asked again
    assert summarise(STORY, fake)[0]


def test_a_providers_failure_is_not_the_summarys():
    import pytest

    from verilo_workers.ai import AIError
    from verilo_workers.summarize.run import Trouble, summarise

    with pytest.raises(Trouble):
        summarise(STORY, model([AIError("groq said 400")], []))


def test_malformed_replies_are_problems_not_crashes():
    from verilo_workers.summarize.run import _points

    assert _points({"points": [{"text": "x", "sources": [{"id": "A1"}, 3, "A2"]}]}) == [
        {"text": "x", "sources": ["A2"]}
    ]
    points = [{"text": "Officials said aid arrived."}]
    for data in (
        {"points": [{"point": 1, "verdict": ["supported"]}]},
        {"points": [{"point": 1, "verdict": "supported"}], "loaded_words": 3},
        {"points": [{"point": 1, "verdict": "supported"}], "unattributed_claims": True},
        [],
    ):
        _model_check(data, points)


def test_new_stories_come_first_and_every_third_place_is_an_update():
    from verilo_workers.summarize.run import _due, _ordered

    rows = [
        {"id": i, "last_status": s}
        for i, s in enumerate(["published", None, "failed", None, "published", None])
    ]
    assert [r["id"] for r in _ordered(rows)] == [1, 3, 0, 5, 2, 4]
    # Only reports that arrived since the last try are new.
    old = art(1, 1, 1, "center")
    row = {"last_status": "failed", "last_at": NOW - timedelta(hours=2), "failed_recently": 1}
    assert not _due(row, [old], NOW)
    from dataclasses import replace

    fresh = replace(old, fetched_at=NOW - timedelta(minutes=5))
    assert _due(row, [fresh], NOW)
    assert not _due({**row, "last_at": NOW - timedelta(minutes=30)}, [fresh], NOW)
    assert not _due({**row, "last_status": "published"}, [fresh], NOW)
    assert _due(
        {**row, "last_status": "published", "last_at": NOW - timedelta(hours=3)}, [fresh] * 3, NOW
    )


def test_a_story_that_keeps_failing_is_rested():
    from verilo_workers.summarize.run import _due

    row = {"last_status": None, "failed_recently": 2}
    assert not _due(row, [], NOW)
    assert _due({**row, "failed_recently": 1}, [], NOW)


def test_outlets_running_the_same_agency_copy_count_as_one_source():
    wire = (
        "Rescuers pulled 12 people from the rubble after the quake struck the coastal city at dawn."
    )
    copies = [
        art(
            1, 1, 1, "center", snippet="Officials said the death toll rose overnight to 30 people."
        ),
        art(2, 2, 2, "lean_left", snippet=wire),
        art(3, 3, 2, "center", snippet=wire + " More soon."),
        art(
            4, 4, 2, "lean_right", snippet="(Reuters) - Power was cut across the region on Monday."
        ),
        art(5, 5, 2, "right", snippet="Schools closed (Reuters) as aftershocks continued."),
    ]
    groups = eligibility.sources(copies)
    assert sorted(len(g) for g in groups) == [1, 2, 2]
    # Five outlets, three independent sources; agency copy counts as centre, so no right lean.
    verdict = eligibility.check(copies, set())
    assert verdict.outlets == 3
    assert "another lean group" in verdict.reason
    # The writer gets one excerpt per source.
    assert len(eligibility.passages(copies)) == 3
    assert eligibility.agency(copies[3]) == "Reuters"


def test_summary_points_carry_their_own_topics():
    from verilo_workers.summarize.run import bullet_topics

    points = [
        {"text": "Arsenal beat Chelsea 2-0 in the Premier League on Sunday.", "article_ids": [1]},
        {"text": "The Bank of England raised interest rates to 5 percent.", "article_ids": [2]},
    ]
    tagged = bullet_topics(points)
    assert "football" in tagged[0]["topics"]
    assert "football" not in tagged[1]["topics"]
    assert tagged[0]["text"] == points[0]["text"]
    assert bullet_topics([]) == []


def test_an_aside_about_a_person_is_not_what_they_said():
    cited = {
        "A1": "PBS NewsHour: Vance, whose own political future has been jeopardized by the party's "
        "historic defeat as he weighs a 2028 campaign, told students he had looked inward.",
        "A2": "The New York Times: Vance urges reflection after the election.",
    }
    wrong = {
        "text": "Vance said his political future was jeopardized by the historic defeat.",
        "sources": ["A1", "A2"],
    }
    right = {"text": "Vance told students he had looked inward.", "sources": ["A1"]}
    outlet = {
        "text": "PBS NewsHour reports Vance's political future has been jeopardized.",
        "sources": ["A1"],
    }
    r = by_name(checks.run([wrong, right, outlet], cited))["speaker"]
    assert [p["point"] for p in r.detail["problems"]] == [1]
    assert any("jeopardized" in line for line in feedback([r]))
