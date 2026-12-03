-- Search that puts today's stories about the words first, forgives accents and small typos, and
-- following anything that can be searched for, or one developing story (Dec 2026 user testing).

create extension if not exists unaccent with schema extensions;
create extension if not exists pg_trgm with schema extensions;
create extension if not exists fuzzystrmatch with schema extensions;

-- unaccent() depends on a dictionary that could change, so it isn't immutable; naming the
-- dictionary makes it safe to say so, which a generated column needs.
create function public.plain(p text) returns text
language sql immutable parallel safe strict set search_path = ''
as $$ select extensions.unaccent('extensions.unaccent'::regdictionary, p) $$;

alter table public.articles drop column search;
alter table public.articles
  add column search tsvector generated always as (
    setweight(to_tsvector('english', public.plain(coalesce(title, ''))), 'A')
    || setweight(to_tsvector('english', public.plain(coalesce(snippet, ''))), 'B')
  ) stored;
create index articles_search on public.articles using gin (search);
grant select (search) on public.articles to anon, authenticated;

drop function public.search_stories(text, integer);

-- Story ids for a reader's search words. Best: how well the words match, how much of the story is
-- about them (a passing mention in one of thirty reports counts little), how widely it is covered,
-- and how new it is (half as much every three days). Newest: those really about the words, by
-- date. `p_days` limits to recent stories, really about the words (for following). Runs as the
-- caller, so it sees only what they may read; stories merged into others are left out.
create function public.search_stories(
  p_query text,
  p_limit integer default 30,
  p_sort text default 'best',
  p_days integer default null
)
returns table (story_id bigint, rank real)
language sql
stable
security invoker
set search_path = ''
as $$
  with q as (select websearch_to_tsquery('english', public.plain(left(p_query, 200))) as query),
  hits as (
    select a.story_id, max(ts_rank(a.search, q.query)) as best, count(*) as matching,
           max(a.published_at) as latest_match
    from q cross join public.articles a
    where a.search @@ q.query and a.story_id is not null
      -- Followed with a capital, a word is a name: "Arsenal" isn't a nuclear arsenal.
      and (p_days is null or not exists (
        select 1 from regexp_split_to_table(public.plain(p_query), '[^A-Za-z0-9]+') as w (word)
        where w.word ~ '^[A-Z]' and w.word <> 'OR'
          and strpos(public.plain(a.title || ' ' || a.snippet), w.word) = 0))
    group by a.story_id
  ),
  scored as (
    select h.story_id, st.last_published_at,
           to_tsvector('english', public.plain(st.title)) @@ q.query as in_title,
           h.matching::real / greatest(st.article_count, 1) as share,
           h.best, st.outlet_count
    from hits h
    join public.stories st on st.id = h.story_id
    cross join q
    where st.merged_into is null
      and (p_days is null or st.last_published_at > now() - make_interval(days => p_days))
  )
  select s.story_id,
         (s.best * ln(2 + s.outlet_count) * (0.2 + 0.8 * least(1, s.share))
          * (case when s.in_title then 1.6 else 1 end)
          * (0.12 + 0.88 * power(0.5,
              greatest(0, extract(epoch from now() - s.last_published_at)) / 259200.0)))::real
  from scored s
  where p_sort <> 'newest' and p_days is null or s.in_title or s.share >= 0.34
  order by case when p_sort = 'newest' then extract(epoch from s.last_published_at) end desc
             nulls last, 2 desc, s.last_published_at desc
  limit least(greatest(p_limit, 1), 50);
$$;

