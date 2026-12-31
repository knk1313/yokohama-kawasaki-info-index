import { afterEach, describe, expect, it, vi } from "vitest";
import repository from "./repository.ts?raw";

const SERVER_ROW_LIMIT = 1000;

interface Read {
  table: string;
  calls: [string, ...unknown[]][];
  range: [number, number] | null;
}

const server = vi.hoisted(() => ({ rows: {} as Record<string, unknown[]>, reads: [] as Read[], failAfter: Infinity }));

vi.mock("next/cache", () => ({ cacheLife: () => {}, cacheTag: () => {}, io: async () => {} }));
vi.mock("../supabase", () => ({
  publicClient: () => {
    const query = (table: string) => {
      const read: Read = { table, calls: [], range: null };
      server.reads.push(read);
      const builder: Record<string, unknown> = {
        range: (from: number, to: number) => {
          read.range = [from, to];
          return builder;
        },
        then: (resolve: (answer: unknown) => unknown) => {
          if (server.reads.length > server.failAfter) return resolve({ data: null, error: { message: "timeout" } });
          const [from, to] = read.range ?? [0, Infinity];
          return resolve({ data: (server.rows[table] ?? []).slice(from, Math.min(to + 1, from + SERVER_ROW_LIMIT)), error: null });
        },
      };
      for (const name of ["select", "in", "eq", "or", "not", "order", "lte", "gte"]) {
        builder[name] = (...args: unknown[]) => {
          read.calls.push([name, ...args]);
          return builder;
        };
      }
      return builder;
    };
    return { from: query, rpc: query };
  },
}));

afterEach(() => {
  server.rows = {};
  server.reads = [];
  server.failAfter = Infinity;
});

const id = (index: number) => index.toString(16).padStart(10, "0");
const naka = { slug: "yokohama-naka", name: "横浜市中区", sort_order: 104 };

const park = (index: number) => ({
  address: null,
  location: null,
  is_free: null,
  place_amenities: [],
  entities: { public_id: id(index), name: `公園${index}`, matched: null, cities: naka },
});

const many = <T>(count: number, row: (index: number) => T) => Array.from({ length: count }, (_, index) => row(index));

describe("the number of records in each region", () => {
  const counted = (region_slug: string, kind: string, category_slug: string | null, count: number) => ({ region_slug, kind, category_slug, category_name: category_slug, count });

  it("comes from one read for all regions, since a page that asked ward by ward ran into the time limit of the database", async () => {
    const { regionCounts } = await import("./repository");
    server.rows.all_region_counts = [counted("", "facility", "library", 3), counted("yokohama", "facility", "library", 2), counted("yokohama", "spot", null, 1), counted("kawasaki", "facility", "library", 1)];
    expect(await regionCounts("yokohama")).toEqual([
      { kind: "facility", category_slug: "library", category_name: "library", count: 2 },
      { kind: "spot", category_slug: null, category_name: null, count: 1 },
    ]);
    expect(await regionCounts("nowhere")).toEqual([]);
    expect(new Set(server.reads.map((read) => read.table))).toEqual(new Set(["all_region_counts"]));
    expect(repository).toContain("const countsByRegion = cache(");
  });

  it("tells whether a category has something to show in any region, without a search for each category", async () => {
    const { hasRecords } = await import("./repository");
    server.rows.all_region_counts = [counted("", "facility", "library", 3), counted("yokohama", "spot", "park", 2)];
    expect(await hasRecords("facility", "library")).toBe(true);
    expect(await hasRecords("spot", "library")).toBe(false);
    expect(await hasRecords("spot", "park")).toBe(false);
  });
});

describe("the places of the events of a city", () => {
  it("are read for the city and for the wards that name it as their parent, whatever their slugs look like", async () => {
    const { eventPlaces } = await import("./repository");
    server.rows.list_regions = [
      { slug: "yokohama", parent_slug: null },
      { slug: "naka", parent_slug: "yokohama" },
      { slug: "yokohama-like-area", parent_slug: null },
      { slug: "kawasaki-nakahara", parent_slug: "kawasaki" },
    ];
    await eventPlaces("yokohama");
    await eventPlaces("naka");
    const asked = server.reads.filter((read) => read.table === "entities").map((read) => read.calls.find(([name, column]) => name === "in" && column === "cities.slug")?.[2]);
    expect(asked).toEqual([["yokohama", "naka"], ["naka"]]);
  });
});

describe("the detail pages offered to search engines", () => {
  const bare = {
    hours_text: null, closed_days_text: null, is_free: null, fee_text: null, reservation_text: null, conditions_text: null, access_text: null, official_url: null,
    location: null, place_amenities: [],
  };
  const spot = (index: number, facts: object, entity: object = {}) => ({ public_id: id(index), kind: "spot", summary: null, matched: null, events: [], places: [{ ...bare, ...facts }], ...entity });

  it("leave out a place with nothing but its name, category, ward and address, and keep the others and the coming events", async () => {
    const { listIndexableEntities } = await import("./repository");
    server.rows.entities = [
      spot(1, {}),
      spot(2, { location: "0101000020E610000045F5D6C056826140C009850838084240" }, { matched: "address" }),
      spot(3, { location: "0101000020E610000045F5D6C056826140C009850838084240" }),
      spot(4, { place_amenities: [{ amenity: "playground", value: "yes" }] }),
      { public_id: id(5), kind: "event", summary: null, matched: null, events: [{ event_occurrences: [{ ends_on: "2999-01-01" }] }], places: [] },
      { public_id: id(6), kind: "event", summary: null, matched: null, events: [{ event_occurrences: [{ ends_on: "2020-01-01" }] }], places: [] },
    ];
    expect((await listIndexableEntities()).map((entity) => entity.public_id)).toEqual([id(3), id(4), id(5)]);
  });
});

