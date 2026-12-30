import { describe, expect, it } from "vitest";
import eventsPage from "../app/(site)/events/page.tsx?raw";
import placePages from "../app/_site/PlacePages.tsx?raw";
import { REGION_KINDS, listLabel, regionKind, regionPath, regionTotal, scopeFor, summarize, withRecords } from "./regions";

describe("regions", () => {
  it("scopes a city by municipality and an area by its drawn boundary", () => {
    expect(scopeFor({ slug: "yokohama-naka", region_type: "city" })).toEqual({ cities: ["yokohama-naka"], areas: [] });
    expect(scopeFor({ slug: "minato-mirai", region_type: "area" })).toEqual({ cities: [], areas: ["minato-mirai"] });
  });

  it("builds nested region paths", () => {
    expect(regionPath("yokohama-naka")).toBe("/areas/yokohama-naka");
    expect(regionPath("yokohama-naka", "facilities", "library")).toBe("/areas/yokohama-naka/facilities/library");
  });

  it("accepts the three list kinds as path segments and nothing else", () => {
    expect(regionKind("spots")?.kind).toBe("spot");
    for (const segment of ["workspaces", "seasons", "cafes"]) expect(regionKind(segment)).toBeNull();
  });

  it("sums counts per kind and keeps categories with names", () => {
    const summaries = summarize([
      { kind: "facility", category_slug: "library", category_name: "図書館", count: 3 },
      { kind: "facility", category_slug: null, category_name: null, count: 2 },
      { kind: "spot", category_slug: "park", category_name: "公園", count: 7 },
    ]);
    expect(summaries.map((s) => [s.kind.kind, s.total])).toEqual([
      ["event", 0],
      ["facility", 5],
      ["spot", 7],
    ]);
    expect(summaries[1].categories).toEqual([{ slug: "library", name: "図書館", count: 3 }]);
    expect(regionTotal(summaries)).toBe(12);
  });

  it("keeps only the regions that have a published record, with their totals, how many of those are events, and in the same order, so a ward without any record yet is never offered", async () => {
    const counts: Record<string, number> = { "yokohama-naka": 3, "kawasaki-asao": 0, "kawasaki-nakahara": 1 };
    const regions = Object.keys(counts).map((slug) => ({ slug, name: slug }));
    const load = async (slug: string) =>
      counts[slug]
        ? [
            { kind: "event", category_slug: null, category_name: null, count: counts[slug] - 1 },
            { kind: "facility", category_slug: null, category_name: null, count: 1 },
          ]
        : [];
    expect(await withRecords(regions, load)).toEqual([
      { slug: "yokohama-naka", name: "yokohama-naka", total: 3, events: 2 },
      { slug: "kawasaki-nakahara", name: "kawasaki-nakahara", total: 1, events: 0 },
    ]);
  });

  it("keeps a region already chosen in the URL even without a record, so the filter panel still shows why the list is empty and does not drop the condition on the next submit", async () => {
    const regions = [{ slug: "yokohama-naka" }, { slug: "kawasaki-asao" }, { slug: "kawasaki-tama" }];
    expect(await withRecords(regions, async () => [], ["kawasaki-asao"])).toEqual([{ slug: "kawasaki-asao", total: 0, events: 0 }]);
  });

  it("passes the chosen cities to the filter panels of the event and place lists", () => {
    for (const source of [eventsPage, placePages]) expect(source).toContain("withRecords(all, regionCounts, query.cities)");
  });

  it("names a category list of events with the word for events, so 子供向け reads as 子供向けのイベント and 地域イベント is not doubled", () => {
    const [events, facilities] = REGION_KINDS;
    expect(listLabel(events, "子供向け")).toBe("子供向けのイベント");
    expect(listLabel(events, "地域イベント")).toBe("地域イベント");
    expect(listLabel(facilities, "図書館")).toBe("図書館");
    expect(listLabel(events, null)).toBe("イベント");
    expect(listLabel(facilities, undefined)).toBe("公共施設");
  });
});
