import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { FacilityRow } from "@/lib/facilities";
import repository from "@/lib/search/repository.ts?raw";
import region from "./RegionPages.tsx?raw";
import css from "../../area/FacilityIndex.css?raw";
import siteCss from "@/area/page.css?raw";
import source from "./FacilityIndex.tsx?raw";
import page from "../(site)/facilities/all/page.tsx?raw";
import { FacilityIndexContent, facilityIndexMetadata } from "./FacilityIndex";

const naka = { slug: "yokohama-naka", name: "横浜市中区", sort_order: 10 };
const nakahara = { slug: "kawasaki-nakahara", name: "川崎市中原区", sort_order: 50 };
const library = { slug: "library", name: "図書館", sort_order: 10 };
const childcare = { slug: "childcare", name: "児童館・子育て支援", sort_order: 45 };
const LONG = "横浜市中央図書館併設子育て総合支援センターみんなのひろば";
const rows: FacilityRow[] = [
  { public_id: "a000000001", name: "中央図書館", cities: naka, categories: library },
  { public_id: "a000000002", name: LONG, cities: naka, categories: childcare },
  { public_id: "a000000003", name: "中原図書館", cities: nakahara, categories: library },
];
const html = (list: readonly FacilityRow[] = rows) => renderToStaticMarkup(<FacilityIndexContent facilities={list} />);
const texts = (markup: string, tag: string) => [...markup.matchAll(new RegExp(`<${tag}[^>]*>(.*?)</${tag}>`, "g"))].map((m) => m[1]);

describe("the page of every public facility", () => {
  it("is drawn for a visit and not by the build, both the list and its title, since a copy made by the build comes back whenever nobody opened the page for an hour, without the facilities added since the release", () => {
    for (const name of ["async function generateMetadata", "async function CurrentFacilities"]) {
      expect(page.slice(page.indexOf(name), page.indexOf("\n}\n", page.indexOf(name))), name).toContain("await connection();");
    }
  });

  it("goes to the ward in the address once the list is there, as when a copied link to a ward is opened", () => {
    expect(page).toMatch(/<FacilityIndexPage \/>\s*<GoToHash \/>/);
  });

  it("has a main part while it loads too, so the footer does not stand where the list will be", () => {
    expect(page).toMatch(/fallback=\{\s*<main className="app__main">/);
  });

  it("links every facility once from the page itself with a plain link, so search engines and people who know only the town have a way to each of them", () => {
    expect([...html().matchAll(/<a href="\/facilities\/([0-9a-f]{10})"/g)].map((m) => m[1])).toEqual(["a000000001", "a000000002", "a000000003"]);
    expect(source).not.toMatch(/"use client"|from "next\/link"/);
  });

  it("goes from one h1 to the wards as h2 and the categories as h3", () => {
    expect([...html().matchAll(/<h[1-6][^>]*>(.*?)<\/h([1-6])>/g)].map(([, text, level]) => `${level} ${text}`)).toEqual([
      "1 横浜・川崎の公共施設一覧",
      "2 横浜市中区（2件）",
      "3 図書館",
      "3 児童館・子育て支援",
      "2 川崎市中原区（1件）",
      "3 図書館",
    ]);
  });

  it("starts with a link to each city and its number of facilities, straight after the h1 with no paragraph between them", () => {
    const markup = html();
    expect(markup).toContain('</h1><nav class="bu-shortcuts" aria-label="区">');
    expect(texts(markup.slice(markup.indexOf("<nav class=\"bu-shortcuts"), markup.indexOf("<section")), "a")).toEqual(["横浜市中区 2件", "川崎市中原区 1件"]);
    for (const [, id] of markup.matchAll(/href="#([^"]+)"/g)) expect(markup.split(`id="${id}"`)).toHaveLength(2);
  });

  it("keeps the full name in the page and cuts it by style alone, so every row has the height of one line, at least 44px", () => {
    expect(html()).toContain(`>${LONG}</a>`);
    const link = css.match(/\.app__name-list a \{([^}]*)\}/)?.[1];
    for (const line of ["overflow: hidden;", "text-overflow: ellipsis;", "white-space: nowrap;", "min-height: 44px;"]) expect(link).toContain(line);
    expect(css).not.toContain("border-bottom");
  });

  it("never lets a long name widen the column past the screen, since a grid column without a limit grows with a line that cannot wrap", () => {
    expect(siteCss).toMatch(/\.app__link-groups \{[^}]*grid-template-columns: minmax\(0, 1fr\);/);
  });

  it("has the breadcrumbs of the public facilities, on the page and as structured data", () => {
    expect(html()).toContain('"@type":"BreadcrumbList"');
    expect(html()).toContain('/facilities/all"');
    expect(html()).toMatch(/<a[^>]*href="\/facilities"[^>]*>公共施設<\/a>/);
  });

  it("says in the title what sets it apart from the list to search in, and in the description only the number and the kinds it has", () => {
    const meta = facilityIndexMetadata(rows);
    expect(meta.title).toBe("横浜・川崎の公共施設一覧（区別） | 横浜・川崎について");
    expect(meta.description).toBe("横浜市と川崎市の公共施設3件の一覧。図書館、児童館・子育て支援を区ごとに並べています。");
    expect(meta.alternates?.canonical).toBe("/facilities/all");
    expect(meta.openGraph).toMatchObject({ url: "/facilities/all", title: meta.title });
    expect(meta.robots).toBeUndefined();
  });

  it("stays out of search results and says so in one line when there is no facility at all", () => {
    const meta = facilityIndexMetadata([]);
    expect(meta.robots).toEqual({ index: false, follow: true });
    expect(meta.description).toBe("横浜市と川崎市の公共施設の一覧。");
    expect(html([])).toContain("公共施設はまだありません。");
    expect(html([])).not.toContain("<nav class=\"bu-shortcuts");
  });

  it("lets a failed read fail the page, as the list of parks does, so the last good page stays in the cache and an outage never shows or stores an empty list", () => {
    expect(source).toContain("<FacilityIndexContent facilities={await listFacilities()} />");
    expect(source).not.toMatch(/catch/);
    const read = repository.slice(repository.indexOf("async function loadListFacilities"), repository.indexOf("export async function placePosition"));
    expect(read).toMatch(/rowsOf<FacilityRow>\(\s*"entities",/);
  });

  it("reads only facilities that are public, and page by page, since one answer of the database stops at 1,000 rows without saying so", () => {
    const read = repository.slice(repository.indexOf("async function loadListFacilities"), repository.indexOf("export async function placePosition"));
    expect(read).toMatch(/readAll\(\(from, to\) =>[\s\S]*\.in\("status", \["published", "stale"\]\)\s*\.eq\("kind", "facility"\)\s*\.order\("public_id"\)\s*\.range\(from, to\)/);
  });

  it("is linked from the regions beside the cities, only when a city has a facility, which the counts already read there tell", () => {
    expect(region).toContain('const hasFacilities = counts.flat().some(({ kind, count }) => kind === "facility" && Number(count) > 0);');
    expect(region).toContain("links={hasFacilities ? [{ label: FACILITY_INDEX_LABEL, href: FACILITY_INDEX_PATH }] : []}");
  });
});
