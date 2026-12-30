alter table public.cities add column parent_id uuid references public.cities (id);
alter table public.cities add constraint cities_not_own_parent check (parent_id is distinct from id);
create index cities_parent on public.cities (parent_id);

create function private.city_ids(p_slugs text[]) returns setof uuid
language sql stable
security invoker
set search_path = ''
as $$
  select c.id from public.cities c
  left join public.cities parent on parent.id = c.parent_id
  where c.slug = any (p_slugs) or parent.slug = any (p_slugs)
$$;

revoke execute on function private.city_ids from public;
grant execute on function private.city_ids to anon, authenticated;

drop function public.search_events(text, text[], text[], date, date, boolean, text, integer, integer, text[], text);

create function public.search_events(
  p_q text default null,
  p_cities text[] default null,
  p_categories text[] default null,
  p_from date default null,
  p_to date default null,
  p_free boolean default null,
  p_sort text default 'date',
  p_limit integer default 20,
  p_offset integer default 0,
  p_areas text[] default null,
  p_place text default null,
  p_known_days boolean default false
) returns table (
  public_id text,
  name text,
  city_slug text,
  city_name text,
  category_slug text,
  category_name text,
  venue_name text,
  is_free boolean,
  fee_text text,
  event_status text,
  next_starts_on date,
  next_ends_on date,
  next_start_time time,
  next_end_time time,
  audiences text[],
  last_verified_at timestamptz,
  published_at timestamptz,
  source_names text[],
  next_days_known boolean,
  total_count bigint
)
language sql stable
security invoker
set search_path = ''
as $$
  with bounds as (
    select coalesce(p_from, (now() at time zone 'Asia/Tokyo')::date) as d_from,
           coalesce(p_to, date '9999-12-31') as d_to,
           now() at time zone 'Asia/Tokyo' as local_now
  ),
  matched as (
    select e.*, ev.venue_name, ev.is_free, ev.fee_text, ev.event_status::text as event_status, ev.audiences,
      next_occ.starts_on as next_starts_on, next_occ.ends_on as next_ends_on,
      next_occ.start_time as next_start_time, next_occ.end_time as next_end_time, next_occ.days_known as next_days_known, next_occ.ended
    from public.entities e
    join public.events ev on ev.entity_id = e.id
    cross join bounds b
    cross join lateral (
      select o.starts_on, o.ends_on, o.start_time, o.end_time, o.days_known,
        case
          when o.starts_on = o.ends_on and o.start_time is not null and o.end_time is not null
            then o.ends_on + o.end_time + case when o.end_time < o.start_time then interval '1 day' else interval '0' end
          else o.ends_on + time '24:00'
        end <= b.local_now as ended
      from public.event_occurrences o
      where o.event_id = e.id and o.ends_on >= b.d_from and o.starts_on <= b.d_to
        and (o.days_known or not p_known_days or o.starts_on >= b.d_from)
      order by ended, o.starts_on, o.start_time nulls first
      limit 1
    ) next_occ
    where e.kind = 'event'
      and e.status in ('published', 'stale')
      and (p_q is null or p_q = '' or e.search_text operator(extensions.&@~) extensions.pgroonga_query_escape(p_q))
      and (p_cities is null or cardinality(p_cities) = 0
        or e.city_id in (select private.city_ids(p_cities)))
      and (p_categories is null or cardinality(p_categories) = 0
        or e.category_id in (select g.id from public.categories g where g.kind = 'event' and g.slug = any (p_categories)))
      and (p_free is null or ev.is_free = p_free)
      and (p_place is null or ev.place_id = (select pe.id from public.entities pe where pe.public_id = p_place))
      and (p_areas is null or cardinality(p_areas) = 0 or exists (
        select 1 from public.entity_areas ea join public.areas ar on ar.id = ea.area_id
        where ea.entity_id = e.id and ar.slug = any (p_areas)))
  )
  select m.public_id, m.name, c.slug, c.name, g.slug, g.name, m.venue_name, m.is_free, m.fee_text, m.event_status,
    m.next_starts_on, m.next_ends_on, m.next_start_time, m.next_end_time, m.audiences, m.last_verified_at,
    m.published_at,
    array(
      select distinct s.name from public.entity_sources es join public.sources s on s.id = es.source_id
      where es.entity_id = m.id order by s.name
    ),
    m.next_days_known,
    count(*) over ()
  from matched m
  cross join bounds b
  left join public.cities c on c.id = m.city_id
  left join public.categories g on g.id = m.category_id
  order by
    case when p_sort = 'new' then m.published_at end desc nulls last,
    m.ended,
    case when m.next_starts_on >= b.d_from then m.next_starts_on else least(m.next_ends_on, b.d_from + 7) end,
    m.next_ends_on, m.next_start_time nulls first, m.name, m.public_id
  limit greatest(least(p_limit, 100), 1) offset greatest(p_offset, 0)
