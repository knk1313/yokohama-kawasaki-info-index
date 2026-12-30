begin;
create extension if not exists pgtap with schema extensions;
select plan(30);

insert into public.areas (id, slug, name, boundary, towns) values
  ('a0000000-0000-0000-0000-000000000001', 't-harbor', 'テスト港周辺',
    extensions.st_buffer(extensions.st_makepoint(139.6325, 35.4575)::extensions.geography, 500), array['みなとみらい', '桜木町']),
  ('a0000000-0000-0000-0000-000000000002', 't-hill', 'テスト丘周辺',
    extensions.st_buffer(extensions.st_makepoint(139.5960, 35.4470)::extensions.geography, 500), array['星川', '桜ヶ丘']);
insert into public.area_cities (area_id, city_id)
select 'a0000000-0000-0000-0000-000000000001'::uuid, id from public.cities where slug in ('yokohama-nishi', 'yokohama-naka')
union all
select 'a0000000-0000-0000-0000-000000000002'::uuid, id from public.cities where slug = 'yokohama-hodogaya';

insert into public.entities (id, kind, status, verification, name, city_id, field_origins, published_at) values
  ('20000000-0000-0000-0000-000000000001', 'event', 'pending_review', 'rule_extracted', 'テスト冬祭り',
    (select id from public.cities where slug = 'kawasaki-nakahara'), '{"venue_name": {"by": "rule"}}', null),
  ('20000000-0000-0000-0000-000000000002', 'facility', 'published', 'open_data', 'テスト公民館',
    (select id from public.cities where slug = 'yokohama-naka'), '{}', now()),
  ('20000000-0000-0000-0000-000000000003', 'event', 'pending_review', 'rule_extracted', 'テストお知らせ', null, '{}', null);
insert into public.events (entity_id, venue_name) values
  ('20000000-0000-0000-0000-000000000001', '情報源が書いた会場'),
  ('20000000-0000-0000-0000-000000000003', null);
insert into public.places (entity_id, kind, address) values
  ('20000000-0000-0000-0000-000000000002', 'facility', '神奈川県横浜市中区1');
insert into public.review_queue (id, entity_id, reason) values
  ('30000000-0000-0000-0000-000000000001', '20000000-0000-0000-0000-000000000001', 'new'),
  ('30000000-0000-0000-0000-000000000002', '20000000-0000-0000-0000-000000000001', 'evidence_mismatch'),
  ('30000000-0000-0000-0000-000000000003', '20000000-0000-0000-0000-000000000003', 'new');

set local role authenticated;
set local request.jwt.claims = '{"sub": "00000000-0000-0000-0000-0000000000aa", "app_metadata": {"role": "editor"}}';

select throws_ok(
  $$ select public.admin_approve_review('30000000-0000-0000-0000-000000000001') $$,
  '42501', null, 'a signed-in user who is not an admin cannot approve'
);

set local request.jwt.claims = '{"sub": "00000000-0000-0000-0000-0000000000ad", "app_metadata": {"role": "admin"}}';

select lives_ok(
  $$ select public.admin_approve_review(
       '30000000-0000-0000-0000-000000000001',
       '{"venue_name": "中原市民館", "occurrences": [{"starts_on": "2030-01-05", "start_time": "10:00"}]}'::jsonb,
       '公式サイトで確かめた') $$,
  'an admin approves a review with corrections'
);

select is((select status::text from public.entities where id = '20000000-0000-0000-0000-000000000001'), 'published',
  'approval publishes the entity');
select isnt((select last_verified_at from public.entities where id = '20000000-0000-0000-0000-000000000001'), null,
  'approval records when a human verified it');
select is((select verification::text from public.entities where id = '20000000-0000-0000-0000-000000000001'),
  'human_verified', 'approval marks the entity as verified by a human');
select is((select venue_name from public.events where entity_id = '20000000-0000-0000-0000-000000000001'),
  '中原市民館', 'corrections replace the extracted value');
select is((select field_origins -> 'venue_name' ->> 'by' from public.entities where id = '20000000-0000-0000-0000-000000000001'),
  'human', 'corrected fields are marked as confirmed by a human');
select is((select ends_on from public.event_occurrences where event_id = '20000000-0000-0000-0000-000000000001'),
  '2030-01-05'::date, 'an occurrence without an end date ends on its start date');
select ok((select all_day = false from public.events where entity_id = '20000000-0000-0000-0000-000000000001'),
  'a start time makes the event not all-day');
select is((select count(*)::int from public.review_queue where entity_id = '20000000-0000-0000-0000-000000000001' and state = 'open'),
  0, 'approval also closes the other open reviews of the same entity');
select is(
  (select changes -> 'venue_name' ->> 'before' from public.entity_revisions
   where entity_id = '20000000-0000-0000-0000-000000000001' and reason = 'corrected during review'),
  '情報源が書いた会場', 'the revision keeps the value before the correction');

select throws_ok(
  $$ select public.admin_approve_review('30000000-0000-0000-0000-000000000001') $$,
  '55000', null, 'a resolved review cannot be approved twice'
);

select lives_ok($$ select public.admin_reject_review('30000000-0000-0000-0000-000000000003', 'イベントではない') $$,
  'an admin rejects a new entity');
select is((select status::text from public.entities where id = '20000000-0000-0000-0000-000000000003'), 'archived',
  'rejecting a new entity archives it instead of deleting it');

