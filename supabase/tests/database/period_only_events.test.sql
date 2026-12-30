begin;
create extension if not exists pgtap with schema extensions;
select plan(6);

insert into public.entities (id, kind, status, name, published_at) values
  ('70000000-0000-0000-0000-000000000001', 'event', 'published', '期間テスト 先月からの教室', now()),
  ('70000000-0000-0000-0000-000000000002', 'event', 'published', '期間テスト 期間中に始まる教室', now()),
  ('70000000-0000-0000-0000-000000000003', 'event', 'published', '期間テスト 毎日の展示', now()),
  ('70000000-0000-0000-0000-000000000004', 'event', 'published', '期間テスト 期間と決まった日のある講座', now());
insert into public.events (entity_id)
select id from public.entities where id::text like '70000000-%';
insert into public.event_occurrences (event_id, starts_on, ends_on, days_known) values
  ('70000000-0000-0000-0000-000000000001', '2030-02-10', '2030-04-10', false),
  ('70000000-0000-0000-0000-000000000002', '2030-03-30', '2030-04-20', false),
  ('70000000-0000-0000-0000-000000000003', '2030-02-01', '2030-04-30', true),
  ('70000000-0000-0000-0000-000000000004', '2030-02-01', '2030-04-05', false),
  ('70000000-0000-0000-0000-000000000004', '2030-03-31', '2030-03-31', true);

create function pg_temp.found(p_from date, p_to date, p_known_days boolean) returns text[] language sql as $$
  select array_agg(split_part(name, ' ', 2) order by public_id is null, name)
  from public.search_events(p_q => '期間テスト', p_from => p_from, p_to => p_to, p_known_days => p_known_days)
$$;

set local role anon;

select is(pg_temp.found('2030-03-30', '2030-03-31', true),
  array['期間と決まった日のある講座', '期間中に始まる教室', '毎日の展示'],
  'a list of certain days leaves out an event of which only the period is known and which began earlier, since nobody knows whether it is held on them');
select is(pg_temp.found('2030-03-30', '2030-03-31', false),
  array['先月からの教室', '期間と決まった日のある講座', '期間中に始まる教室', '毎日の展示'],
  'the rest of a month keeps such an event even when only two days of the month are left');
select is(pg_temp.found('2030-03-01', '2030-03-31', true),
  array['期間と決まった日のある講座', '期間中に始まる教室', '毎日の展示'],
  'the length of the range decides nothing, only what the reader asked for does');
select is(
  (select count(*)::int from public.search_events(p_q => '期間テスト', p_from => '2030-03-30', p_to => '2030-03-31')), 4,
  'a search that does not say so keeps every event whose period overlaps the range');
select is(
  (select next_starts_on from public.search_events(p_q => '期間と決まった日のある講座', p_from => '2030-03-30', p_to => '2030-03-31', p_known_days => true)),
  '2030-03-31'::date,
  'an event with a period and a known day shows the known day in a list of certain days');
select is(pg_temp.found('2030-03-31', '2030-03-31', true),
  array['期間と決まった日のある講座', '毎日の展示'],
  'a list of one day follows the same rule');

select * from finish();
rollback;
