import { describe, expect, it } from "vitest";
import actions from "../admin/actions.ts?raw";
import repository from "./repository.ts?raw";
import { PUBLIC_CACHE_LIFE, PUBLIC_DATA_TAG, eventSearchArgs, untilTomorrow } from "./cache";
import { parseEventQuery } from "./params";

const PUBLIC_READS = [
  "loadEvents",
  "loadSplitEvents",
  "loadEventPlaces",
  "loadPlaces",
  "loadClosures",
  "loadListCities",
  "loadListCategories",
  "listIndexableEntities",
  "loadContentChanges",
  "loadCalendarEvents",
  "loadListFacilities",
  "loadListRegions",
  "loadAllRegionCounts",
];

function body(name: string): string {
  const start = repository.search(new RegExp(`async function ${name}\\(`));
  expect(start, name).toBeGreaterThan(-1);
  return repository.slice(start, repository.indexOf("\n}\n", start));
}

describe("public data cache", () => {
  it("keeps the reads that many pages use in the cache shared by all server instances, under one tag", () => {
    for (const name of PUBLIC_READS) {
      const code = body(name);
      expect(code, name).toContain('"use cache: remote";');
      expect(code, name).toContain("publicCache();");
    }
    expect(repository).toContain("cacheTag(PUBLIC_DATA_TAG)");
  });

  it("keeps what one page or one ward reads in the memory of the server that draws it, since a free plan counts every 8 KB read from the shared cache", () => {
    for (const name of ["loadNearbyPlaces", "placePosition", "parksById", "loadListParks"]) {
      const code = body(name);
      expect(code, name).toContain('"use cache";');
      expect(code, name).toContain("publicCache();");
    }
  });

  it("keeps the record of one page in the cache shared by all servers, so that a correction in the admin reaches every server, and keeps a place until midnight, since a shorter life would shorten that of its page", () => {
    const code = body("loadGetEntity");
    expect(code).toContain('"use cache: remote";');
    expect(code).toContain("cacheTag(PUBLIC_DATA_TAG);");
    expect(code).toContain("cacheLife(entity?.place ? untilTomorrow(new Date()) : PUBLIC_CACHE_LIFE);");
  });

  it("asks the memory of the server first for the long lists that nearly every page needs, so that a run of a crawler over thousands of pages reads them from the shared cache once in five minutes and not once a page", () => {
    for (const [name, shared] of [
      ["splitEventsInMemory", "return loadSplitEvents();"],
      ["closuresInMemory", "return loadClosures(day);"],
      ["calendarInMemory", "return loadCalendarEvents(range);"],
      ["regionCountsInMemory", "return loadAllRegionCounts();"],
      ["citiesInMemory", "return loadListCities();"],
      ["categoriesInMemory", "return loadListCategories(kind);"],
    ]) {
      const code = body(name);
      expect(code, name).toContain('"use cache";');
      expect(code, name).toContain("publicCache();");
      expect(code, name).toContain(shared);
      expect(repository.split(shared.replace("return ", "").replace(/\(.*/, "(")).length - 1, `${name} is the only caller`).toBe(2);
    }
    expect(repository).toContain("const closuresOn = cache((day: string) => closuresInMemory(day));");
    expect(body("regionsInMemory")).toContain('"use cache";');
    for (const exported of ["listRegions = cache(regionsInMemory)", "listCities = cache(citiesInMemory)", "listCategories = cache(categoriesInMemory)"]) {
      expect(repository).toContain(`export const ${exported};`);
    }
  });

  it("keeps a list that few pages share, such as that of one ward, of one venue, of a search word or from the second page on, only in the memory of the server, since a crawler opens each of the thousand pages once and every copy in the shared cache would be written for nothing", () => {
    expect(repository).toContain("return page > 1 || Boolean(q) || cities.length > 0 || Boolean(areas?.length) || Boolean(place);");
    for (const [name, read] of [
      ["eventsInMemory", "return (narrow ? readEvents : loadEvents)(args, page);"],
      ["placesInMemory", "return (isNarrow(query) ? readPlaces : loadPlaces)(kind, query, limit);"],
    ]) {
      expect(body(name), name).toContain('"use cache";');
      expect(body(name), name).toContain("publicCache();");
      expect(body(name), name).toContain(read);
    }
    expect(body("searchEvents")).toContain("eventsInMemory(eventSearchArgs(query, now, limit), query.page, isNarrow(query))");
    expect(body("searchPlaces")).toContain("placesInMemory(kind, query, limit)");
  });

  it("keeps a page that changes only with the day until midnight in Japan, or a few minutes past it when drawn just before", () => {
    expect(untilTomorrow(new Date("2027-01-02T09:00:00+09:00"))).toEqual({ stale: 60, revalidate: 15 * 3600 - 1, expire: 15 * 3600 });
    expect(untilTomorrow(new Date("2027-01-02T00:00:00+09:00")).expire).toBe(24 * 3600);
    expect(untilTomorrow(new Date("2027-01-02T14:59:59Z")).expire).toBe(300);
  });

  it("never asks for less than five minutes, below which Next.js would draw the page again for every visit", () => {
    expect(untilTomorrow(new Date("2027-01-02T23:58:00+09:00"))).toEqual({ stale: 60, revalidate: 299, expire: 300 });
  });

  it("serves cached data for a minute without asking, refreshes it in the background after five minutes, and drops it after an hour", () => {
    expect(PUBLIC_CACHE_LIFE).toEqual({ stale: 60, revalidate: 300, expire: 3600 });
    expect(PUBLIC_DATA_TAG).toBe("public-data");
  });

  it("builds the same event search key for any time of the same day in Japan, so a request does not miss the cache by its clock", () => {
    const query = parseEventQuery({ date: "weekend" });
    const morning = eventSearchArgs(query, new Date("2026-12-10T00:30:00+09:00"), 20);
    const night = eventSearchArgs(query, new Date("2026-12-10T23:50:00+09:00"), 20);
    expect(morning).toEqual(night);
    expect(morning.day).toBe("2026-12-10");
  });

  it("asks for known days only when the reader chose certain days, so a month with two days left still lists what is only known to fall within a period", () => {
    const asked = (date: string | undefined, now: string) => eventSearchArgs(parseEventQuery({ date }), new Date(now), 20).params;
    expect(asked("today", "2027-01-30T09:00:00+09:00")).toMatchObject({ p_from: "2027-01-30", p_to: "2027-01-30", p_known_days: true });
    expect(asked("weekend", "2027-01-30T09:00:00+09:00")).toMatchObject({ p_from: "2027-01-30", p_to: "2027-01-31", p_known_days: true });
    expect(asked("month", "2027-01-30T09:00:00+09:00")).toMatchObject({ p_from: "2027-01-30", p_to: "2027-01-31", p_known_days: false });
    expect(asked(undefined, "2027-01-30T09:00:00+09:00")).toMatchObject({ p_from: null, p_to: null, p_known_days: false });
  });

  it("builds a new key when the day changes in Japan, so ended events and date presets move with the date", () => {
    const query = parseEventQuery({});
    const today = eventSearchArgs(query, new Date("2026-12-10T23:50:00+09:00"), 20);
    const tomorrow = eventSearchArgs(query, new Date("2026-12-11T00:10:00+09:00"), 20);
    expect(today.day).not.toBe(tomorrow.day);
  });

  it("reads the calendar for the same days on the top page and on /calendar, so both share one cached read of all days of every coming event, in pages under the limit of 1000 rows", () => {
    expect(body("calendarEvents")).toContain("calendarInMemory(calendarRange(now))");
    const code = body("loadCalendarEvents");
    expect(repository).toContain("async function loadCalendarEvents({ from: firstDay, to: lastDay }: DateRange)");
    expect(code).toContain('.lte("events.event_occurrences.starts_on", lastDay)');
    expect(code).toContain('.gte("events.event_occurrences.ends_on", firstDay)');
    expect(code).toContain('.order("public_id")');
    expect(code).toContain("await readAll(");
  });

  it("reads the parts of split exhibitions once for every list and the calendar, whole and not only the coming ones, and lists the events as they are when that read fails", () => {
    for (const name of ["searchEvents", "calendarEvents"]) expect(body(name), name).toContain("splitEvents()");
    const code = body("loadSplitEvents");
    expect(code).not.toMatch(/\.(gte|lte)\(/);
    expect(code).toContain("isSplit(occurrences)");
    expect(code).toContain("await readAll(");
    expect(repository).toContain("const splitEventsOnce = cache(() => splitEventsInMemory());");
    expect(body("splitEvents")).toContain("return new Map();");
  });

  it("drops the cached public data whenever the admin changes data, so approvals show up at once", () => {
    const refresh = actions.slice(actions.indexOf("function refresh()"), actions.indexOf("\n}\n", actions.indexOf("function refresh()")));
    expect(refresh).toContain("updateTag(PUBLIC_DATA_TAG)");
  });
});

describe("ids listed for prerendering", () => {
  it("lists the published ids of the kind", async () => {
    const { staticIds } = await import("./cache");
    const rows = [
      { public_id: "a1", kind: "event" },
      { public_id: "b2", kind: "spot" },
    ];
    expect(staticIds(rows, "event")).toEqual([{ id: "a1" }]);
  });

  it("builds only some pages of a kind ahead and leaves the rest to their first visit, since thousands of parks would use up the build and the cache of a free plan", async () => {
    const { staticIds, BUILT_AHEAD } = await import("./cache");
    const parks = Array.from({ length: 4000 }, (_, n) => ({ public_id: String(n), kind: "spot" }));
    expect(staticIds(parks, "spot")).toHaveLength(BUILT_AHEAD);
  });

  it("lists one id that no entity has when none is published, since Cache Components refuses an empty list", async () => {
    const { staticIds, UNUSED_ID } = await import("./cache");
    expect(staticIds([], "event")).toEqual([{ id: UNUSED_ID }]);
    expect(UNUSED_ID).toMatch(/^[0-9a-f]{10}$/);
  });
});