-- The words as they were probably meant, when a search finds nothing: each word no recent headline
-- has becomes the closest one headlines do have. Null when there is nothing to change.
create function public.search_suggestion(p_query text)
returns text
language sql
stable
security invoker
set search_path = ''
as $$
  with asked as (
    select w.word, w.at
    from regexp_split_to_table(lower(public.plain(left(p_query, 100))), '[^a-z0-9]+')
         with ordinality as w (word, at)
    where w.word <> '' and w.at <= 8
  ),
  known as (
    select w.word, count(*) as n
    from public.articles a
    cross join regexp_split_to_table(lower(public.plain(a.title)), '[^a-z0-9]+') as w (word)
    where a.published_at > now() - interval '21 days' and char_length(w.word) >= 4
    group by w.word having count(*) >= 2
  ),
  fixed as (
    select a.at, a.word,
      case
        when char_length(a.word) < 4 or exists (select 1 from known k where k.word = a.word)
          then a.word
        else coalesce((
          select k.word from known k
          where abs(char_length(k.word) - char_length(a.word)) <= 2
            and left(k.word, 1) = left(a.word, 1)
            and extensions.levenshtein(k.word, a.word)
                <= case when char_length(a.word) >= 8 then 2 else 1 end
          order by extensions.levenshtein(k.word, a.word), k.n desc limit 1), a.word)
      end as better
    from asked a
  )
  select case when bool_or(better <> word) then string_agg(better, ' ' order by at) end from fixed;
$$;

-- What a reader follows beyond topics and outlets: words, or one developing story.
create table public.reader_follows (
  id bigint generated always as identity primary key,
  user_id uuid not null references auth.users (id) on delete cascade,
  query text check (char_length(query) between 2 and 60),
  story_id bigint references public.stories (id) on delete cascade,
  created_at timestamptz not null default now(),
  check ((query is null) <> (story_id is null))
);
create unique index reader_follows_query on public.reader_follows (user_id, lower(query))
  where query is not null;
create unique index reader_follows_story on public.reader_follows (user_id, story_id)
  where story_id is not null;
create index reader_follows_of_story on public.reader_follows (story_id);

alter table public.reader_follows enable row level security;
create policy "Own follows" on public.reader_follows for all to authenticated
  using ((select auth.uid()) = user_id) with check ((select auth.uid()) = user_id);
revoke all on public.reader_follows from anon;
revoke truncate on public.reader_follows from authenticated;
grant select, insert, delete on public.reader_follows to authenticated;
grant all on public.reader_follows to service_role;

-- The newest stories for each set of words followed.
create function public.followed_stories(p_queries text[], p_each integer default 3)
returns table (query text, story_id bigint, rank real)
language sql
stable
security invoker
set search_path = ''
as $$
  select q.query, s.story_id, s.rank
  from unnest(p_queries[1:20]) as q (query)
  cross join lateral public.search_stories(q.query, least(p_each, 5), 'best', 4) s;
$$;

-- Where a followed story has got to: the latest of it and the stories that continue it.
create function public.latest_of(p_stories bigint[])
returns table (root bigint, story_id bigint)
language sql
stable
security invoker
set search_path = ''
as $$
  with recursive chain (root, id, hop) as (
    select s, s, 0 from unnest(p_stories[1:20]) as s
    union
    select c.root, n.id, c.hop + 1
    from chain c
    join public.stories n on n.follows = c.id
      or n.id = (select m.merged_into from public.stories m where m.id = c.id)
    where c.hop < 12
  )
  select distinct on (c.root) c.root, st.id
  from chain c join public.stories st on st.id = c.id
  where st.merged_into is null
  order by c.root, st.last_published_at desc;
$$;

revoke execute on function public.followed_stories, public.latest_of, public.search_stories,
  public.search_suggestion from public;
grant execute on function public.followed_stories, public.latest_of, public.search_stories,
  public.search_suggestion to anon, authenticated, service_role;

alter table public.sources drop constraint sources_country_check;
alter table public.sources add constraint sources_country_check check (country in (
  'US', 'CA', 'GB', 'IE', 'DE', 'FR', 'BE', 'UA', 'NL', 'IT', 'ES', 'PL', 'EE', 'GR', 'CY', 'QA',
  'AE', 'SA', 'IL', 'TR', 'ZA', 'KE', 'NG', 'GH', 'IN', 'PK', 'BD', 'LK', 'JP', 'KR', 'HK', 'TW',
  'SG', 'PH', 'MY', 'ID', 'TH', 'AU', 'NZ', 'MX', 'BR', 'AR', 'CO', 'INT'));
