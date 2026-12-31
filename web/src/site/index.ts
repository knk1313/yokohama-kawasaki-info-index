import type { PlaceAmenityFilter } from "@/lib/search/params";
import type { PlaceKind } from "@/lib/places";
import type { SiteFacts } from "./area";
import current from "./current/site.json";

export interface SiteConfig {
  name: string;
  defaultUrl: string;
  authRealm: string;
  prefecture: string;
  schema: string;
  around: string;
  covered: string;
  regionWord: string;
  regionGroupsNote: string;
  noEventsNote: string;
  facilityKinds: string;
  facilityExamples: string;
  description: string;
  homeHeading: readonly string[];
  amenityFilters: Record<PlaceKind, readonly PlaceAmenityFilter[]>;
  feeFilter: Record<PlaceKind, boolean>;
}

const { id, name, prefecture, schema, words, filters } = current as SiteFacts;

export const SITE: SiteConfig = {
  name,
  defaultUrl: "http://localhost:3000",
  authRealm: id,
  prefecture,
  schema,
  around: words.around,
  covered: words.covered,
  regionWord: words.region,
  regionGroupsNote: words.regionGroupsNote,
  noEventsNote: words.noEventsNote,
  facilityKinds: words.facilityKinds,
  facilityExamples: words.facilityExamples,
  description: words.description,
  homeHeading: words.homeHeading,
  amenityFilters: { facility: filters.facility.amenities, spot: filters.spot.amenities },
  feeFilter: { facility: filters.facility.fee, spot: filters.spot.fee },
};
