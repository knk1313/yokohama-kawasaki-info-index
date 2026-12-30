begin;
create extension if not exists pgtap with schema extensions;
select plan(8);

insert into public.entities (id, kind, status, name, published_at, city_id, category_id) values
  ('60000000-0000-0000-0000-000000000001', 'facility', 'published', 'テスト中区図書館', now(),
    (select id from public.cities where slug = 'yokohama-naka'),
    (select id from public.categories where kind = 'facility' and slug = 'library')),
  ('60000000-0000-0000-0000-000000000002', 'facility', 'published', 'テスト市の図書館', now(),
    (select id from public.cities where slug = 'yokohama'),
    (select id from public.categories where kind = 'facility' and slug = 'library')),
  ('60000000-0000-0000-0000-000000000003', 'event', 'published', 'テスト中区の催し', now(),
    (select id from public.cities where slug = 'yokohama-naka'), null);
insert into public.places (entity_id, kind) values
  ('60000000-0000-0000-0000-000000000001', 'facility'), ('60000000-0000-0000-0000-000000000002', 'facility');
insert into public.events (entity_id) values ('60000000-0000-0000-0000-000000000003');
insert into public.event_occurrences (event_id, starts_on, ends_on, days_known) values
  ('60000000-0000-0000-0000-000000000003', current_date + 1, current_date + 20, false);

set local role anon;

select is((select count(*)::int from public.list_regions() where parent_slug = 'yokohama'), 18, 'Yokohama has 18 wards');
select is((select count(*)::int from public.list_regions() where parent_slug = 'kawasaki'), 7, 'Kawasaki has 7 wards');

select results_eq(
  $$ select name from public.search_places('facility', p_q => 'テスト', p_cities => array['yokohama']) order by 1 $$,
  $$ values ('テスト中区図書館'::text), ('テスト市の図書館'::text) $$,
  'a search in a city finds the places of its wards too'
);
select results_eq(
  $$ select name from public.search_places('facility', p_q => 'テスト', p_cities => array['yokohama-naka']) $$,
  $$ values ('テスト中区図書館'::text) $$,
  'a search in a ward leaves out what is only known to be in the city'
);
select is_empty(
  $$ select name from public.search_places('facility', p_q => 'テスト', p_cities => array['kawasaki']) $$,
  'a search in one city never finds the wards of the other'
);
select results_eq(
  $$ select name, next_days_known from public.search_events(p_q => 'テスト', p_cities => array['yokohama']) $$,
  $$ values ('テスト中区の催し'::text, false) $$,
  'a search in a city finds the events of its wards, and says when the days within the period are not known'
);
select is(
  (select sum(count)::int from public.region_counts('yokohama') where kind = 'facility'),
  (select sum(c.count)::int + 1 from public.list_regions() r cross join lateral public.region_counts(r.slug) c
    where r.parent_slug = 'yokohama' and c.kind = 'facility'),
  'the count of a city is the sum of its wards and of what is only known to be in the city'
);
select is(
  (select public.get_entity(public_id) -> 'city' -> 'parent' ->> 'slug' from public.search_places('facility', p_q => 'テスト中区図書館')),
  'yokohama',
  'the details of a place name the city above its ward'
);

select * from finish();
rollback;
