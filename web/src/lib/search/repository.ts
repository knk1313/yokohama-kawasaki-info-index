import { cacheLife, cacheTag, io } from "next/cache";
import { unstable_rethrow } from "next/navigation";
import { cache } from "react";
import { calendarRange, type CalendarEvent } from "../calendar";
import type { FacilityRow } from "../facilities";
import { placePositionFrom, type PlacePosition, type PlacePositionRow } from "../parks/nearby";
import { toParks, type Park, type ParkRow } from "../parks/parks";
import { publicClient } from "../supabase";
import type { EventPlace } from "../venues";
import { withClosures, type ClosedDaysRow } from "./closures";
import { PUBLIC_CACHE_LIFE, PUBLIC_DATA_TAG, eventSearchArgs, untilTomorrow, type EventSearchArgs } from "./cache";
import { tokyoToday, type DateRange } from "./dates";
import { loadPage, readAll, type Page } from "./paging";
import { PAGE_SIZE, parsePlaceQuery, type EventQuery, type PlaceQuery } from "./params";
import { isListed, isSplit, withWholeRun, type EntitySourceRow, type EventRow, type ListedEntity, type NearbyPlaceRow, type OccurrenceTimes, type PlaceRow } from "./mappers";

function fail(what: string, error: { message: string }): never {
  throw new Error(`${what}: ${error.message}`);
}

async function rowsOf<T>(what: string, query: PromiseLike<{ data: unknown; error: { message: string } | null }>): Promise<T[]> {
  const { data, error } = await query;
  if (error) fail(what, error);
  return (data ?? []) as T[];
}

function publicCache() {
  cacheLife(PUBLIC_CACHE_LIFE);
  cacheTag(PUBLIC_DATA_TAG);
}

function isNarrow({ page, q, cities, areas, place }: Pick<EventQuery, "page" | "q" | "cities" | "areas" | "place">): boolean {
  return page > 1 || Boolean(q) || cities.length > 0 || Boolean(areas?.length) || Boolean(place);
}

export async function searchEvents(query: EventQuery, now: Date, limit = PAGE_SIZE): Promise<Page<EventRow>> {
  const [page, splits] = await Promise.all([eventsInMemory(eventSearchArgs(query, now, limit), query.page, isNarrow(query)), splitEvents()]);
  return { ...page, items: page.items.map((row) => withWholeRun(row, splits.get(row.public_id) ?? [], now)) };
}

async function splitEvents(): Promise<Map<string, OccurrenceTimes[]>> {
  try {
    return new Map((await splitEventsOnce()).map((event) => [event.public_id, event.occurrences]));
  } catch (error) {
    unstable_rethrow(error);
    console.error(error);
    return new Map();
  }
}

const splitEventsOnce = cache(() => splitEventsInMemory());

async function splitEventsInMemory(): ReturnType<typeof loadSplitEvents> {
  "use cache";
  publicCache();
  return loadSplitEvents();
}

interface SplitEventRow {
  public_id: string;
  events: { event_occurrences: OccurrenceTimes[] } | { event_occurrences: OccurrenceTimes[] }[];
}

async function loadSplitEvents(): Promise<{ public_id: string; occurrences: OccurrenceTimes[] }[]> {
  "use cache: remote";
  publicCache();
  const rows = await readAll((from, to) =>
    rowsOf<SplitEventRow>(
      "entities",
      publicClient()
        .from("entities")
        .select("public_id, events!inner(event_occurrences(starts_on, ends_on, start_time, end_time, days_known))")
        .in("status", ["published", "stale"])
        .eq("kind", "event")
        .order("public_id")
        .range(from, to),
    ),
  );
  return rows
    .map(({ public_id, events }) => ({ public_id, occurrences: [events].flat().flatMap((event) => event.event_occurrences) }))
    .filter(({ occurrences }) => isSplit(occurrences));
}

async function loadEvents(args: EventSearchArgs, page: number): Promise<Page<EventRow>> {
  "use cache: remote";
  publicCache();
  return readEvents(args, page);
}

async function eventsInMemory(args: EventSearchArgs, page: number, narrow: boolean): Promise<Page<EventRow>> {
  "use cache";
  publicCache();
  return (narrow ? readEvents : loadEvents)(args, page);
}

