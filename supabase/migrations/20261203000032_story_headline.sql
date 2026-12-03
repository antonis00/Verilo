-- Which outlet a story's headline came from, so the front page shows the story's own headline
-- unless the reader hid that outlet. It used to compare the headline's text with each outlet's
-- newest report, so a story whose headline outlet had published again, or whose headline had lost
-- an agency prefix, was shown under a neighbouring article's headline (Dec 2026 user testing: 5 of
-- 24 front-page stories). Each article also carries how close it is to its story's centre, so a
-- stand-in headline is the closest report.

alter table public.stories
  add column title_source_id bigint references public.sources (id) on delete set null;
grant select (title_source_id) on public.stories to anon, authenticated;

update public.stories st set title_source_id = (
  select a.source_id from public.articles a
  where a.story_id = st.id and lower(right(a.title, char_length(st.title))) = lower(st.title)
  order by (a.kind = 'news') desc, a.published_at limit 1)
where st.merged_into is null;

create or replace view public.story_cards with (security_invoker = true) as
select
  st.id,
  st.title,
  st.first_published_at,
  st.last_published_at,
  st.article_count,
  st.outlet_count,
  st.follows,
  st.places,
  coalesce(
    (select jsonb_agg(jsonb_build_object(
        'id', a.id, 'source_id', a.source_id, 'source', s.name, 'tier', s.tier,
        'lean', s.lean, 'country', s.country, 'region', s.region, 'kind', a.kind,
        'title', a.title, 'snippet', a.snippet, 'url', a.url, 'published_at', a.published_at,
        'sim', a.story_similarity)
        order by s.tier, a.published_at)
     from public.articles a join public.sources s on s.id = a.source_id
     where a.story_id = st.id),
    '[]'::jsonb) as articles,
  coalesce(
    (select array_agg(t.topic_id order by t.articles desc)
     from public.story_topics t
     where t.story_id = st.id
       and (st.article_count = 1
            or (t.articles >= 2 and t.articles >= 0.2 * st.article_count))),
    '{}') as topic_ids,
  (select jsonb_build_object('bullets', ss.bullets, 'writer', ss.writer, 'checker', ss.checker,
            'created_at', ss.created_at)
   from public.story_summaries ss
   where ss.story_id = st.id and ss.status = 'published') as summary,
  st.title_source_id
from public.stories st
where st.merged_into is null;

create or replace view public.story_cards_brief with (security_invoker = true) as
select
  st.id,
  st.title,
  st.first_published_at,
  st.last_published_at,
  st.article_count,
  st.outlet_count,
  st.follows,
  st.places,
  coalesce(
    (select jsonb_agg(x.card order by x.tier, x.published_at)
     from (
       select distinct on (a.source_id)
         s.tier, a.published_at,
         jsonb_build_object(
           'id', a.id, 'source_id', a.source_id, 'source', s.name, 'tier', s.tier,
           'lean', s.lean, 'country', s.country, 'region', s.region, 'kind', a.kind,
           'title', a.title, 'snippet', left(a.snippet, 220), 'url', a.url,
           'published_at', a.published_at, 'sim', a.story_similarity) as card
       from public.articles a join public.sources s on s.id = a.source_id
       where a.story_id = st.id
       order by a.source_id, (a.kind = 'news') desc, a.published_at desc
     ) x),
    '[]'::jsonb) as articles,
  coalesce(
    (select array_agg(t.topic_id order by t.articles desc)
     from public.story_topics t
     where t.story_id = st.id
       and (st.article_count = 1
            or (t.articles >= 2 and t.articles >= 0.2 * st.article_count))),
    '{}') as topic_ids,
  (select jsonb_build_object('bullets', ss.bullets, 'writer', ss.writer, 'checker', ss.checker,
            'created_at', ss.created_at)
   from public.story_summaries ss
   where ss.story_id = st.id and ss.status = 'published') as summary,
  st.title_source_id
from public.stories st
where st.merged_into is null;