describe("the sources of the parks of a ward", () => {
  const source = (name: string) => ({ name, url: `https://example.com/${name}`, license: "CC BY 4.0", attribution: `${name}（CC BY 4.0）を加工して作成` });

  it("are each named once, however many parks they gave, in an order that does not change with the parks", async () => {
    const { listParkSources } = await import("./repository");
    server.rows.entities = [
      { entity_sources: [{ sources: source("b") }] },
      { entity_sources: [{ sources: source("b") }, { sources: source("a") }] },
    ];
    expect((await listParkSources("yokohama-naka")).map(({ name }) => name)).toEqual(["a", "b"]);
    expect(server.reads[0].calls).toContainEqual(["eq", "cities.slug", "yokohama-naka"]);
  });
});

describe("the parks a detail page shows", () => {
  it("are read by their ids or by their ward, never as the list of all 4,000 parks, which took 130 of the 148 units of the shared cache that one page used", async () => {
    const { listParks, parksById } = await import("./repository");
    server.rows.places = [park(1)];
    await listParks("yokohama-naka");
    expect((await parksById([id(1)])).map((one) => one.id)).toEqual([id(1)]);
    expect(server.reads[0].calls).toContainEqual(["eq", "entities.cities.slug", "yokohama-naka"]);
    expect(server.reads[1].calls).toContainEqual(["in", "entities.public_id", [id(1)]]);
  });

  it("have their pins even when their ward is not known, so the read by id does not ask for a ward", async () => {
    const { parksById } = await import("./repository");
    await parksById([id(1)]);
    expect(String(server.reads[0].calls[0][1])).toContain(" cities(slug");
  });

  it("ask the database nothing when there is no park nearby", async () => {
    const { parksById } = await import("./repository");
    expect(await parksById([])).toEqual([]);
    expect(server.reads).toHaveLength(0);
  });
});

describe("reads that can be longer than the 1000 rows the database answers at once", () => {
  it("gives every park of a ward even with more than 2000 of them, since a park cut off is missing from the list without a sign", async () => {
    const { listParks } = await import("./repository");
    server.rows.places = many(2345, park);
    const parks = await listParks("yokohama-naka");
    expect(new Set(parks.map((one) => one.id)).size).toBe(2345);
    expect(server.reads.map((read) => read.range)).toEqual([[0, 999], [1000, 1999], [2000, 2999]]);
  });

  it("shows the closure of a place after the first 1000 places that have closing days", async () => {
    const { searchPlaces } = await import("./repository");
    const { parsePlaceQuery } = await import("./params");
    const today = new Date().toISOString().slice(0, 4);
    server.rows.places = many(1500, (index) => ({ closed_days_text: index === 1400 ? `${Number(today) - 1}年1月1日〜${Number(today) + 1}年12月31日は工事のため休館` : "月曜日", entities: { public_id: id(index) } }));
    server.rows.search_places = [{ public_id: id(1400), hours_text: "9:00〜17:00", total_count: 1 }];
    const { items } = await searchPlaces("facility", parsePlaceQuery({}));
    expect(items[0].hours_text).toContain("休館");
  });

  it("reads one more, empty page when the last page is full, rather than guessing that it was the last", async () => {
    const { listParks } = await import("./repository");
    server.rows.places = many(1000, park);
    expect(await listParks("yokohama-naka")).toHaveLength(1000);
    expect(server.reads).toHaveLength(2);
  });

  it("orders each of these reads by a key that no two rows share, so no row falls between two pages", async () => {
    const { listParks, parksById, listFacilities, listIndexableEntities, contentChangedAt, calendarEvents, eventPlaces, listParkSources, searchPlaces } = await import("./repository");
    const { parsePlaceQuery } = await import("./params");
    server.rows.search_places = [{ public_id: id(1), hours_text: null, total_count: 1 }];
    await Promise.all([listParks("yokohama-naka"), parksById([id(1)]), listFacilities(), listIndexableEntities(), contentChangedAt(), calendarEvents(new Date()), eventPlaces("yokohama"), listParkSources("yokohama-naka"), searchPlaces("facility", parsePlaceQuery({}))]);
    const paged = server.reads.filter((read) => !["search_places", "list_regions"].includes(read.table));
    expect(paged).toHaveLength(10);
    for (const { table, calls, range } of paged) {
      expect(range, table).toEqual([0, 999]);
      expect(calls.filter(([name]) => name === "order"), table).toEqual([["order", table === "places" ? "entity_id" : "public_id"]]);
    }
  });

  it("throws when a later page fails, so a list without its end is never kept in the cache", async () => {
    const { listParks } = await import("./repository");
    server.rows.places = many(2345, park);
    server.failAfter = 1;
    await expect(listParks("yokohama-naka")).rejects.toThrow("places: timeout");
  });

  it("leaves no read of entities or places without pages, apart from the read of a single place", () => {
    const reads = repository.replaceAll("publicParks(", '.from("places")(').split(/(?=\nexport async function |\nasync function |\nconst )/).filter((code) => !code.startsWith("\nconst ")).filter((code) => /\.from\("(?:entities|places)"\)/.test(code));
    expect(reads.length).toBeGreaterThan(5);
    for (const code of reads) expect(code, code.slice(0, 80)).toMatch(/readAll|\.maybeSingle\(\)/);
  });
});