$$;

grant execute on function public.search_events to anon, authenticated;

create or replace function public.search_places(
  p_kind public.entity_kind,
  p_q text default null,
  p_cities text[] default null,
  p_categories text[] default null,
  p_amenities text[] default null,
  p_free boolean default null,
  p_sort text default 'name',
  p_limit integer default 20,
  p_offset integer default 0,
  p_areas text[] default null
) returns table (
  public_id text,
  name text,
  city_slug text,
  city_name text,
  category_slug text,
  category_name text,
  area_names text[],
  address text,
  hours_text text,
  fee_text text,
  is_free boolean,
  amenities jsonb,
  last_verified_at timestamptz,
  published_at timestamptz,
  source_names text[],
  total_count bigint
)
language sql stable
security invoker
set search_path = ''
as $$
  select e.public_id, e.name, c.slug, c.name, g.slug, g.name,
    array(
      select a.name from public.entity_areas ea join public.areas a on a.id = ea.area_id
      where ea.entity_id = e.id order by a.name
    ),
    p.address, p.hours_text, p.fee_text, p.is_free,
    coalesce(
      (select jsonb_object_agg(pa.amenity, pa.value) from public.place_amenities pa where pa.place_id = e.id),
      '{}'::jsonb
    ),
    e.last_verified_at, e.published_at,
    array(
      select distinct s.name from public.entity_sources es join public.sources s on s.id = es.source_id
      where es.entity_id = e.id order by s.name
    ),
    count(*) over ()
  from public.entities e
  join public.places p on p.entity_id = e.id
  left join public.cities c on c.id = e.city_id
  left join public.categories g on g.id = e.category_id
  where e.kind = p_kind
    and e.status in ('published', 'stale')
    and (p_q is null or p_q = '' or e.search_text operator(extensions.&@~) extensions.pgroonga_query_escape(p_q))
    and (p_cities is null or cardinality(p_cities) = 0 or e.city_id in (select private.city_ids(p_cities)))
    and (p_categories is null or cardinality(p_categories) = 0 or g.slug = any (p_categories))
    and (p_free is null or p.is_free = p_free)
    and (p_areas is null or cardinality(p_areas) = 0 or exists (
      select 1 from public.entity_areas ea join public.areas ar on ar.id = ea.area_id
      where ea.entity_id = e.id and ar.slug = any (p_areas)))
    and (
      p_amenities is null or cardinality(p_amenities) = 0
      or (
        select count(*) from public.place_amenities pa
        where pa.place_id = e.id and pa.amenity = any (p_amenities) and pa.value = 'yes'
      ) = cardinality(p_amenities)
    )
  order by
    case when p_sort = 'new' then e.published_at end desc nulls last,
    c.sort_order, e.name
  limit greatest(least(p_limit, 100), 1) offset greatest(p_offset, 0)
$$;

create or replace function public.region_counts(p_slug text) returns table (
  kind text,
  category_slug text,
  category_name text,
  count bigint
)
language sql stable
security invoker
set search_path = ''
as $$
  select e.kind::text, g.slug, g.name, count(*)
  from public.entities e
  left join public.categories g on g.id = e.category_id
  where e.status in ('published', 'stale')
    and (
      e.city_id in (select private.city_ids(array[p_slug]))
      or exists (
        select 1 from public.entity_areas ea join public.areas ar on ar.id = ea.area_id
        where ea.entity_id = e.id and ar.slug = p_slug
      )
    )
    and (
      e.kind <> 'event'
      or exists (
        select 1 from public.event_occurrences o
        where o.event_id = e.id and o.ends_on >= (now() at time zone 'Asia/Tokyo')::date
      )
    )
  group by 1, 2, 3
  order by 1, 4 desc
