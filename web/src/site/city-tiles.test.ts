import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { CITY_TILE_GROUPS, TILE_COLUMNS } from "./city-tiles";

const seed = readFileSync(new URL("../../../supabase/seed.sql", import.meta.url), "utf8");
const seeded = [...seed.matchAll(/\('([a-z0-9-]+)', '([^']+)', '14', '14\d{3}', \d+\)/g)].map(([, slug, name]) => ({ slug, name }));

describe("the tiles of the two cities", () => {
  it("cover each city and each of its wards in the seed exactly once, so no ward falls into the list below the map", () => {
    const tiled = CITY_TILE_GROUPS.flatMap((group) => [group, ...group.tiles]).map(({ slug }) => slug);
    expect(tiled.toSorted()).toEqual(seeded.map(({ slug }) => slug).toSorted());
    expect(new Set(tiled).size).toBe(tiled.length);
  });

  it("carry the ward name of the seed without the city name, since the heading already names the city", () => {
    for (const { name: city, tiles } of CITY_TILE_GROUPS) {
      for (const { slug, label } of tiles) {
        expect(`${city}${label.replace("|", "")}`).toBe(seeded.find((ward) => ward.slug === slug)?.name);
      }
    }
  });

  it("never overlap and stay inside the columns", () => {
    for (const { tiles } of CITY_TILE_GROUPS) {
      const cells = tiles.flatMap(({ row, col, rows = 1, cols = 1 }) =>
        Array.from({ length: rows * cols }, (_, index) => ({ row: row + Math.floor(index / cols), col: col + (index % cols) })),
      );
      expect(new Set(cells.map(({ row, col }) => `${row}-${col}`)).size).toBe(cells.length);
      expect(Math.max(...cells.map(({ col }) => col))).toBeLessThanOrEqual(TILE_COLUMNS);
    }
  });
});
