begin;
create extension if not exists pgtap with schema extensions;
select plan(5);

select is(
  (select count(*) from pg_class t where t.relnamespace = 'public'::regnamespace and t.relkind = 'r'
    and (has_table_privilege('anon', t.oid, 'insert')
      or has_table_privilege('anon', t.oid, 'update')
      or has_table_privilege('anon', t.oid, 'delete'))),
  0::bigint,
  'a visitor cannot be granted a write to any table'
);
select ok(has_table_privilege('anon', 'public.entities', 'select'), 'a visitor reads the public tables without a default grant');
select ok(has_table_privilege('anon', 'public.event_occurrences', 'select'), 'a visitor reads the days of an event');
select ok(not has_table_privilege('anon', 'public.source_documents', 'select'), 'a visitor cannot open the record of reads');
select is(
  (select count(*) from pg_class t where t.relnamespace = 'public'::regnamespace and t.relkind = 'r'
    and not has_table_privilege('service_role', t.oid, 'insert')),
  0::bigint,
  'the import can write to every table'
);

select * from finish();
rollback;
