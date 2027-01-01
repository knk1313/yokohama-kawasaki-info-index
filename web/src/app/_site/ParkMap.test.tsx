import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { toParks, type ParkFeature, type ParkRow, type PlacedPark } from "@/lib/parks/parks";
import repository from "@/lib/search/repository.ts?raw";
import finder from "./ParkFinder.tsx?raw";
import source from "../../area/ParkMap.tsx?raw";
import region from "./RegionPages.tsx?raw";
import { ParkCount, ParkFilters, ParkFinder, ParkList, PositionNote, UnknownNote } from "./ParkFinder";
import { pinName } from "../../area/ParkMap";
import { ParkCard } from "./ParkMap";
import { ParkMapContent, ParkWards, parkMapMetadata } from "./ParkMapPage";
import parkMapPage from "./ParkMapPage.tsx?raw";

const row = (public_id: string, name: string, over: Partial<ParkRow> = {}, matched: string | null = null): ParkRow => ({
  address: "神奈川県横浜市中区山下町1-1",
  location: "0101000020E610000045F5D6C056826140C009850838084240",
  is_free: null,
  place_amenities: [],
  ...over,
  entities: { public_id, name, matched, cities: { slug: "yokohama-naka", name: "横浜市中区", sort_order: 10 } },
});
const parks = toParks([
  row("p1", "山下公園", { is_free: true, place_amenities: [{ amenity: "playground", value: "yes" }, { amenity: "sandbox", value: "unknown" }, { amenity: "parking", value: "no" }] }, "address"),
  row("p2", "港の見える丘公園"),
  row("p3", "中央公園", { location: null }),
]);
const byId = (id: string) => parks.find((park) => park.id === id) as PlacedPark;
const html = renderToStaticMarkup;

const NAKA = { slug: "yokohama-naka", name: "横浜市中区" };
const OPEN_DATA = [{ name: "公園データ一覧", url: "https://example.com/parks", retrieved_at: null, license: "CC BY 4.0", attribution: "神奈川県「公園データ一覧」（CC BY 4.0）を加工して作成" }];
const YOKOHAMA = { slug: "yokohama", name: "横浜市", count: 3, wards: [{ slug: "yokohama-naka", name: "中区", count: 3 }] };

