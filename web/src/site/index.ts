import type { SiteFacts } from "./area";
import type { SiteConfig } from "./config";
import current from "./current/site.json";

const { id, name, prefecture, schema, words, filters } = current as SiteFacts;

export const SITE: SiteConfig = {
  name,
  ownUrl: null,
  defaultUrl: "http://localhost:3000",
  authRealm: id,
  prefecture,
  schema,
  around: words.around,
  covered: words.covered,
  calendarCovered: words.covered,
  calendarLongHeading: "期間で載せているイベント",
  regionWord: words.region,
  regionGroupsNote: words.regionGroupsNote,
  noEventsNote: words.noEventsNote,
  facilityKinds: words.facilityKinds,
  facilityExamples: words.facilityExamples,
  mapPages: "公共施設、公園・スポット、公園の一覧",
  mapThings: "公園、施設",
  description: words.description,
  homeHeading: words.homeHeading,
  amenityFilters: { facility: filters.facility.amenities, spot: filters.spot.amenities },
  feeFilter: { facility: filters.facility.fee, spot: filters.spot.fee },
};
