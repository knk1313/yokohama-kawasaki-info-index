import { describe, expect, it } from "vitest";
import repository from "@/lib/search/repository.ts?raw";
import source from "./sitemap.ts?raw";

describe("sitemap", () => {
  it("lists the weekend list and each category list only while it has something to show, since an empty one is kept out of search results", () => {
    expect(source).toContain('if ((await searchEvents(parseEventQuery({ date: "weekend" }), now, 1)).total > 0) urls.push("/events?date=weekend");');
    expect(source).toContain("if (await hasRecords(list.kind, category.slug)) urls.push(`${list.path}?category=${category.slug}`);");
  });

  it("lists the children's events of this weekend only while there are some", () => {
    expect(source).toContain('if ((await searchEvents(parseEventQuery({ date: "weekend", category: "kids" }), now, 1)).total > 0) urls.push("/events?date=weekend&category=kids");');
  });

  it("escapes & in the address of a list with two conditions, since Next.js writes addresses as they are and a bare & breaks the whole XML file", () => {
    expect(source).toContain('landings.map((path) => ({ url: absoluteUrl(path).replaceAll("&", "&amp;") }))');
  });

  it("covers the category lists of events, facilities and spots, the same three kinds the top page links", () => {
    expect(source).toContain('{ path: "/events", kind: "event"');
    expect(source).toContain('(["facility", "spot"] as const)');
  });

  it("lists the page of all parks only while there is one", () => {
    expect(source).toContain('if ((await searchPlaces("spot", parsePlaceQuery({ category: "park" }), 1)).total > 0) urls.push(PARK_MAP_PATH);');
  });

  it("lists the page of every public facility only while there is one, with no lastmod", () => {
    expect(source).toContain('if ((await searchPlaces("facility", parsePlaceQuery({}), 1)).total > 0) urls.push(FACILITY_INDEX_PATH);');
  });

  it("lists the calendar, whose address stays the same while its months move on", () => {
    expect(source).toContain('["/", "/events", "/calendar", "/facilities", "/spots", "/areas"]');
  });

  it("takes the detail pages from the kinds that have a page of their own", () => {
    expect(repository).toContain('const SITEMAP_KINDS = ["event", "facility", "spot"];');
  });

  it("is made when it is asked for and not by the build, since the list of the day of the release comes back whenever nobody asked for a day, and a search engine would miss the pages added since", () => {
    expect(source).toContain("  await connection();\n  return currentSitemap();");
  });

  it("is rebuilt at most once an hour for all servers together, so the checks above do not run on every request", () => {
    expect(source).toMatch(/async function currentSitemap\(\)[^{]*\{\n  "use cache: remote";\n  cacheLife\("hours"\);/);
  });
});
