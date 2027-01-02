import { describe, expect, it } from "vitest";
import places from "../_site/PlacePages.tsx?raw";
import event from "./events/[id]/page.tsx?raw";
import { SECTIONS } from "@/site/sections";

const DETAILS = import.meta.glob<string>("./*/[[]id[]]/page.tsx", { query: "?raw", import: "default", eager: true });

function section(source: string, from: string, to: string): string {
  const start = source.indexOf(from);
  expect(start, from).toBeGreaterThan(-1);
  return source.slice(start, source.indexOf(to, start + from.length));
}

describe("detail pages", () => {
  it("keeps the detail and its metadata in cached scopes tagged as public data, so visits close together read the database once", () => {
    for (const [source, names, life] of [
      [event, ["async function CachedEventDetail", "async function cachedEventMetadata"], "cacheLife(PUBLIC_CACHE_LIFE);"],
      [places, ["async function CachedPlaceDetail", "async function cachedPlaceMetadata"], "untilTomorrow("],
    ] as const) {
      for (const name of names) {
        const code = section(source, name, "\n}\n");
        expect(code, name).toContain('"use cache";');
        expect(code, name).toContain(life);
        expect(code, name).toContain("cacheTag(PUBLIC_DATA_TAG);");
      }
    }
  });

  it("keeps what a place page shows until the day ends in the memory of a server, since there are thousands of parks and each drawing uses computing time, but not while it lists events, whose 開催中 and 終了 turn with the hour", () => {
    const code = section(places, "async function CachedPlaceDetail", "\n}\n");
    expect(code).toContain("const changesOnlyWithTheDay = events.items.length === 0 && (await closuresReadable());");
    expect(code).toContain("cacheLife(changesOnlyWithTheDay ? untilTomorrow(new Date(now)) : PUBLIC_CACHE_LIFE);");
  });

  it("draws the page of a place from the record it is given, read from the cache that all servers share, so what the admin corrected shows at once and an older copy in the memory of another server is not used until midnight", () => {
    for (const name of ["async function CachedPlaceDetail", "async function cachedPlaceMetadata"]) {
      expect(section(places, name, "\n}\n"), name).toMatch(/entity: EntityDetail \| null/);
      expect(section(places, name, "\n}\n"), name).not.toContain("getEntity(");
    }
  });

  it("asks again within minutes for a place that was not found, so one published today does not stay missing until midnight", () => {
    expect(section(places, "async function CachedPlaceDetail", "\n}\n")).toContain("cacheLife(PUBLIC_CACHE_LIFE);\n    notFound();");
    expect(section(places, "async function cachedPlaceMetadata", "\n}\n")).toContain("cacheLife(found ? untilTomorrow(new Date()) : PUBLIC_CACHE_LIFE);");
  });

  it("waits for the visit before it makes a detail page or its title, so that the host has no finished page to keep: on 2027-01-02 the other site made from these files still gave out pages made the day before, long past the hour of PUBLIC_CACHE_LIFE, to every visit for minutes, and an event that was over said 開催中. Each visit costs one render, which is the price", () => {
    for (const [source, names] of [
      [event, ["export async function generateMetadata", "async function EventDetail("]],
      [places, ["export async function placeDetailMetadata", "async function PlaceDetail("]],
    ] as const) {
      for (const name of names) expect(section(source, name, "\n}\n"), name).toMatch(/\{\n  await connection\(\);\n  const \{ id \} = await params;/);
    }
  });

  it("does not wait inside the cached scopes, where the time of a visit is not known", () => {
    for (const [source, names] of [
      [event, ["async function CachedEventDetail", "async function cachedEventMetadata"]],
      [places, ["async function CachedPlaceDetail", "async function cachedPlaceMetadata"]],
    ] as const) {
      for (const name of names) expect(section(source, name, "\n}\n"), name).not.toContain("connection()");
    }
  });

  it("makes no page at build time, so nobody gets an event as it was on the day of the last release, such as one called off or over since then", () => {
    expect(Object.keys(DETAILS).toSorted()).toEqual(Object.keys(SECTIONS).map((section) => `./${section}/[id]/page.tsx`).toSorted());
    for (const [path, page] of Object.entries(DETAILS)) expect(page, path).toMatch(/export async function generateStaticParams\(\) \{\n  return noneBuiltAhead\(\);\n\}/);
  });
});