select throws_ok(
  $$ select public.admin_update_entity('20000000-0000-0000-0000-000000000002', '{"occurrences": []}'::jsonb) $$,
  '22023', null, 'fields of another kind cannot be edited'
);

select lives_ok(
  $$ select public.admin_update_entity('20000000-0000-0000-0000-000000000002',
       '{"amenities": {"wifi": "yes"}, "latitude": 35.4575, "longitude": 139.6325}'::jsonb) $$,
  'an admin edits amenities and location'
);
select is((select count(*)::int from public.entity_areas ea join public.areas a on a.id = ea.area_id
  where ea.entity_id = '20000000-0000-0000-0000-000000000002' and a.slug = 't-harbor'), 1,
  'editing the location recomputes the areas');

select lives_ok(
  $$ select public.admin_create_entity('facility', 'テスト会議室', '{"address": "神奈川県川崎市中原区1", "amenities": {"wifi": "yes"}}'::jsonb) $$,
  'an admin registers a place by hand'
);
select is(
  (select r.reason::text from public.review_queue r join public.entities e on e.id = r.entity_id
   where e.name = 'テスト会議室' and r.state = 'open'),
  'new', 'a hand-registered entity waits in the review queue before it is published'
);

select is(
  (select s.url || ' ' || es.source_url from public.sources s join public.entity_sources es on es.source_id = s.id
   join public.entities e on e.id = es.entity_id where s.slug = 'manual' and e.name = 'テスト会議室'),
  'https://github.com/knk1313/yokohama-kawasaki-info-index https://github.com/knk1313/yokohama-kawasaki-info-index',
  'a place without an official page points to the public repository, because the site has no address of its own yet'
);

create function pg_temp.days() returns text[] language sql as $$
  select array_agg(concat_ws(' ', starts_on, ends_on, days_known) order by starts_on)
  from public.event_occurrences where event_id = '20000000-0000-0000-0000-000000000001'
$$;
create function pg_temp.edit(p_days jsonb) returns jsonb language sql as $$
  select public.admin_update_entity('20000000-0000-0000-0000-000000000001', jsonb_build_object('occurrences', p_days))
$$;

select pg_temp.edit('[{"starts_on": "2030-02-01", "ends_on": "2030-03-20", "days_known": false}]');
select is(pg_temp.days(), array['2030-02-01 2030-03-20 f'],
  'an admin can say that the days within a period are not known');
select is(
  (select changes #> '{occurrences,after,0,days_known}' from public.entity_revisions
   where entity_id = '20000000-0000-0000-0000-000000000001' and reason = 'edited by admin' order by created_at desc limit 1),
  'false'::jsonb, 'the history records whether the days of a period were known'
);
select pg_temp.edit('[{"starts_on": "2030-02-01", "ends_on": "2030-03-20", "start_time": "10:00"}]');
select is(pg_temp.days(), array['2030-02-01 2030-03-20 f'],
  'adding a time to a period without mentioning its days does not turn it into an event held every day');
select pg_temp.edit('[{"starts_on": "2030-02-01", "ends_on": "2030-03-27"}, {"starts_on": "2030-04-01"}]');
select is(pg_temp.days(), array['2030-02-01 2030-03-27 f', '2030-04-01 2030-04-01 t'],
  'moving the end of such a period keeps its days unknown, while a single day is always known');
select pg_temp.edit('[{"starts_on": "2030-02-01", "ends_on": "2030-03-27", "days_known": true}]');
select is(pg_temp.days(), array['2030-02-01 2030-03-27 t'], 'an admin can say that it is held every day after all');
select pg_temp.edit('[{"starts_on": "2030-02-01", "ends_on": "2030-03-29"}]');
select is(pg_temp.days(), array['2030-02-01 2030-03-29 t'],
  'a period of an event whose days were all known stays held every day when only its end moves');

create function pg_temp.bounds() returns text language sql as $$
  select concat_ws(' ', to_char(starts_at at time zone 'Asia/Tokyo', 'MM-DD HH24:MI'), to_char(ends_at at time zone 'Asia/Tokyo', 'MM-DD HH24:MI'))
  from public.events where entity_id = '20000000-0000-0000-0000-000000000001'
$$;
select lives_ok(
  $$ select pg_temp.edit('[{"starts_on": "2030-05-01", "ends_on": "2030-05-01", "start_time": "23:00", "end_time": "01:00"}]') $$,
  'an admin can enter an event that runs past midnight');
select is(pg_temp.bounds(), '05-01 23:00 05-02 01:00', 'an event whose end time is before its start time ends on the next day');
select pg_temp.edit('[{"starts_on": "2030-05-01", "start_time": "23:00", "end_time": "01:00"}, {"starts_on": "2030-05-01", "start_time": "10:00", "end_time": "23:30"}]');
select is(pg_temp.bounds(), '05-01 10:00 05-02 01:00', 'a night past midnight ends after everything else on its day');
select pg_temp.edit('[{"starts_on": "2030-05-01", "ends_on": "2030-05-03", "start_time": "22:00", "end_time": "05:00"}]');
select is(pg_temp.bounds(), '05-01 22:00 05-03 05:00', 'a period of several days ends on its last day, whatever its times are');

reset role;
select * from finish();
rollback;