function readEvents(args: EventSearchArgs, page: number): Promise<Page<EventRow>> {
  return loadPage(page, args.params.p_limit, async (limit, offset) => {
    const { data, error } = await publicClient().rpc("search_events", { ...args.params, p_limit: limit, p_offset: offset });
    if (error) fail("search_events", error);
    return (data ?? []) as EventRow[];
  });
}

export async function eventPlaces(city: string): Promise<EventPlace[]> {
  try {
    return await loadEventPlaces(city);
  } catch (error) {
    unstable_rethrow(error);
    console.error(error);
    return [];
  }
}

interface EventPlaceRow {
  public_id: string;
  events: { places: { entities: EventPlace["place"] } } | { places: { entities: EventPlace["place"] } }[];
}

async function loadEventPlaces(city: string): Promise<EventPlace[]> {
  "use cache: remote";
  publicCache();
  const slugs = (await loadListRegions()).filter((region) => region.slug === city || region.parent_slug === city).map((region) => region.slug);
  const rows = await readAll((from, to) =>
    rowsOf<EventPlaceRow>(
      "entities",
      publicClient()
        .from("entities")
        .select("public_id, cities!inner(slug), events!inner(places!inner(entities!inner(public_id, kind, name)))")
        .eq("kind", "event")
        .in("status", ["published", "stale"])
        .in("cities.slug", slugs)
        .order("public_id")
        .range(from, to),
    ),
  );
  return rows.flatMap(({ public_id, events }) => [events].flat().map(({ places }) => ({ event_id: public_id, place: places.entities })));
}

const closuresOn = cache((day: string) => closuresInMemory(day));

async function closuresInMemory(day: string): ReturnType<typeof loadClosures> {
  "use cache";
  publicCache();
  return loadClosures(day);
}

async function loadClosures(today: string): Promise<{ closed: ClosedDaysRow[]; today: string }> {
  "use cache: remote";
  publicCache();
  const closed = await readAll((from, to) =>
    rowsOf<ClosedDaysRow>(
      "places",
      publicClient()
        .from("places")
        .select("closed_days_text, entities!inner(public_id)")
        .not("closed_days_text", "is", null)
        .order("entity_id")
        .range(from, to),
    ),
  );
  return { closed, today };
}

async function closuresToday(): ReturnType<typeof loadClosures> {
  await io();
  return closuresOn(tokyoToday(new Date()));
}

export function closuresReadable(): Promise<boolean> {
  return readable(closuresToday);
}

export function splitEventsReadable(): Promise<boolean> {
  return readable(splitEventsOnce);
}

async function readable(read: () => Promise<unknown>): Promise<boolean> {
  try {
    await read();
    return true;
  } catch (error) {
    unstable_rethrow(error);
    return false;
  }
}

async function withTodaysClosures<Row extends { public_id: string; hours_text: string | null }>(rows: Row[]): Promise<Row[]> {
  if (rows.length === 0) return rows;
  try {
    const { closed, today } = await closuresToday();
    return withClosures(rows, closed, today);
  } catch (error) {
    unstable_rethrow(error);
    console.error(error);
    return rows;
  }
}

export async function searchPlaces(kind: string, query: PlaceQuery, limit = PAGE_SIZE): Promise<Page<PlaceRow>> {
  const page = await placesInMemory(kind, query, limit);
  return { ...page, items: await withTodaysClosures(page.items) };
}

export async function placesOfWard(kind: string, ward: string, category: string | undefined, limit: number): Promise<PlaceRow[]> {
  return (await searchPlaces(kind, { ...parsePlaceQuery({}), cities: [ward], categories: category ? [category] : [] }, limit)).items;
}

async function placesInMemory(kind: string, query: PlaceQuery, limit: number): Promise<Page<PlaceRow>> {
  "use cache";
  publicCache();
  return (isNarrow(query) ? readPlaces : loadPlaces)(kind, query, limit);
}

async function loadPlaces(kind: string, query: PlaceQuery, limit: number): Promise<Page<PlaceRow>> {
  "use cache: remote";
  publicCache();
  return readPlaces(kind, query, limit);
}