$$;

drop function public.list_regions();

create function public.list_regions() returns table (
  slug text,
  name text,
  region_type text,
  description text,
  sort_order integer,
  parent_slug text
)
language sql stable
security invoker
set search_path = ''
as $$
  select c.slug, c.name, 'city', null::text, c.sort_order, parent.slug
  from public.cities c left join public.cities parent on parent.id = c.parent_id
  union all
  select a.slug, a.name, 'area', a.description, 1000, null::text from public.areas a
  order by 5, 2
$$;

grant execute on function public.list_regions to anon, authenticated;

create or replace function public.get_entity(p_public_id text) returns jsonb
language sql stable
security invoker
set search_path = ''
as $$
  select jsonb_build_object(
    'public_id', e.public_id,
    'kind', e.kind,
    'status', e.status,
    'name', e.name,
    'summary', e.summary,
    'city', case when c.id is null then null else jsonb_build_object('slug', c.slug, 'name', c.name,
      'parent', (select jsonb_build_object('slug', pc.slug, 'name', pc.name) from public.cities pc where pc.id = c.parent_id)) end,
    'category', case when g.id is null then null else jsonb_build_object('slug', g.slug, 'name', g.name) end,
    'areas', coalesce((
      select jsonb_agg(jsonb_build_object('slug', a.slug, 'name', a.name) order by a.name)
      from public.entity_areas ea join public.areas a on a.id = ea.area_id where ea.entity_id = e.id
    ), '[]'::jsonb),
    'last_verified_at', e.last_verified_at,
    'last_fetched_at', e.last_fetched_at,
    'first_seen_at', e.first_seen_at,
    'event', (
      select jsonb_build_object(
        'event_status', ev.event_status,
        'venue_name', ev.venue_name,
        'address', ev.address,
        'is_free', ev.is_free,
        'fee_text', ev.fee_text,
        'audiences', ev.audiences,
        'official_url', ev.official_url,
        'application_url', ev.application_url,
        'place_public_id', (select pe.public_id from public.entities pe where pe.id = ev.place_id and pe.status in ('published', 'stale')),
        'place_kind', (select pe.kind from public.entities pe where pe.id = ev.place_id and pe.status in ('published', 'stale')),
        'occurrences', coalesce((
          select jsonb_agg(jsonb_build_object(
            'starts_on', o.starts_on, 'ends_on', o.ends_on, 'start_time', o.start_time, 'end_time', o.end_time,
            'days_known', o.days_known
          ) order by o.starts_on, o.start_time)
          from public.event_occurrences o where o.event_id = ev.entity_id
        ), '[]'::jsonb)
      )
      from public.events ev where ev.entity_id = e.id
    ),
    'place', (
      select jsonb_build_object(
        'address', p.address,
        'latitude', case when e.field_origins -> 'latitude' ->> 'matched' is distinct from 'address'
          then extensions.st_y(p.location::extensions.geometry) end,
        'longitude', case when e.field_origins -> 'latitude' ->> 'matched' is distinct from 'address'
          then extensions.st_x(p.location::extensions.geometry) end,
        'hours_text', p.hours_text,
        'closed_days_text', p.closed_days_text,
        'is_free', p.is_free,
        'fee_text', p.fee_text,
        'reservation_text', p.reservation_text,
        'conditions_text', p.conditions_text,
        'access_text', p.access_text,
        'official_url', p.official_url,
        'amenities', coalesce((
          select jsonb_object_agg(pa.amenity, pa.value) from public.place_amenities pa where pa.place_id = p.entity_id
        ), '{}'::jsonb)
      )
      from public.places p where p.entity_id = e.id
    ),
    'sources', coalesce((
      select jsonb_agg(jsonb_build_object(
        'name', s.name, 'url', es.source_url, 'retrieved_at', es.last_seen_at, 'license', s.license,
        'attribution', s.attribution
      ) order by s.name)
      from public.entity_sources es join public.sources s on s.id = es.source_id where es.entity_id = e.id
    ), '[]'::jsonb)
  )
  from public.entities e
  left join public.cities c on c.id = e.city_id
  left join public.categories g on g.id = e.category_id
  where e.public_id = p_public_id and e.status in ('published', 'stale')
$$;
