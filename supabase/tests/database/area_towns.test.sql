begin;
create extension if not exists pgtap with schema extensions;
select plan(14);

select is((select count(*)::int from public.areas), 0,
  'no area is defined yet: the wards are enough until someone decides which towns belong to a station');

insert into public.areas (id, slug, name, boundary, towns) values
  ('a0000000-0000-0000-0000-000000000001', 't-harbor', 'テスト港周辺',
    extensions.st_buffer(extensions.st_makepoint(139.6325, 35.4575)::extensions.geography, 500), array['みなとみらい', '桜木町']),
  ('a0000000-0000-0000-0000-000000000002', 't-hill', 'テスト丘周辺',
    extensions.st_buffer(extensions.st_makepoint(139.6100, 35.4500)::extensions.geography, 500), array['藤棚町', '桜ヶ丘']);
insert into public.area_cities (area_id, city_id)
select 'a0000000-0000-0000-0000-000000000001'::uuid, id from public.cities where slug in ('yokohama-nishi', 'yokohama-naka')
union all
select 'a0000000-0000-0000-0000-000000000002'::uuid, id from public.cities where slug in ('yokohama-nishi', 'yokohama-hodogaya');

create function pg_temp.city(p_slug text) returns uuid language sql as $$ select id from public.cities where slug = p_slug $$;

insert into public.entities (id, kind, status, name, city_id) values
  ('60000000-0000-0000-0000-000000000001', 'spot', 'pending_review', '町名テスト公園', pg_temp.city('yokohama-nishi')),
  ('60000000-0000-0000-0000-000000000002', 'spot', 'pending_review', '町名テスト広場', pg_temp.city('yokohama-nishi')),
  ('60000000-0000-0000-0000-000000000003', 'facility', 'pending_review', '別の市の同名町テスト', pg_temp.city('kawasaki-kawasaki')),
  ('60000000-0000-0000-0000-000000000004', 'spot', 'pending_review', '範囲テスト公園', pg_temp.city('yokohama-nishi')),
  ('60000000-0000-0000-0000-000000000005', 'event', 'pending_review', '会場テスト祭り', pg_temp.city('yokohama-nishi')),
  ('60000000-0000-0000-0000-000000000006', 'event', 'pending_review', '住所テスト講座', pg_temp.city('yokohama-naka')),
  ('60000000-0000-0000-0000-000000000007', 'spot', 'pending_review', '小さいケのテスト公園', pg_temp.city('yokohama-hodogaya')),
  ('60000000-0000-0000-0000-000000000008', 'spot', 'pending_review', '大きいケのテスト公園', pg_temp.city('yokohama-hodogaya'));

insert into public.places (entity_id, kind, address) values
  ('60000000-0000-0000-0000-000000000001', 'spot', '神奈川県横浜市西区みなとみらい一丁目10番1'),
  ('60000000-0000-0000-0000-000000000002', 'spot', '横浜市西区藤棚町2-1'),
  ('60000000-0000-0000-0000-000000000003', 'facility', '神奈川県川崎市川崎区桜木町1-1'),
  ('60000000-0000-0000-0000-000000000007', 'spot', '神奈川県横浜市保土ヶ谷区桜ケ丘1-1'),
  ('60000000-0000-0000-0000-000000000008', 'spot', '横浜市保土ケ谷区桜ヶ丘1-1');
insert into public.places (entity_id, kind, address, location) values
  ('60000000-0000-0000-0000-000000000004', 'spot', '横浜市西区北幸1',
    extensions.st_setsrid(extensions.st_makepoint(139.6325, 35.4575), 4326)::extensions.geography);

create function pg_temp.areas_of(p_id uuid) returns text[] language sql as $$
  select coalesce(array_agg(a.slug order by a.slug), '{}') from public.entity_areas ea
  join public.areas a on a.id = ea.area_id where ea.entity_id = p_id
$$;

select is(pg_temp.areas_of('60000000-0000-0000-0000-000000000001'), array['t-harbor'],
  'a place whose address names a town of an area after its ward joins that area when it is saved');
select is(pg_temp.areas_of('60000000-0000-0000-0000-000000000002'), array['t-hill'],
  'an address without the prefecture still matches by the town after the ward');
select is(pg_temp.areas_of('60000000-0000-0000-0000-000000000003'), '{}'::text[],
  'a town of the same name in another city does not join the area');
select is(pg_temp.areas_of('60000000-0000-0000-0000-000000000004'), array['t-harbor'],
  'a location inside the area boundary still joins the area when the address names no town of it');
select is(
  array[pg_temp.areas_of('60000000-0000-0000-0000-000000000007'), pg_temp.areas_of('60000000-0000-0000-0000-000000000008')],
  array[['t-hill'], ['t-hill']],
  'the small and the large ke in the name of a ward or a town mean the same'
);

update public.places set address = '横浜市西区藤棚町3-1' where entity_id = '60000000-0000-0000-0000-000000000001';
select is(pg_temp.areas_of('60000000-0000-0000-0000-000000000001'), array['t-hill'],
  'changing the address moves the place to the area of the new town');

insert into public.events (entity_id, place_id) values
  ('60000000-0000-0000-0000-000000000005', '60000000-0000-0000-0000-000000000002');
insert into public.events (entity_id, address) values
  ('60000000-0000-0000-0000-000000000006', '横浜市中区桜木町1-10-1');
select is(pg_temp.areas_of('60000000-0000-0000-0000-000000000005'), array['t-hill'],
  'an event held at a linked place takes the area of that place');
select is(pg_temp.areas_of('60000000-0000-0000-0000-000000000006'), array['t-harbor'],
  'an event with its own address joins the area of that town, also in the second ward of the area');

update public.places set address = '横浜市西区北幸5-1' where entity_id = '60000000-0000-0000-0000-000000000002';
select is(pg_temp.areas_of('60000000-0000-0000-0000-000000000005'), '{}'::text[],
  'an event leaves the area when the place it is held at moves out of it');
update public.places set address = '横浜市西区みなとみらい1-1' where entity_id = '60000000-0000-0000-0000-000000000002';
select is(pg_temp.areas_of('60000000-0000-0000-0000-000000000005'), array['t-harbor'],
  'moving the linked place moves the events held there too');

update public.areas set towns = towns || array['北幸'] where slug = 't-hill';
select is(pg_temp.areas_of('60000000-0000-0000-0000-000000000004'), array['t-harbor', 't-hill'],
  'changing the towns of an area reassigns places already saved');

delete from public.area_cities where city_id = pg_temp.city('yokohama-naka');
select is(pg_temp.areas_of('60000000-0000-0000-0000-000000000006'), '{}'::text[],
  'an area that no longer reaches into a ward lets go of what is there');

set local role anon;
select throws_ok(
  $$ select private.refresh_entity_areas('60000000-0000-0000-0000-000000000001') $$,
  '42501', null, 'the public key cannot run the reassignment directly'
);
reset role;

select * from finish();
rollback;
