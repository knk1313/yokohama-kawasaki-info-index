import { amenityLabel } from "@/components/amenities";
import { shortRegionName } from "../regions";
import type { RawParams } from "../search/params";
import type { CityOption } from "../search/repository";
import { readPoint, type Point } from "./point";

export const PARK_MAP_PATH = "/spots/map";
export const PARK_MAP_LABEL = "公園の一覧";

export const PARK_FEATURES = ["playground", "sandbox", "parking", "free"] as const;
export type ParkFeature = (typeof PARK_FEATURES)[number];

const unknownName = (feature: ParkFeature) => (feature === "free" ? "料金" : amenityLabel(feature, "yes"));

export function unknownFeatureNote(features: readonly ParkFeature[]): string | null {
  const labels = PARK_FEATURES.filter((feature) => features.includes(feature)).map((feature) => `「${unknownName(feature)}」`);
  return labels.length > 0 ? `${labels.join("")}の情報がない公園は、結果に含めていません。` : null;
}

export interface City {
  slug: string;
  name: string;
}

export interface ParkRow {
  address: string | null;
  location: unknown;
  is_free: boolean | null;
  place_amenities: { amenity: string; value: string }[];
  entities: { public_id: string; name: string; matched: string | null; cities: (City & { sort_order: number }) | null };
}

export interface Park {
  id: string;
  name: string;
  city: City | null;
  address: string | null;
  point: Point | null;
  approximate: boolean;
  features: ParkFeature[];
}

export type PlacedPark = Park & { point: Point };

export const isPlaced = (park: Park): park is PlacedPark => park.point !== null;

function toPark({ address, location, is_free, place_amenities, entities }: ParkRow): Park {
  const point = readPoint(location);
  const known = new Set(place_amenities.filter(({ value }) => value === "yes").map(({ amenity }) => amenity));
  return {
    id: entities.public_id,
    name: entities.name,
    city: entities.cities && { slug: entities.cities.slug, name: entities.cities.name },
    address,
    point,
    approximate: point !== null && entities.matched === "address",
    features: PARK_FEATURES.filter((feature) => (feature === "free" ? is_free === true : known.has(feature))),
  };
}

export function toParks(rows: readonly ParkRow[]): Park[] {
  const order = (row: ParkRow) => row.entities.cities?.sort_order ?? Infinity;
  return [...rows]
    .sort((a, b) => (order(a) === order(b) ? a.entities.name.localeCompare(b.entities.name, "ja") : order(a) - order(b)))
    .map(toPark);
}

export function filterParks(parks: readonly Park[], features: readonly ParkFeature[]): Park[] {
  return parks.filter((park) => features.every((feature) => park.features.includes(feature)));
}

export interface CityParks extends City {
  count: number;
  wards: (City & { count: number })[];
}

export function parksByWard(counts: ReadonlyMap<string, number>, cities: readonly CityOption[]): CityParks[] {
  const countOf = (slug: string) => counts.get(slug) ?? 0;
  return cities
    .filter(({ parent }) => !parent)
    .map((city) => {
      const inside = cities.filter(({ parent }) => parent?.slug === city.slug);
      const wardUnknown = countOf(city.slug) - inside.reduce((sum, { slug }) => sum + countOf(slug), 0);
      const wards = [
        { slug: city.slug, name: city.name, count: wardUnknown },
        ...inside.map(({ slug, name }) => ({ slug, name: shortRegionName(name, city.name), count: countOf(slug) })),
      ].filter(({ count }) => count > 0);
      return { slug: city.slug, name: city.name, count: countOf(city.slug), wards };
    })
    .filter(({ count }) => count > 0);
}

export function parkMapHref(city?: string): string {
  return city ? `${PARK_MAP_PATH}?city=${encodeURIComponent(city)}` : PARK_MAP_PATH;
}

export function chosenWard(offered: readonly CityParks[], cities: readonly CityOption[], { city }: RawParams): (City & { count: number }) | null {
  const slug = [city].flat()[0];
  const ward = offered.flatMap(({ wards }) => wards).find((one) => one.slug === slug);
  return ward ? { ...ward, name: cities.find((one) => one.slug === slug)?.name ?? ward.name } : null;
}