describe("park map page", () => {
  it("opens with the wards alone, since 1,900 parks at once made a page of 1.2 MB, and links each to the parks of that ward", () => {
    const markup = html(<ParkWards cities={[YOKOHAMA]} />);
    expect(markup).toContain('<h1 class="app__page-title">横浜・川崎の公園の一覧</h1>');
    expect(markup).toContain("<h2>横浜市（3件）</h2>");
    expect(markup).toContain('<a href="/spots/map?city=yokohama-naka">中区（3件）</a>');
    expect(markup).not.toContain("app__park-map");
  });

  it("has every park of the ward in the page itself with a link to its details, so readers without the map have the same places", () => {
    const markup = html(<ParkMapContent ward={NAKA} parks={parks} sources={[]} />);
    expect([...markup.matchAll(/href="\/spots\/(p\d)"/g)].map((m) => m[1]).sort()).toEqual(["p1", "p2", "p3"]);
    expect(markup).toContain('<h1 class="app__page-title">横浜市中区の公園の一覧</h1>');
    expect(markup).toContain('<a href="/spots/map">公園の一覧</a>');
    expect(markup).toContain('"@type":"BreadcrumbList"');
  });

  it("stays under 500 KB with 400 parks in one ward, counting the copy of the data that the page carries for the browser", () => {
    const many = Array.from({ length: 400 }, (_, i) => ({ ...byId("p1"), id: String(i).padStart(10, "0") }));
    expect(html(<ParkMapContent ward={NAKA} parks={many} sources={OPEN_DATA} />).length + JSON.stringify(JSON.stringify(many)).length).toBeLessThan(500_000);
  });

  it("credits the sources of the ward's parks after the list, with a link to each licence, as the page of a single park does, since CC BY asks for it wherever 遊具 and 駐車場 are shown", () => {
    const markup = html(<ParkMapContent ward={NAKA} parks={parks} sources={OPEN_DATA} />);
    expect(markup).toMatch(/href="https:\/\/example\.com\/parks"[^>]*>神奈川県「公園データ一覧」/);
    expect(markup).toMatch(/href="https:\/\/creativecommons\.org\/licenses\/by\/4\.0\/deed\.ja"[^>]*>CC BY 4\.0を加工/);
    expect(markup.indexOf("app__park-list")).toBeLessThan(markup.indexOf("情報の出典"));
    expect(html(<ParkMapContent ward={NAKA} parks={parks} sources={[]} />)).not.toContain("情報の出典");
  });

  it("offers the page of the wards to search engines, with the words people add to 公園 in the title", () => {
    const meta = parkMapMetadata(110, null);
    expect(meta.alternates?.canonical).toBe("/spots/map");
    expect(meta.title).toBe("横浜・川崎の公園の一覧（遊具・砂場・駐車場） | 横浜・川崎について");
    expect(meta.description).toContain("公園110件");
    expect(meta.robots).toBeUndefined();
  });

  it("keeps the page of one ward out of search results, as other filtered lists, since /areas/yokohama-naka/spots/park already offers the same parks", () => {
    const meta = parkMapMetadata(110, NAKA);
    expect(meta.title).toBe("横浜市中区の公園の一覧 | 横浜・川崎について");
    expect(meta.robots).toEqual({ index: false, follow: true });
    expect(meta.alternates?.canonical).toBe("/spots/map");
  });

  it("stays out of search results and says so in one line when there is no park at all", () => {
    expect(parkMapMetadata(0, null).robots).toEqual({ index: false, follow: true });
    expect(html(<ParkWards cities={[]} />)).toContain("公園はまだありません。");
  });

  it("leaves out the empty map when no park has a position, and keeps the list", () => {
    const markup = html(<ParkFinder parks={[byId("p3")]} />);
    expect(markup).not.toContain("app__park-map");
    expect(markup).toContain('href="/spots/p3"');
    expect(html(<PositionNote parks={[byId("p3")]} />)).toBe("");
  });

  it("reads only parks that are public, and only parks: museums and sights lack playgrounds and sandboxes, so the filters would hide them for no reason", () => {
    expect(repository).toContain('.in("entities.status", ["published", "stale"])\n    .eq("entities.kind", "spot")\n    .eq("entities.categories.slug", "park")');
    expect(repository.match(/rowsOf<ParkRow>\("places", publicParks\(/g)).toHaveLength(2);
    expect(repository.match(/rowsOf<ParkRow>/g)).toHaveLength(2);
  });

  it("lists the cities themselves in one list, without a heading for each, where no city is divided into wards", () => {
    const town = (slug: string, name: string, count: number) => ({ slug, name, count, wards: [{ slug, name, count }] });
    const markup = html(<ParkWards cities={[town("hibari", "ひばり市", 3), town("misaki", "みさき町", 1)]} />);
    expect(markup.match(/<ul/g)?.length).toBe(html(<ParkWards cities={[town("hibari", "ひばり市", 3)]} />).match(/<ul/g)?.length);
    expect(markup).not.toContain("<h2");
    expect(markup).toContain('href="/spots/map?city=misaki"');
  });

  it("is linked with the ward or the undivided city chosen from its own page when it has a park, and not from an area or a city with wards, which the list cannot choose", () => {
    expect(region).toContain('region.region_type === "city" && wards.length === 0 && summary.kind.kind === "spot" && summary.categories.some((c) => c.slug === "park")');
    expect(region).toContain("href: parkMapHref(slug),");
  });
});

describe("park filters", () => {
  const filters = (features: ParkFeature[] = []) => html(<ParkFilters parks={parks} features={features} onChange={() => {}} />);

  it("are switches that say whether they are on", () => {
    expect([...filters(["playground"]).matchAll(/aria-pressed="(true|false)"/g)].map((m) => m[1])).toEqual(["true", "false"]);
  });

  it("are offered only for what at least one park is known to have, since a switch that empties the list is of no use", () => {
    expect(filters()).toContain("遊具");
    expect(filters()).toContain("無料");
    expect(filters()).not.toMatch(/砂場|駐車場/);
  });

  it("say the number aloud when it changes, and how many of the parks have no pin, so a missing pin is not read as no park, unless there is no map at all", () => {
    expect(html(<ParkCount parks={parks} />)).toBe('<p class="app__park-count" role="status">3件<span>（1件は地図に印なし）</span></p>');
    expect(html(<ParkCount parks={[byId("p2")]} />)).toContain("1件</p>");
    expect(html(<ParkCount parks={[byId("p3")]} />)).toContain("1件</p>");
  });

  it("say that parks whose condition is not known are left out, as the list of /spots does, so 砂場 4件 is not read as only four sandboxes", () => {
    const note = (features: ParkFeature[]) => html(<UnknownNote features={features} />);
    expect(note(["playground"])).toContain("「遊具」の情報がない公園は、結果に含めていません。");
    expect(note(["sandbox", "free"])).toContain("「砂場」「料金」の情報がない公園は、結果に含めていません。");
    expect(note([])).toBe("");
    expect(finder).toContain("<UnknownNote features={features} />");
  });

  it("do not touch the address, since the analytics would count each press as another page view", () => {
    expect(finder).not.toMatch(/replaceState|pushState|useRouter/);
  });

  it("never move the map, so someone who has zoomed to their own streets keeps them while switching 遊具 on", () => {
    expect(finder).toContain("const placed = useMemo(() => parks.filter(isPlaced), [parks]);");
    expect(finder).toContain("frame={placed}");
    expect(source).toContain("}, [frame]);");
  });
});

describe("park card and list", () => {
  it("shows the city, only what the park is known to have, the details page and the way there", () => {
    const card = html(<ParkCard park={byId("p1")} onClose={() => {}} />);
    expect(card).toContain("山下公園<span>横浜市中区</span>");
    for (const known of ["遊具", "無料"]) expect(card).toContain(known);
    for (const other of ["砂場", "駐車場"]) expect(card).not.toContain(other);
    expect(card).toContain('href="/spots/p1"');
    expect(card).toMatch(/href="https:\/\/www\.google\.com\/maps[^"]*"[^>]*data-outbound="map"/);
  });

  it("says on the card that the pin was worked out from the address, and leaves the link to the map out when there is no address", () => {
    expect(html(<ParkCard park={byId("p1")} onClose={() => {}} />)).toContain("印はおおよその位置");
    expect(html(<ParkCard park={byId("p2")} onClose={() => {}} />)).not.toContain("印はおおよその位置");
    expect(html(<ParkCard park={{ ...byId("p2"), address: null }} onClose={() => {}} />)).not.toContain('data-outbound="map"');
  });

  it("credits the address points of the ministry, as their terms ask, whenever a pin was made from them", () => {
    expect(html(<PositionNote parks={parks} />)).toContain("国土交通省「街区レベル位置参照情報」（2025年）を加工して作成");
    expect(html(<PositionNote parks={[parks.find((park) => park.id === "p2")!]} />)).not.toContain("国土交通省");
  });

  it("shows nothing for a park of which nothing is known, instead of a row of 不明", () => {
    expect(html(<ParkList parks={[byId("p2")]} />)).not.toContain("app__park-features");
  });

  it("names a pin by its park, and a pin that stands for several by their number and what pressing it does", () => {
    expect(pinName([byId("p1")])).toBe("山下公園");
    expect(pinName([byId("p1"), byId("p2")])).toBe("公園2か所、拡大");
  });
});

describe("the counts on the page of all parks", () => {
  it("are read for a visit and not by the build, both on the page and in its title, since what the build read comes back whenever nobody opened the page for an hour", () => {
    for (const name of ["async function parkMapPageMetadata", "async function ChosenParkMap"]) {
      expect(parkMapPage.slice(parkMapPage.indexOf(name), parkMapPage.indexOf("\n}\n", parkMapPage.indexOf(name))), name).toMatch(/\{\n  await connection\(\);/);
    }
  });
});
