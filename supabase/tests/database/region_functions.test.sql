begin;
create extension if not exists pgtap with schema extensions;
select plan(8);

insert into public.areas (slug, name, boundary) values ('t-harbor', 'テスト港周辺',
  extensions.st_buffer(extensions.st_makepoint(139.6325, 35.4575)::extensions.geography, 500));

select set_config('test.libraries_in_' || replace(region, '-', '_'), coalesce(
  (select count from public.region_counts(region) where kind = 'facility' and category_slug = 'library'), 0)::text, true)
from unnest(array['t-harbor', 'yokohama-nishi']) as region;

insert into public.entities (id, kind, status, name, published_at, city_id, category_id) values
  ('50000000-0000-0000-0000-000000000001', 'facility', 'published', 'テスト駅前図書館', now(),
    (select id from public.cities where slug = 'yokohama-nishi'),
    (select id from public.categories where kind = 'facility' and slug = 'library')),
  ('50000000-0000-0000-0000-000000000002', 'facility', 'published', 'テスト郊外図書館', now(),
    (select id from public.cities where slug = 'yokohama-nishi'),
    (select id from public.categories where kind = 'facility' and slug = 'library')),
  ('50000000-0000-0000-0000-000000000003', 'facility', 'pending_review', 'テスト未公開図書館', null,
    (select id from public.cities where slug = 'yokohama-nishi'), null);
insert into public.places (entity_id, kind) values
  ('50000000-0000-0000-0000-000000000001', 'facility'),
  ('50000000-0000-0000-0000-000000000002', 'facility'),
  ('50000000-0000-0000-0000-000000000003', 'facility');
insert into public.entity_areas (entity_id, area_id) values
  ('50000000-0000-0000-0000-000000000001', (select id from public.areas where slug = 't-harbor')),
  ('50000000-0000-0000-0000-000000000003', (select id from public.areas where slug = 't-harbor'));

set local role anon;

select results_eq(
  $$ select name from public.search_places('facility', p_q => 'テスト', p_areas => array['t-harbor']) $$,
  $$ values ('テスト駅前図書館'::text) $$,
  'an area filter keeps only published places inside the area'
);

select is(
  (select count from public.region_counts('t-harbor') where kind = 'facility' and category_slug = 'library'),
  current_setting('test.libraries_in_t_harbor')::bigint + 1,
  'area counts grow only by published entities inside the area, whatever is already stored'
);

select is(
  (select count from public.region_counts('yokohama-nishi') where kind = 'facility' and category_slug = 'library'),
  current_setting('test.libraries_in_yokohama_nishi')::bigint + 2,
  'ward counts grow by every published entity of the ward and by no unpublished one'
);

select is((select count(*)::int from public.region_counts('nowhere')), 0, 'an unknown region has no counts');

select set_eq(
  $$ select r.slug, x.kind, x.category_slug, x.category_name, x.count from public.list_regions() r, lateral public.region_counts(r.slug) x $$,
  $$ select region_slug, kind, category_slug, category_name, count from public.all_region_counts() where region_slug <> '' $$,
  'one read gives the same counts as asking region by region, so a page does not ask once for every ward'
);

select is(
  (select sum(count)::bigint from public.all_region_counts() where region_slug = '' and kind = 'facility'),
  (select count(*) from public.entities where kind = 'facility'),
  'the row without a region counts every published entity once, though it is in a ward, a city and an area'
);

select ok(
  not exists (select 1 from public.all_region_counts() where region_slug = 'yokohama-nishi' and kind = 'facility' and category_slug is null),
  'an unpublished entity is in no count of the one read'
);

reset role;

select throws_ok(
  $$ insert into public.areas (slug, name, boundary) values ('yokohama-nishi', '重なる名前',
       extensions.st_buffer(extensions.st_makepoint(139.62, 35.45)::extensions.geography, 100)) $$,
  '23505', null, 'an area cannot reuse a city slug because they share the /areas URL space'
);

select * from finish();
rollback;
