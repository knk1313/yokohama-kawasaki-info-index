import type { PlaceKind } from "@/lib/places";
import type { PlaceAmenityFilter } from "@/lib/search/params";

export interface AreaWords {
  around: string;
  covered: string;
  region: string;
  homeHeading: readonly string[];
  description: string;
  regionGroupsNote: string;
  noEventsNote: string;
  facilityKinds: string;
  facilityExamples: string;
  shareImage: readonly string[];
}

export interface SiteFacts {
  id: string;
  name: string;
  prefecture: string;
  schema: string;
  words: AreaWords;
  filters: Record<PlaceKind, { amenities: readonly PlaceAmenityFilter[]; fee: boolean }>;
}

export interface TilePlace {
  label?: string;
  row: number;
  col: number;
  rows?: number;
  cols?: number;
}

export interface TiledRegion {
  slug: string;
  name: string;
  tile: TilePlace;
}

export interface TiledCity {
  slug: string;
  name: string;
  tile?: TilePlace;
  wards: readonly TiledRegion[];
}

export interface TileFacts {
  tileColumns: number;
  eventSteps: readonly [number, number, number, number];
  cities: readonly TiledCity[];
}

export type AreaFile = Omit<SiteFacts, "id"> &
  Omit<TileFacts, "cities"> & {
    cities: readonly (Omit<TiledCity, "wards"> & { wards?: readonly TiledRegion[] })[];
  };
