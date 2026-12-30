import { describe, expect, it, vi } from "vitest";
import regionPages from "../../app/_site/RegionPages.tsx?raw";
import { regionListMetadata } from "../../app/_site/RegionPages";

vi.mock("next/cache", () => ({ cacheLife: () => {}, cacheTag: () => {} }));

vi.mock("@/lib/search/repository", () => ({
  listRegions: async () => [
    { slug: "yokohama-hodogaya", name: "横浜市保土ケ谷区", region_type: "city", description: null, parent_slug: "yokohama" },
    { slug: "minato-mirai", name: "みなとみらい", region_type: "area", description: null, parent_slug: null },
  ],
  regionCounts: async () => [
    { kind: "event", category_slug: "kids", category_name: "子供向け", count: 7 },
    { kind: "facility", category_slug: "library", category_name: "図書館", count: 5 },
    { kind: "facility", category_slug: null, category_name: null, count: 1 },
  ],
}));

const metadata = (slug: string, kind: string, category?: string) => regionListMetadata(Promise.resolve({ slug, kind, category }), Promise.resolve({}));

describe("the search result of a region's list", () => {
  it("names the ward with its city, what the list has, and the number of records in the description", async () => {
    const page = await metadata("yokohama-hodogaya", "facilities");
    expect(page.title).toBe("横浜市保土ケ谷区の公共施設一覧 | 横浜・川崎について");
    expect(page.description).toBe("横浜市保土ケ谷区の公共施設を6件まとめています。出典と最終確認日時つきで、公式サイトの情報を確かめられます。");
  });

  it("names the category in place of the kind on the list of one category", async () => {
    expect((await metadata("yokohama-hodogaya", "facilities", "library")).title).toBe("横浜市保土ケ谷区の図書館一覧 | 横浜・川崎について");
    expect((await metadata("yokohama-hodogaya", "events", "kids")).description).toContain("横浜市保土ケ谷区の子供向けのイベントを7件まとめています。");
  });

  it("calls an area by its own name", async () => {
    expect((await metadata("minato-mirai", "facilities")).title).toBe("みなとみらいの公共施設一覧 | 横浜・川崎について");
  });

  it("is an unknown page, kept out of search results, for a kind of list this site does not have", async () => {
    for (const kind of ["workspaces", "seasons"]) expect(await metadata("yokohama-hodogaya", kind)).toEqual({ title: "ページが見つかりません | 横浜・川崎について", robots: { index: false } });
  });

  it("uses the same words in the page heading as in the title, so the page reads as the one that was searched for", () => {
    expect(regionPages.match(/listLabel\(kind, categoryInfo\?\.name\)/g)).toHaveLength(2);
  });
});
