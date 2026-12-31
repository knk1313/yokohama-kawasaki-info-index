alter policy places_public_read on public.places using (exists (
  select 1 from public.entities e where e.id = places.entity_id and e.status in ('published', 'stale')));
alter policy events_public_read on public.events using (exists (
  select 1 from public.entities e where e.id = events.entity_id and e.status in ('published', 'stale')));
alter policy event_occurrences_public_read on public.event_occurrences using (exists (
  select 1 from public.entities e where e.id = event_occurrences.event_id and e.status in ('published', 'stale')));
alter policy place_amenities_public_read on public.place_amenities using (exists (
  select 1 from public.entities e where e.id = place_amenities.place_id and e.status in ('published', 'stale')));
alter policy entity_areas_public_read on public.entity_areas using (exists (
  select 1 from public.entities e where e.id = entity_areas.entity_id and e.status in ('published', 'stale')));
alter policy entity_sources_public_read on public.entity_sources using (exists (
  select 1 from public.entities e where e.id = entity_sources.entity_id and e.status in ('published', 'stale')));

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
  with shown as (
    select e.id, case when p_sort = 'new' then e.published_at end as newest, c.sort_order as city_order,
      count(*) over () as total_count
    from public.entities e
    left join public.cities c on c.id = e.city_id
    where e.kind = p_kind
      and e.status in ('published', 'stale')
      and (p_q is null or p_q = '' or e.search_text operator(extensions.&@~) extensions.pgroonga_query_escape(p_q))
      and (p_cities is null or cardinality(p_cities) = 0 or e.city_id in (select private.city_ids(p_cities)))
      and (p_categories is null or cardinality(p_categories) = 0
        or e.category_id in (select g.id from public.categories g where g.slug = any (p_categories)))
      and (p_free is null or exists (
        select 1 from public.places p where p.entity_id = e.id and p.is_free = p_free))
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
    order by newest desc nulls last, city_order, e.name, e.public_id
    limit greatest(least(p_limit, 100), 1) offset greatest(p_offset, 0)
  )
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
    shown.total_count
  from shown
  join public.entities e on e.id = shown.id
  join public.places p on p.entity_id = shown.id
  left join public.cities c on c.id = e.city_id
  left join public.categories g on g.id = e.category_id
  order by shown.newest desc nulls last, shown.city_order, e.name, e.public_id
$$;

create function public.all_region_counts() returns table (
  region_slug text,
  kind text,
  category_slug text,
  category_name text,
  count bigint
)
language sql stable
security invoker
set search_path = ''
as $$
  with listed as (
    select e.id, e.kind, e.category_id, e.city_id
    from public.entities e
    where e.status in ('published', 'stale')
      and (
        e.kind <> 'event'
        or e.id in (
          select o.event_id from public.event_occurrences o
          where o.ends_on >= (now() at time zone 'Asia/Tokyo')::date
        )
      )
  ),
  located as (
    select '' as slug, l.kind, l.category_id from listed l
    union all
    select c.slug, l.kind, l.category_id from listed l join public.cities c on c.id = l.city_id
    union all
    select parent.slug, l.kind, l.category_id
    from listed l join public.cities c on c.id = l.city_id join public.cities parent on parent.id = c.parent_id
    union all
    select a.slug, l.kind, l.category_id
    from listed l join public.entity_areas ea on ea.entity_id = l.id join public.areas a on a.id = ea.area_id
  )
  select l.slug, l.kind::text, g.slug, g.name, count(*)
  from located l
  left join public.categories g on g.id = l.category_id
  group by 1, 2, 3, 4
  order by 1, 2, 5 desc, 3
$$;

grant execute on function public.all_region_counts() to anon, authenticated;
