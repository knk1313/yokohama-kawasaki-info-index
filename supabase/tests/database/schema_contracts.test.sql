begin;
create extension if not exists pgtap with schema extensions;
select plan(24);

select is((select count(*)::int from public.cities where parent_id is null), 2, 'seeds the two cities');
select is((select count(*)::int from public.cities where parent_id is not null), 25, 'seeds the 25 wards of the two cities');
select is_empty(
  $$ select w.slug from public.cities w join public.cities c on c.id = w.parent_id
     where w.name not like c.name || '%区' or w.slug not like c.slug || '-%' or w.pref_code <> '14' $$,
  'the name of a ward starts with that of its city, since addresses are matched by it, and so does its slug, for readers of the address alone'
);
select enum_has_labels('public', 'entity_kind', array['event', 'facility', 'spot'],
  'a place is a facility or a spot, and workspaces are not a kind of their own');
select enum_has_labels('public', 'extraction_method', array['rule'],
  'values are read from sources by rules alone, so no other method can be recorded');
select enum_has_labels('public', 'change_actor', array['human', 'open_data', 'system', 'rule'],
  'a change is made by a person, open data, a rule or the system');
select ok(not exists (select 1 from information_schema.columns
  where table_schema = 'public' and table_name = 'extractions' and column_name in ('model', 'prompt_version')),
  'an extraction keeps no name of a model or a prompt');
insert into public.entities (id, kind, name) values ('00000000-0000-0000-0000-0000000000e1', 'event', '期間だけのイベント');
insert into public.events (entity_id) values ('00000000-0000-0000-0000-0000000000e1');
insert into public.event_occurrences (event_id, starts_on, ends_on)
values ('00000000-0000-0000-0000-0000000000e1', '2030-01-01', '2030-01-31');
select is((select days_known from public.event_occurrences where event_id = '00000000-0000-0000-0000-0000000000e1'), true,
  'the days of an event are known unless its source says only a period');

select is(
  (select name from public.categories where kind = 'facility' and slug = 'childcare'),
  '児童館・子育て支援',
  'children''s centers and childcare support bases have a category of their own, so parents do not have to look through the other facilities'
);

insert into public.entities (id, kind, name) values ('00000000-0000-0000-0000-0000000000a1', 'spot', '遊具のある公園');
insert into public.places (entity_id, kind) values ('00000000-0000-0000-0000-0000000000a1', 'spot');
select lives_ok(
  $$ insert into public.place_amenities (place_id, amenity, value) values
       ('00000000-0000-0000-0000-0000000000a1', 'playground', 'yes'), ('00000000-0000-0000-0000-0000000000a1', 'sandbox', 'yes') $$,
  'a park can say that it has play equipment and a sandbox, so parents can search for them'
);
select throws_ok(
  $$ insert into public.place_amenities (place_id, amenity, value) values ('00000000-0000-0000-0000-0000000000a1', 'sauna', 'yes') $$,
  '23514',
  null,
  'an amenity that the site does not know is refused'
);

insert into public.sources (slug, name, url, fetch_method, license, attribution, commercial_use, permission_required)
values ('needs-permission', '許諾が要る情報源', 'https://example.com', 'html', '不明', 'example', 'unknown', true);

select throws_ok(
  $$ update public.sources set enabled = true where slug = 'needs-permission' $$,
  '23514',
  null,
  'refuses to enable a source that requires permission or has unclear commercial terms'
);

select lives_ok(
  $$ insert into public.sources (slug, name, url, fetch_method, license, attribution, commercial_use, permission_required, enabled)
     values ('open-data', 'オープンデータ', 'https://example.com/od', 'csv', 'CC BY 4.0', '出典：例', 'allowed', false, true) $$,
  'allows enabling a commercially usable source that needs no permission'
);

insert into public.entities (id, kind, status, name, published_at) values
  ('00000000-0000-0000-0000-000000000001', 'facility', 'published', '公開中の図書館', now()),
  ('00000000-0000-0000-0000-000000000002', 'facility', 'pending_review', '確認待ちの図書館', null),
  ('00000000-0000-0000-0000-000000000003', 'facility', 'stale', '古いかもしれない図書館', now()),
  ('00000000-0000-0000-0000-000000000004', 'event', 'extracted', '抽出済みのイベント', null);

insert into public.places (entity_id, kind, address) values
  ('00000000-0000-0000-0000-000000000001', 'facility', '住所1'),
  ('00000000-0000-0000-0000-000000000002', 'facility', '住所2'),
  ('00000000-0000-0000-0000-000000000003', 'facility', '住所3');

select throws_ok(
  $$ insert into public.places (entity_id, kind) values ('00000000-0000-0000-0000-000000000004', 'facility') $$,
  '23503',
  null,
  'refuses a place row whose kind does not match its entity'
);

select throws_ok(
  $$ insert into public.entities (kind, status, name) values ('event', 'published', '公開日時のない公開データ') $$,
  '23514',
  null,
  'refuses a published entity without published_at'
);

select ok(
  (select search_text like '%公開中の図書館%' from public.entities where id = '00000000-0000-0000-0000-000000000001'),
  'derives search_text from the name'
);

select ok(
  (select public_id ~ '^[0-9a-f]{10}$' from public.entities where id = '00000000-0000-0000-0000-000000000001'),
  'assigns a ten-character public id'
);

select is(
  (select count(*)::int from public.entities where id in ('00000000-0000-0000-0000-000000000001', '00000000-0000-0000-0000-000000000002', '00000000-0000-0000-0000-000000000003', '00000000-0000-0000-0000-000000000004') and search_text operator(extensions.&@~) '図書'),
  3,
  'finds entities by a two-character Japanese word'
);

set local role anon;

select results_eq(
  $$ select name from public.entities where id in ('00000000-0000-0000-0000-000000000001', '00000000-0000-0000-0000-000000000002', '00000000-0000-0000-0000-000000000003', '00000000-0000-0000-0000-000000000004') order by name $$,
  $$ values ('公開中の図書館'::text), ('古いかもしれない図書館'::text) $$,
  'anon reads only published and stale entities'
);

select is((select count(*)::int from public.places where entity_id in ('00000000-0000-0000-0000-000000000001', '00000000-0000-0000-0000-000000000002', '00000000-0000-0000-0000-000000000003', '00000000-0000-0000-0000-000000000004')), 2, 'anon reads places only of public entities');
select throws_ok('select 1 from public.review_queue', '42501', null, 'anon cannot open the review queue');
select is((select count(*)::int from public.cities), 27, 'anon reads cities and wards');

select throws_ok(
  $$ insert into public.entities (kind, name) values ('event', '匿名の書き込み') $$,
  '42501',
  null,
  'anon cannot write entities'
);

reset role;

select is_empty(
  $$ select tablename from pg_policies where schemaname = 'public' and policyname = tablename || '_public_read'
     and tablename in ('places', 'events', 'event_occurrences', 'place_amenities', 'entity_areas', 'entity_sources')
     and qual like '%is_public_entity%' $$,
  'reading a listed table does not call a function for every row, which took longer than the time limit of a visitor with 4,000 parks'
);

select * from finish();
rollback;
