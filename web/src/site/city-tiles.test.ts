import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { AREAS, areaIds, readArea, tileFacts } from "../../scripts/area.mts";
import type { TiledCity } from "./area";
import { CITY_STEPS, CITY_TILE_GROUPS, TILE_COLUMNS, tileGroups } from "./city-tiles";

const GAP = 4;
const FACTS = areaIds(AREAS).map((id) => [id, tileFacts(readArea(AREAS, id))] as const);

describe.each(FACTS)("the tiles of %s", (_, { cities, tileColumns, eventSteps }) => {
  const groups = tileGroups(cities);

  it("cover each ward, and each city without wards, exactly once, so no region falls into the list below the map", () => {
    const regions = cities.flatMap(({ slug, wards }) => (wards.length > 0 ? wards.map((ward) => ward.slug) : [slug]));
    const tiled = groups.flatMap(({ tiles }) => tiles).map(({ slug }) => slug);
    expect(tiled.toSorted()).toEqual(regions.toSorted());
    expect(new Set(tiled).size).toBe(tiled.length);
  });

  it("carry the name of the region, broken only at the marks, since a heading or nothing at all names the city above it", () => {
    const names = new Map(cities.flatMap((city) => [city, ...city.wards]).map(({ slug, name }) => [slug, name]));
    for (const { slug, label } of groups.flatMap(({ tiles }) => tiles)) expect(label.replaceAll("|", "")).toBe(names.get(slug));
  });

  it("break a long name so that each part fits its tile on a phone 320px wide, in letters of 14px", () => {
    const column = (320 - 32 - GAP * (tileColumns - 1)) / tileColumns;
    for (const { label, cols = 1 } of groups.flatMap(({ tiles }) => tiles)) {
      for (const part of label.split("|")) expect(part.length * 14, label).toBeLessThanOrEqual(column * cols + GAP * (cols - 1));
    }
  });

  it("never overlap and stay inside the columns", () => {
    for (const { tiles } of groups) {
      const cells = tiles.flatMap(({ row, col, rows = 1, cols = 1 }) =>
        Array.from({ length: rows * cols }, (_, index) => ({ row: row + Math.floor(index / cols), col: col + (index % cols) })),
      );
      expect(new Set(cells.map(({ row, col }) => `${row}-${col}`)).size).toBe(cells.length);
      expect(Math.min(...cells.flatMap(({ row, col }) => [row, col]))).toBeGreaterThanOrEqual(1);
      expect(Math.max(...cells.map(({ col }) => col))).toBeLessThanOrEqual(tileColumns);
    }
  });

  it("stand in the order they are read on the map, row by row, whatever order the settings list them in", () => {
    for (const { tiles } of groups) {
      const places = tiles.map(({ row, col }) => row * 100 + col);
      expect(places).toEqual(places.toSorted((a, b) => a - b));
    }
    const reversed = cities.map((city) => ({ ...city, wards: city.wards.toReversed() }));
    expect(tileGroups(reversed)).toEqual(groups);
  });

  it("have four shades, each starting at more events than the one before, the first at one", () => {
    expect(eventSteps).toHaveLength(4);
    expect(eventSteps[0]).toBe(1);
    expect([...new Set(eventSteps)].toSorted((a, b) => a - b)).toEqual(eventSteps);
  });
});

describe("the groups of tiles", () => {
  const tile = (row: number, col: number, label?: string) => ({ row, col, ...(label && { label }) });
  const city = (slug: string, name: string, over: Partial<TiledCity>): TiledCity => ({ slug, name, wards: [], ...over });

  it("have one map for each city that has wards, headed by that city", () => {
    const groups = tileGroups([city("asahi", "朝日市", { wards: [{ slug: "asahi-kita", name: "北区", tile: tile(1, 1) }] })]);
    expect(groups).toEqual([{ key: "asahi", city: { slug: "asahi", name: "朝日市" }, tiles: [{ slug: "asahi-kita", label: "北区", row: 1, col: 1 }] }]);
  });

  it("put all cities without wards on one map with no heading, since there is no region above them to link to", () => {
    const groups = tileGroups([city("yube", "夕辺市", { tile: tile(2, 1) }), city("asahigaoka", "朝日が丘市", { tile: tile(1, 1, "朝日|が丘市") })]);
    expect(groups).toEqual([
      { key: "cities", tiles: [{ slug: "asahigaoka", label: "朝日|が丘市", row: 1, col: 1 }, { slug: "yube", label: "夕辺市", row: 2, col: 1 }] },
    ]);
  });

  it("put that one map after the cities with wards where an area has both", () => {
    const groups = tileGroups([city("yube", "夕辺市", { tile: tile(1, 1) }), city("asahi", "朝日市", { wards: [{ slug: "asahi-kita", name: "北区", tile: tile(1, 1) }] })]);
    expect(groups.map(({ key, city }) => [key, city?.name])).toEqual([["asahi", "朝日市"], ["cities", undefined]]);
  });
});

describe("the tiles that this build shows", () => {
  const chosen = tileFacts(readArea(AREAS, process.env.AREA?.trim() || "yokohama-kawasaki"));

  it("are the ones of the chosen area", () => {
    expect([CITY_TILE_GROUPS, TILE_COLUMNS, CITY_STEPS]).toEqual([tileGroups(chosen.cities), chosen.tileColumns, chosen.eventSteps]);
  });
});

describe("the first site and the first rows of its database", () => {
  it("name the same cities and wards, so a tile always finds its region", () => {
    const seed = readFileSync(new URL("../../../areas/yokohama-kawasaki/seed.sql", import.meta.url), "utf8");
    const seeded = [...seed.matchAll(/\('([a-z0-9-]+)', '([^']+)', '14', '14\d{3}', \d+\)/g)].map(([, slug, name]) => `${slug} ${name}`);
    const { cities } = tileFacts(readArea(AREAS, "yokohama-kawasaki"));
    const named = cities.flatMap((city) => [`${city.slug} ${city.name}`, ...city.wards.map((ward) => `${ward.slug} ${city.name}${ward.name}`)]);
    expect(seeded.length).toBeGreaterThan(0);
    expect(named.toSorted()).toEqual(seeded.toSorted());
  });
});
