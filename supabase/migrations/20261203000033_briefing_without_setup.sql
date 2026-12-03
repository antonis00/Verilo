-- A reader who turned the daily briefing on gets it, whether or not they finished the welcome
-- wizard: turning it on is the choice (it used to say "Saved. Your briefing comes at 7" and never
-- send one).
create or replace function public.due_briefings(
  p_now timestamptz,
  p_only uuid[] default null,
  p_limit integer default 200
)
returns table (user_id uuid, email text, send_length text, local_date date)
language sql
stable
security definer
set search_path = ''
as $$
  with candidates as materialized (
    select ds.user_id, ds.send_hour, ds.length, ds.time_zone
    from public.digest_settings ds
    where ds.enabled
      and ds.time_zone in (select name from pg_catalog.pg_timezone_names)
      and (p_only is null or ds.user_id = any (p_only))
  ),
  local as materialized (
    select c.*, (p_now at time zone c.time_zone) as at_local from candidates c
  )
  select l.user_id, u.email::text, l.length, l.at_local::date
  from local l
  join auth.users u on u.id = l.user_id
  where u.email is not null
    and extract(hour from l.at_local) >= l.send_hour
    and extract(hour from l.at_local) < l.send_hour + 3
    and not exists (
      select 1 from public.digests d
      where d.user_id = l.user_id
        and d.local_date = l.at_local::date
        and not (
          (d.status = 'failed' and d.attempts < 3)
          or (d.status = 'sending' and d.created_at < now() - interval '15 minutes')
        )
    )
  order by l.user_id
  limit greatest(1, least(p_limit, 1000));
$$;
