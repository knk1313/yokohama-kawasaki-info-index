import { isValidElement, type ReactElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { RegionSummaryPage, regionSummaryMetadata } from "./RegionPages";

vi.mock("next/cache", () => ({ cacheLife: () => {}, cacheTag: () => {} }));
vi.mock("next/server", () => ({ connection: async () => {} }));

vi.mock("@/lib/search/repository", () => {
  const row = (kind: string, category_slug: string | null, count: number) => ({ kind, category_slug, category_name: category_slug, count });
  const event = row("event", "kids", 12);
  const library = row("facility", "library", 3);
  const counts: Record<string, ReturnType<typeof row>[]> = {
    yokohama: [event, library, row("spot", "park", 58)],
    "yokohama-naka": [event, library, row("spot", "park", 50), row("spot", "museum", 2)],
    "yokohama-izumi": [event, library, row("spot", "park", 8)],
    "kawasaki-asao": [event, library, row("spot", "tourist", 1), row("spot", "museum", 1)],
    "yokohama-sakae": [event, library],
    eventful: [event],
    "kawasaki-tama": [library],
    empty: [],
    uncategorized: [event, library, row("spot", null, 1)],
    "minato-mirai": [event, library, row("spot", "park", 4)],
  };
  const names: Record<string, string> = { yokohama: "横浜市", "yokohama-naka": "横浜市中区", "yokohama-izumi": "横浜市泉区", "yokohama-sakae": "横浜市栄区" };
  const none = async () => ({ items: [], total: 0, page: 1, totalPages: 1 });
  return {
    listRegions: async () =>
      Object.keys(counts).map((slug) => ({
        slug,
        name: names[slug] ?? slug,
        region_type: slug === "minato-mirai" ? "area" : "city",
        description: null,
        parent_slug: slug.startsWith("yokohama-") ? "yokohama" : null,
      })),
    regionCounts: async (slug: string) => counts[slug],
    searchEvents: none,
    searchPlaces: none,
  };
});

const params = (slug: string) => Promise.resolve({ slug });
const metadata = (slug: string) => regionSummaryMetadata(params(slug));

async function html(slug: string): Promise<string> {
  const suspense = (RegionSummaryPage({ params: params(slug) }) as ReactElement<{ children: ReactElement<{ children: ReactElement }> }>).props.children;
  const body = suspense.props.children as ReactElement<{ params: Promise<{ slug: string }> }, (props: { params: Promise<{ slug: string }> }) => Promise<ReactElement>>;
  const page = await body.type(body.props);
  if (!isValidElement(page)) throw new Error(`no page for ${slug}`);
  return renderToStaticMarkup(page);
}

const heading = async (slug: string) => /<h1[^>]*>(.*?)<\/h1>/.exec(await html(slug))?.[1].replace("<wbr/>", "");
const sections = async (slug: string) => [...(await html(slug)).matchAll(/<h2>([^（<]*)（\d+件）/g)].map((m) => m[1]);

describe("what a region's page says it has", () => {
  it.each([
    ["yokohama-naka", "横浜市中区のイベント・公共施設・公園"],
    ["yokohama-izumi", "横浜市泉区のイベント・公共施設・公園"],
    ["kawasaki-asao", "kawasaki-asaoのイベント・公共施設・スポット"],
    ["yokohama-sakae", "横浜市栄区のイベント・公共施設"],
    ["minato-mirai", "minato-miraiのイベント・公共施設・公園"],
    ["eventful", "eventfulのイベント"],
  ])("names in the title and heading of %s only what the page has: %s, so nobody who looks for a park lands on a page without one", async (slug, words) => {
    expect((await metadata(slug)).title).toBe(`${words} | 横浜・川崎について`);
    expect(await heading(slug)).toBe(words);
  });

  it("breaks the heading after the name of the region on a phone, since it broke inside イベント", async () => {
    expect(await html("yokohama-naka")).toContain("横浜市中区の<wbr/>イベント・公共施設・公園</h1>");
  });

  it("says スポット and not 公園 for a spot without a category, since nothing shows that it is a park", async () => {
    expect(await heading("uncategorized")).toBe("uncategorizedのイベント・公共施設・スポット");
  });

  it("leaves イベント out while there is none to come, though the title then changes with the calendar, because a search result must not promise what the page lacks", async () => {
    const meta = await metadata("kawasaki-tama");
    expect(meta.title).toBe("kawasaki-tamaの公共施設 | 横浜・川崎について");
    expect(meta.description).toBe("kawasaki-tamaの公共施設を、出典と最終確認日時つきでまとめています。");
    expect(await heading("kawasaki-tama")).toBe("kawasaki-tamaの公共施設");
  });

  it("names nothing for a region without a single record", async () => {
    expect((await metadata("empty")).title).toBe("emptyの情報 | 横浜・川崎について");
    expect((await metadata("empty")).description).toBe("emptyの情報を、出典と最終確認日時つきでまとめています。");
  });

  it.each([
    ["yokohama-naka", "横浜市中区で開かれるイベントと、横浜市中区の公共施設、公園、スポットを、"],
    ["yokohama-izumi", "横浜市泉区で開かれるイベントと、横浜市泉区の公共施設、公園を、"],
    ["kawasaki-asao", "kawasaki-asaoで開かれるイベントと、kawasaki-asaoの公共施設、スポットを、"],
    ["yokohama-sakae", "横浜市栄区で開かれるイベントと、横浜市栄区の公共施設を、"],
    ["eventful", "eventfulで開かれるイベントを、"],
  ])("lists the same in the description of %s, where parks and other spots are told apart", async (slug, start) => {
    expect((await metadata(slug)).description).toBe(`${start}出典と最終確認日時つきでまとめています。`);
  });
});

describe("the sections of a region's page", () => {
  it("leaves out a kind of place it has none of, since places rarely change from day to day as events do, and an empty box only pushes the next section down", async () => {
    expect(await sections("yokohama-sakae")).toEqual(["イベント", "公共施設"]);
    expect(await sections("eventful")).toEqual(["イベント"]);
    expect(await sections("minato-mirai")).toEqual(["イベント", "公共施設", "公園・スポット"]);
  });

  it("keeps every section where there is something of each kind", async () => {
    expect(await sections("yokohama-naka")).toEqual(["イベント", "公共施設", "公園・スポット"]);
  });

  it("keeps the events of a city that has none today, with a way to the events of the other cities, since the box says that there is none here for now", async () => {
    expect(await sections("kawasaki-tama")).toEqual(["イベント", "公共施設"]);
    expect(await html("kawasaki-tama")).toContain('<a href="/events">ほかの地域のイベント</a>');
  });
});

describe("the page of a city that has wards", () => {
  const links = (markup: string) => [...markup.matchAll(/<a href="(\/areas\/[^"/]+)">([^<]*)<\/a>/g)].map((m) => [m[1], m[2]]);

  it("starts with a link to each ward that has a record, named without the city, with its number of records", async () => {
    expect(await html("yokohama")).toMatch(/<nav class="bu-shortcuts" aria-label="区">.*中区 67件.*栄区 15件.*<\/nav>/);
    expect(await html("yokohama-naka")).not.toContain("bu-shortcuts");
  });

  it("is on the way from a ward back to the list of regions, and the ward is named without it there", async () => {
    const markup = await html("yokohama-naka");
    expect(links(markup)).toContainEqual(["/areas/yokohama", "横浜市"]);
    expect(markup).toMatch(/aria-current="page"[^>]*>中区</);
  });

  it("has no link to the list of parks, which can be narrowed to a ward but not to a whole city, while the page of a ward with a park has one", async () => {
    expect(await html("yokohama")).not.toContain("/spots/map");
    expect(await html("yokohama-naka")).toContain('<a href="/spots/map?city=yokohama-naka">横浜市中区の公園の一覧</a>');
    expect(await html("minato-mirai")).not.toContain("/spots/map");
  });
});
