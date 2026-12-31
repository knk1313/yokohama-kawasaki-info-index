import type { TileFacts, TilePlace, TiledCity, TiledRegion } from "./area";
import current from "./current/tiles.json";
import { SITE } from ".";

export interface CityTile extends TilePlace {
  slug: string;
  label: string;
}

export interface CityTileGroup {
  key: string;
  city?: { slug: string; name: string };
  tiles: readonly CityTile[];
}

const { cities, tileColumns, eventSteps } = current as unknown as TileFacts;

function tilesOf(regions: readonly TiledRegion[]): CityTile[] {
  return regions.map(({ slug, name, tile }) => ({ slug, label: name, ...tile })).sort((a, b) => a.row - b.row || a.col - b.col);
}

export function tileGroups(all: readonly TiledCity[]): CityTileGroup[] {
  const headed = all.filter(({ wards }) => wards.length > 0).map(({ slug, name, wards }) => ({ key: slug, city: { slug, name }, tiles: tilesOf(wards) }));
  const alone = all.flatMap(({ slug, name, tile, wards }) => (tile && wards.length === 0 ? [{ slug, name, tile }] : []));
  return [...headed, ...(alone.length > 0 ? [{ key: "cities", tiles: tilesOf(alone) }] : [])];
}

export const TILE_COLUMNS: number | undefined = tileColumns;

export const TILE_KEY: { north?: string; note?: string; noZeroNote?: string } = { note: "上が北。位置はおおよそです。", noZeroNote: SITE.noEventsNote };

export const CITY_TILE_GROUPS: readonly CityTileGroup[] = tileGroups(cities);

export const CITY_STEPS = eventSteps;
