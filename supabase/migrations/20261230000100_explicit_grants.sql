revoke all on all tables in schema public from anon, authenticated;
revoke all on all sequences in schema public from anon, authenticated;

grant usage on schema public to anon, authenticated, service_role;
grant all on all tables in schema public to service_role;
grant usage, select on all sequences in schema public to authenticated, service_role;
grant select, insert, update, delete on all tables in schema public to authenticated;

grant select on
  public.cities, public.areas, public.area_cities, public.categories, public.organizations, public.tags, public.sources,
  public.entities, public.places, public.events, public.event_occurrences, public.place_amenities,
  public.entity_tags, public.entity_areas, public.entity_relations, public.entity_sources
to anon;

grant execute on function public.is_admin() to anon, authenticated, service_role;