function readPlaces(kind: string, query: PlaceQuery, limit: number): Promise<Page<PlaceRow>> {
  return loadPage(query.page, limit, async (p_limit, p_offset) => {
    const { data, error } = await publicClient().rpc("search_places", {
      p_kind: kind,
      p_q: query.q,
      p_cities: query.cities,
      p_areas: query.areas ?? [],
      p_categories: query.categories,
      p_amenities: query.amenities,
      p_free: query.fee === null ? null : query.fee === "free",
      p_sort: query.sort,
      p_limit,
      p_offset,
    });
    if (error) fail("search_places", error);
    return (data ?? []) as PlaceRow[];
  });
}

export async function nearbyPlaces(publicId: string, category: string, limit = 6): Promise<NearbyPlaceRow[]> {
  return withTodaysClosures(await loadNearbyPlaces(publicId, category, limit));
}

async function loadNearbyPlaces(publicId: string, category: string, limit: number): Promise<NearbyPlaceRow[]> {
  "use cache";
  publicCache();
  const { data, error } = await publicClient().rpc("nearby_places", { p_public_id: publicId, p_category: category, p_limit: limit });
  if (error) fail("nearby_places", error);
  return (data ?? []) as NearbyPlaceRow[];
}

const publicParks = (city: "cities" | "cities!inner") =>
  publicClient()
    .from("places")
    .select(
      `address, location, is_free, place_amenities(amenity, value), entities!inner(public_id, name, matched:field_origins->latitude->>matched, ${city}(slug, name, sort_order), categories!inner(slug))`,
    )
    .in("entities.status", ["published", "stale"])
    .eq("entities.kind", "spot")
    .eq("entities.categories.slug", "park");

async function loadListParks(ward: string): Promise<Park[]> {
  "use cache";
  publicCache();
  return toParks(await readAll((from, to) => rowsOf<ParkRow>("places", publicParks("cities!inner").eq("entities.cities.slug", ward).order("entity_id").range(from, to))));
}

export async function parksById(ids: readonly string[]): Promise<Park[]> {
  "use cache";
  publicCache();
  if (ids.length === 0) return [];
  return toParks(await readAll((from, to) => rowsOf<ParkRow>("places", publicParks("cities").in("entities.public_id", ids).order("entity_id").range(from, to))));
}

type ParkSource = Omit<EntitySourceRow, "retrieved_at">;

export async function listParkSources(ward: string): Promise<ParkSource[]> {
  "use cache: remote";
  publicCache();
  const rows = await readAll((from, to) =>
    rowsOf<{ entity_sources: { sources: ParkSource }[] }>(
      "entities",
      publicClient()
        .from("entities")
        .select("public_id, cities!inner(slug), categories!inner(slug), entity_sources!inner(sources!inner(name, url, license, attribution))")
        .in("status", ["published", "stale"])
        .eq("kind", "spot")
        .eq("categories.slug", "park")
        .eq("cities.slug", ward)
        .order("public_id")
        .range(from, to),
    ),
  );
  const sources = new Map(rows.flatMap(({ entity_sources }) => entity_sources.map(({ sources: source }) => [source.name, source])));
  return [...sources.values()].sort((a, b) => a.name.localeCompare(b.name, "ja"));
}

async function loadListFacilities(): Promise<FacilityRow[]> {
  "use cache: remote";
  publicCache();
  return readAll((from, to) =>
    rowsOf<FacilityRow>(
      "entities",
      publicClient()
        .from("entities")
        .select("public_id, name, cities(slug, name, sort_order), categories(slug, name, sort_order)")
        .in("status", ["published", "stale"])
        .eq("kind", "facility")
        .order("public_id")
        .range(from, to),
    ),
  );
}

export async function placePosition(publicId: string): Promise<PlacePosition | null> {
  "use cache";
  publicCache();
  const { data, error } = await publicClient()
    .from("places")
    .select("location, entities!inner(matched:field_origins->latitude->>matched)")
    .in("entities.status", ["published", "stale"])
    .eq("entities.public_id", publicId)
    .limit(1)
    .maybeSingle();
  if (error) fail("places", error);
  return placePositionFrom(data as unknown as PlacePositionRow | null);
}

