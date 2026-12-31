begin;
create extension if not exists pgtap with schema extensions;
select plan(12);

insert into public.entities (id, kind, status, name, published_at, city_id, category_id, search_extra) values
  ('10000000-0000-0000-0000-000000000001', 'facility', 'published', 'テスト作業室A', now(),
    (select id from public.cities where slug = 'yokohama-nishi'),
    (select id from public.categories where kind = 'facility' and slug = 'study-space'), null),
  ('10000000-0000-0000-0000-000000000002', 'facility', 'published', 'テスト作業室B', now(),
    (select id from public.cities where slug = 'yokohama-nishi'),
    (select id from public.categories where kind = 'facility' and slug = 'study-space'), null),
  ('10000000-0000-0000-0000-000000000003', 'facility', 'pending_review', 'テスト作業室C', null,
    (select id from public.cities where slug = 'yokohama-nishi'), null, null),
  ('10000000-0000-0000-0000-000000000004', 'event', 'published', 'テスト週末祭り', now(),
    (select id from public.cities where slug = 'kawasaki-nakahara'), null, null),
  ('10000000-0000-0000-0000-000000000005', 'event', 'published', 'テスト来月講座', now(),
    (select id from public.cities where slug = 'kawasaki-nakahara'), null, null);

insert into public.places (entity_id, kind, address) values
  ('10000000-0000-0000-0000-000000000001', 'facility', '横浜市西区1'),
  ('10000000-0000-0000-0000-000000000002', 'facility', '横浜市西区2'),
  ('10000000-0000-0000-0000-000000000003', 'facility', '横浜市西区3');

insert into public.place_amenities (place_id, amenity, value) values
  ('10000000-0000-0000-0000-000000000001', 'wifi', 'yes'),
  ('10000000-0000-0000-0000-000000000001', 'power', 'yes'),
  ('10000000-0000-0000-0000-000000000002', 'wifi', 'yes'),
  ('10000000-0000-0000-0000-000000000002', 'power', 'unknown');

insert into public.events (entity_id, is_free) values
  ('10000000-0000-0000-0000-000000000004', true),
  ('10000000-0000-0000-0000-000000000005', false);

insert into public.event_occurrences (event_id, starts_on, ends_on) values
  ('10000000-0000-0000-0000-000000000004', '2030-01-05', '2030-01-06'),
  ('10000000-0000-0000-0000-000000000005', '2030-02-10', '2030-02-10'),
  ('10000000-0000-0000-0000-000000000005', '2029-01-01', '2029-01-01');

update public.entities set public_id = 'testpending' where id = '10000000-0000-0000-0000-000000000003';
update public.entities set public_id = 'testplacea' where id = '10000000-0000-0000-0000-000000000001';

set local role anon;

select results_eq(
  $$ select name from public.search_places('facility', p_q => 'テスト作業室') order by name $$,
  $$ values ('テスト作業室A'::text), ('テスト作業室B'::text) $$,
  'lists only published places of the requested kind'
);

select results_eq(
  $$ select name from public.search_places('facility', p_q => 'テスト作業室', p_amenities => array['wifi', 'power']) $$,
  $$ values ('テスト作業室A'::text) $$,
  'an amenity filter excludes places where that amenity is unknown'
);

select is(
  (select total_count from public.search_places('facility', p_q => 'テスト作業室', p_limit => 1) limit 1),
  2::bigint,
  'reports the total count independently of the page size'
);

select results_eq(
  $$ select name from public.search_events(p_q => 'テスト', p_from => '2030-01-04', p_to => '2030-01-05') $$,
  $$ values ('テスト週末祭り'::text) $$,
  'matches events whose occurrence overlaps the date range'
);

select is(
  (select next_starts_on from public.search_events(p_q => 'テスト来月講座', p_from => '2029-06-01')),
  '2030-02-10'::date,
  'shows the next occurrence on or after the start of the range'
);

select results_eq(
  $$ select name from public.search_events(p_q => 'テスト', p_from => '2029-06-01', p_free => true) $$,
  $$ values ('テスト週末祭り'::text) $$,
  'filters events by free entry'
);

select lives_ok(
  $$ select * from public.search_places('facility', p_q => '(テスト作業室') $$,
  'a place search word with an unbalanced parenthesis is searched as text instead of failing'
);

select lives_ok(
  $$ select * from public.search_events(p_q => '"テスト') $$,
  'an event search word with an unclosed quote is searched as text instead of failing'
);

select is(public.get_entity('testpending'), null, 'does not reveal an unpublished entity by its public id');

select is(
  public.get_entity('testplacea')
    -> 'place' -> 'amenities' ->> 'power',
  'yes',
  'returns amenities in the entity detail'
);

reset role;
reset role;
insert into public.entities (id, kind, status, name, published_at, public_id, city_id) values
  ('10000000-0000-0000-0000-000000000011', 'spot', 'published', 'テスト同名公園', now(), 'testsame03', (select id from public.cities where slug = 'yokohama-nishi')),
  ('10000000-0000-0000-0000-000000000012', 'spot', 'published', 'テスト同名公園', now(), 'testsame01', (select id from public.cities where slug = 'yokohama-nishi')),
  ('10000000-0000-0000-0000-000000000013', 'spot', 'published', 'テスト同名公園', now(), 'testsame02', (select id from public.cities where slug = 'yokohama-nishi'));
insert into public.places (entity_id, kind, is_free) values
  ('10000000-0000-0000-0000-000000000011', 'spot', true),
  ('10000000-0000-0000-0000-000000000012', 'spot', true),
  ('10000000-0000-0000-0000-000000000013', 'spot', false);
set local role anon;

select results_eq(
  $$ select x.public_id from generate_series(0, 2) page, lateral public.search_places('spot', p_q => 'テスト同名公園', p_limit => 1, p_offset => page) x order by page $$,
  $$ values ('testsame01'::text), ('testsame02'::text), ('testsame03'::text) $$,
  'parks of the same name in the same ward keep one order, so no page repeats or skips one'
);
select results_eq(
  $$ select public_id, total_count from public.search_places('spot', p_q => 'テスト同名公園', p_free => true, p_limit => 1) $$,
  $$ values ('testsame01'::text, 2::bigint) $$,
  'a filter on a value of the place counts only the places that match it'
);

select * from finish();
rollback;
