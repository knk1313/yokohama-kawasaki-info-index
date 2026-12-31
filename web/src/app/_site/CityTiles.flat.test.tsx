import { renderToStaticMarkup } from "react-dom/server";
import { afterAll, beforeAll, describe, expect, it, vi } from "vitest";
import type { TileFacts } from "@/site/area";
import parts from "../../area/CityTiles.css?raw";
import own from "../site.css?raw";

const FLAT: TileFacts = {
  tileColumns: 3,
  eventSteps: [1, 5, 10, 20],
  cities: [
    { slug: "yube", name: "夕辺市", tile: { row: 2, col: 1 }, wards: [] },
    { slug: "asahigaoka", name: "朝日が丘市", tile: { label: "朝日|が丘市", row: 1, col: 2 }, wards: [] },
  ],
};
const CITIES = [
  { slug: "yube", name: "夕辺市", events: 7, total: 12 },
  { slug: "asahigaoka", name: "朝日が丘市", events: 1, total: 2 },
];

describe("the map of an area whose cities have no wards", () => {
  let render: (cities?: typeof CITIES) => string;

  beforeAll(async () => {
    vi.resetModules();
    vi.doMock("@/site/current/tiles.json", () => ({ default: FLAT }));
    const { CityTiles } = await import("./CityTiles");
    render = (cities = CITIES) => renderToStaticMarkup(<CityTiles cities={cities} />);
  });
  afterAll(() => vi.doUnmock("@/site/current/tiles.json"));

  it("links each city once and nothing else, since no page of a region above them exists", () => {
    const markup = render();
    expect([...markup.matchAll(/href="([^"]*)"/g)].map((m) => m[1])).toEqual(["/areas/asahigaoka", "/areas/yube"]);
    expect(markup).not.toContain("<h3");
    expect(markup).not.toContain("app__city-more");
  });

  it("takes the columns, the shades and the breaks in the names from the settings of the area", () => {
    const markup = render();
    expect(markup).toContain("grid-template-columns:repeat(3, minmax(0, 1fr))");
    expect(markup).toContain(">朝日<wbr/>が丘市</a>");
    expect(markup).toContain("5〜9件");
    expect([...markup.matchAll(/app__city-tile [^"]*(is-level\d)/g)].map((m) => m[1])).toEqual(["is-level1", "is-level2"]);
  });

  it("makes as many rows as the tiles need, where the shared style fixes four rows for a map without headings", () => {
    expect(parts).toMatch(/\.app__city-tiles \{[^}]*grid-template-rows: repeat\(4, minmax\(64px, auto\)\);/);
    expect(own).toMatch(/:not\(\.app__city-maps\) > \.app__city-map > \.app__city-tiles \{\s*grid-template-rows: none;\s*grid-auto-rows: minmax\(64px, auto\);\s*\}/);
    expect(own).toMatch(/:not\(\.app__city-maps\) > \.app__city-map > \.app__city-tiles\.has-total \{\s*grid-auto-rows: minmax\(84px, auto\);\s*\}/);
    expect(render()).not.toContain("app__city-maps");
  });

  it("still lists a city below the map when the settings give it no place", () => {
    expect(render([...CITIES, { slug: "cities", name: "名のない市", events: 0, total: 1 }])).toContain('<li><a href="/areas/cities">名のない市</a> 催し 0件</li>');
  });
});