export interface EntityDetail {
  public_id: string;
  kind: "event" | "facility" | "spot";
  status: "published" | "stale";
  name: string;
  summary: string | null;
  city: { slug: string; name: string } | null;
  category: { slug: string; name: string } | null;
  areas: { slug: string; name: string }[];
  last_verified_at: string | null;
  last_fetched_at: string | null;
  event: {
    event_status: string;
    venue_name: string | null;
    address: string | null;
    is_free: boolean | null;
    fee_text: string | null;
    audiences: string[];
    official_url: string | null;
    application_url: string | null;
    place_public_id: string | null;
    place_kind: "facility" | "spot" | null;
    occurrences: { starts_on: string; ends_on: string; start_time: string | null; end_time: string | null; days_known?: boolean }[];
  } | null;
  place: {
    address: string | null;
    latitude: number | null;
    longitude: number | null;
    hours_text: string | null;
    closed_days_text: string | null;
    is_free: boolean | null;
    fee_text: string | null;
    reservation_text: string | null;
    conditions_text: string | null;
    access_text: string | null;
    official_url: string | null;
    amenities: Record<string, string>;
  } | null;
  sources: EntitySourceRow[];
}

async function loadGetEntity(publicId: string): Promise<EntityDetail | null> {
  "use cache: remote";
  cacheTag(PUBLIC_DATA_TAG);
  const { data, error } = await publicClient().rpc("get_entity", { p_public_id: publicId });
  if (error) fail("get_entity", error);
  const entity = (data as EntityDetail | null) ?? null;
  cacheLife(entity?.place ? untilTomorrow(new Date()) : PUBLIC_CACHE_LIFE);
  return entity;
}

export interface Option {
  slug: string;
  name: string;
}

export interface CityOption extends Option {
  parent?: Option | null;
}

async function citiesInMemory(): Promise<CityOption[]> {
  "use cache";
  publicCache();
  return loadListCities();
}

async function loadListCities(): Promise<CityOption[]> {
  "use cache: remote";
  publicCache();
  const { data, error } = await publicClient().from("cities").select("slug, name, parent:parent_id(slug, name)").order("sort_order");
  if (error) fail("cities", error);
  return (data ?? []) as unknown as CityOption[];
}

async function categoriesInMemory(kind: string): Promise<Option[]> {
  "use cache";
  publicCache();
  return loadListCategories(kind);
}

async function loadListCategories(kind: string): Promise<Option[]> {
  "use cache: remote";
  publicCache();
  const { data, error } = await publicClient()
    .from("categories")
    .select("slug, name")
    .eq("kind", kind)
    .order("sort_order");
  if (error) fail("categories", error);
  return data ?? [];
}

export interface IndexableEntity {
  public_id: string;
  kind: "event" | "facility" | "spot";
}

const SITEMAP_KINDS = ["event", "facility", "spot"];

export async function listIndexableEntities(): Promise<IndexableEntity[]> {
  "use cache: remote";
  publicCache();
  const now = new Date();
  const rows = await readAll((from, to) =>
    rowsOf<IndexableEntity & ListedEntity>(
      "entities",
      publicClient()
        .from("entities")
        .select(
          "public_id, kind, summary, matched:field_origins->latitude->>matched, events(event_occurrences(ends_on)), places(hours_text, closed_days_text, is_free, fee_text, reservation_text, conditions_text, access_text, official_url, location, place_amenities(amenity, value))",
        )
        .in("status", ["published", "stale"])
        .in("kind", SITEMAP_KINDS)
        .order("public_id")
        .range(from, to),
    ),
  );
  return rows.filter((row) => isListed(row, now)).map(({ public_id, kind }) => ({ public_id, kind }));
}

interface ContentChange {
  public_id: string;
  changed_at: string;
}

async function loadContentChanges(): Promise<ContentChange[]> {
  "use cache: remote";
  publicCache();
  return readAll((from, to) =>
    rowsOf<ContentChange>(
      "entity_content_changes",
      publicClient().rpc("entity_content_changes").select("public_id, changed_at").order("public_id").range(from, to),
    ),
  );
}

export async function contentChangedAt(): Promise<Map<string, string>> {
  try {
    return new Map((await loadContentChanges()).map((row) => [row.public_id, row.changed_at]));
  } catch (error) {
    unstable_rethrow(error);
    console.error(error);
    return new Map();
  }
}

