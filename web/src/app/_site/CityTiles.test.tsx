import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { SITE } from "@/site";
import home from "../(site)/page.tsx?raw";
import { CityTiles } from "./CityTiles";
import css from "../../area/CityTiles.css?raw";
import regionPages from "./RegionPages.tsx?raw";

const city = (slug: string, name: string, events: number, total = events) => ({ slug, name, events, total });
const CITIES = [city("yokohama", "横浜市", 41, 89), city("yokohama-tsuzuki", "横浜市都筑区", 38, 76), city("yokohama-naka", "横浜市中区", 3, 9), city("kawasaki-nakahara", "川崎市中原区", 0, 4)];
const render = (cities = CITIES, withTotal = false) => renderToStaticMarkup(<CityTiles cities={cities} withTotal={withTotal} />);
const tiles = (markup: string) => [...markup.matchAll(/<li class="app__city-tile[^>]*>.*?<\/li>/g)].map((m) => m[0]);

describe("CityTiles", () => {
  it("links each tile to the page of its ward by the name of the ward alone, since the heading above already names the city, and writes the number of coming events beside the link", () => {
    const [tsuzuki] = tiles(render());
    expect(tsuzuki).toContain('<a class="app__city-link" href="/areas/yokohama-tsuzuki">都筑区</a>');
    expect(tsuzuki).toContain("催し 38件");
    expect(tsuzuki.replace(/<a.*?<\/a>/, "")).not.toContain("都筑区");
  });

  it("puts the wards of each city under a heading that links to the page of the whole city, and gives the city itself no tile", () => {
    const markup = render();
    expect([...markup.matchAll(/<h3[^>]*><a href="([^"]*)">([^<]*)<\/a><\/h3>/g)].map((m) => [m[1], m[2]])).toEqual([["/areas/yokohama", "横浜市"], ["/areas/kawasaki", "川崎市"]]);
    expect(markup.match(/href="\/areas\/yokohama"/g)).toHaveLength(1);
    expect(markup).not.toContain("app__city-more");
  });

  it("leaves out a city whose wards have no record yet", () => {
    expect(render(CITIES.slice(0, 3))).not.toContain("川崎市");
  });

  it("breaks a name of four letters or more only where the site says, so 保土ケ谷区 stays readable in a narrow tile", () => {
    expect(render([city("yokohama-hodogaya", "横浜市保土ケ谷区", 1)])).toContain(">保土<wbr/>ケ谷区</a>");
    expect(css).toMatch(/\.app__city-link \{[^}]*word-break: keep-all;/);
  });

  it("adds the number of all records only where asked, so the list of regions keeps its totals and the home page stays short", () => {
    expect(render()).not.toContain("全体");
    expect(tiles(render(CITIES, true))[0]).toContain("全体 76件");
  });

  it("orders the tiles by place on the map, whatever the order it is given", () => {
    const names = (markup: string) => [...markup.matchAll(/class="app__city-link" href="\/areas\/([\w-]+)"/g)].map((m) => m[1]);
    expect(names(render([...CITIES].reverse()))).toEqual(["yokohama-tsuzuki", "yokohama-naka", "kawasaki-nakahara"]);
  });

  it("leaves the cell of a ward without records empty, neither named nor linked, since such a ward is not offered anywhere on the site", () => {
    const markup = render();
    expect(tiles(markup)).toHaveLength(3);
    expect(markup).not.toContain("保土");
  });

  it("still links a city that was added to the database but has no place on the map yet, in a list below it, rather than guessing where it lies", () => {
    const markup = render([...CITIES, city("zushi", "逗子市", 2, 5)], true);
    expect(tiles(markup)).toHaveLength(3);
    expect(markup).toContain('<ul class="app__links app__city-more"><li><a href="/areas/zushi">逗子市</a> 催し 2件 全体 5件</li></ul>');
    expect(render()).not.toContain("app__city-more");
  });

  it("shows no empty map and no legend when there is no city at all, or none with a place", () => {
    expect(render([])).toBe("");
    const markup = render([city("zushi", "逗子市", 2)]);
    expect(markup).not.toContain("app__city-map");
    expect(markup).toContain("逗子市");
  });

  it("says beside the legend that north is up and the places are rough, since the tiles are no real map, and why a ward has 0件 only when one does", () => {
    expect(render()).toContain(`<p class="app__city-note">上が北。位置はおおよそです。${SITE.noEventsNote}</p>`);
    expect(render([CITIES[1]])).toContain('<p class="app__city-note">上が北。位置はおおよそです。</p>');
  });

  it("explains the shades with a short legend, and lists 0件 only when a tile has that shade", () => {
    const legend = (markup: string) => markup.match(/<div class="app__city-legend">(.*?)<p /)?.[1].replace(/<[^>]*>/g, "|").split("|").filter(Boolean);
    expect(legend(render())).toEqual(["これからの催し", "0件", "1〜9件", "10〜19件", "20〜49件", "50件以上"]);
    expect(legend(render([CITIES[1]]))).toEqual(["これからの催し", "1〜9件", "10〜19件", "20〜49件", "50件以上"]);
  });

  it("tells the tiles apart by their filled shade alone, without a border, and gives a ward with no coming event the palest one, which the legend then names", () => {
    expect(css).not.toContain("border: 1px");
    expect(tiles(render()).map((tile) => tile.match(/is-level\d/)?.[0])).toEqual(["is-level3", "is-level1", "is-level0"]);
  });

  it("makes the whole tile the target of its link and draws the focus ring around the tile, at least 60px tall", () => {
    expect(css).toMatch(/\.app__city-link::after \{[^}]*inset: 0;/);
    expect(css).toMatch(/\.app__city-link:focus-visible::after \{[^}]*outline: 2px solid var\(--color-focus\);/);
    expect(css).toContain("grid-auto-rows: minmax(60px, auto);");
  });

  it("is plain HTML and CSS, without a client component", () => {
    expect(regionPages).not.toContain('"use client"');
    expect(render()).not.toContain("<script");
  });
});

describe("where the tile map stands", () => {
  it("takes its numbers from the counts already read to leave out empty cities, so no page asks the database for more", () => {
    expect(home.match(/regionCounts/g)).toHaveLength(2);
    expect(home).toContain("withRecords(all, regionCounts)");
    expect(regionPages).toContain("<CityTiles cities={cities} withTotal />");
  });
});