interface CalendarRow extends Pick<CalendarEvent, "public_id" | "name"> {
  cities: { name: string } | null;
  categories: { slug: string } | null;
  events: (Pick<CalendarEvent, "is_free" | "event_status"> & { event_occurrences: CalendarEvent["occurrences"] })[];
}

export async function calendarEvents(now: Date): Promise<CalendarEvent[]> {
  const [events, splits] = await Promise.all([calendarInMemory(calendarRange(now)), splitEvents()]);
  return events.map((event) => ({ ...event, occurrences: splits.get(event.public_id) ?? event.occurrences }));
}

async function calendarInMemory(range: DateRange): ReturnType<typeof loadCalendarEvents> {
  "use cache";
  publicCache();
  return loadCalendarEvents(range);
}

async function loadCalendarEvents({ from: firstDay, to: lastDay }: DateRange): Promise<CalendarEvent[]> {
  "use cache: remote";
  publicCache();
  const rows = await readAll((from, to) =>
    rowsOf<CalendarRow>(
      "entities",
      publicClient()
        .from("entities")
        .select("public_id, name, cities(name), categories(slug), events!inner(is_free, event_status, event_occurrences!inner(starts_on, ends_on, start_time, end_time, days_known))")
        .in("status", ["published", "stale"])
        .eq("kind", "event")
        .lte("events.event_occurrences.starts_on", lastDay)
        .gte("events.event_occurrences.ends_on", firstDay)
        .order("public_id")
        .range(from, to),
    ),
  );
  return rows.flatMap(({ public_id, name, cities, categories, events }) =>
    [events].flat().map(({ is_free, event_status, event_occurrences }) => ({
      public_id,
      name,
      city_name: cities?.name ?? null,
      category_slug: categories?.slug ?? null,
      is_free,
      event_status,
      occurrences: event_occurrences,
    })),
  );
}

export interface Region {
  slug: string;
  name: string;
  region_type: "city" | "area";
  description: string | null;
  parent_slug?: string | null;
}

async function regionsInMemory(): Promise<Region[]> {
  "use cache";
  publicCache();
  return loadListRegions();
}

async function loadListRegions(): Promise<Region[]> {
  "use cache: remote";
  publicCache();
  const { data, error } = await publicClient().rpc("list_regions");
  if (error) fail("list_regions", error);
  return (data ?? []) as Region[];
}

export interface RegionCount {
  kind: string;
  category_slug: string | null;
  category_name: string | null;
  count: number;
}

const EVERY_REGION = "";

async function regionCountsInMemory(): ReturnType<typeof loadAllRegionCounts> {
  "use cache";
  publicCache();
  return loadAllRegionCounts();
}

async function loadAllRegionCounts(): Promise<(RegionCount & { region_slug: string })[]> {
  "use cache: remote";
  publicCache();
  return readAll((from, to) =>
    rowsOf<RegionCount & { region_slug: string }>(
      "all_region_counts",
      publicClient()
        .rpc("all_region_counts")
        .select("region_slug, kind, category_slug, category_name, count")
        .order("region_slug")
        .order("kind")
        .order("count", { ascending: false })
        .order("category_slug")
        .range(from, to),
    ),
  );
}

const countsByRegion = cache(async () => {
  const regions = new Map<string, RegionCount[]>();
  for (const { region_slug, ...count } of await regionCountsInMemory()) regions.set(region_slug, [...(regions.get(region_slug) ?? []), count]);
  return regions;
});

export async function regionCounts(slug: string): Promise<RegionCount[]> {
  return (await countsByRegion()).get(slug) ?? [];
}

export async function hasRecords(kind: string, category: string): Promise<boolean> {
  return (await regionCounts(EVERY_REGION)).some((c) => c.kind === kind && c.category_slug === category && c.count > 0);
}

export const getEntity = cache(loadGetEntity);

export const listParks = cache(loadListParks);

export const listFacilities = cache(loadListFacilities);

export const listRegions = cache(regionsInMemory);

export const listCities = cache(citiesInMemory);

export const listCategories = cache(categoriesInMemory);
