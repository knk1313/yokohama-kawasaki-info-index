import type { PlaceAmenityFilter } from "./search/params";
import { SITE } from "@/site";

export type PlaceKind = "facility" | "spot";

export interface PlaceKindConfig {
  kind: PlaceKind;
  path: string;
  label: string;
  listHeading: string;
  listDescription: string;
  amenityFilters: readonly PlaceAmenityFilter[];
  feeFilter: boolean;
}

export const PLACE_KINDS: Record<PlaceKind, PlaceKindConfig> = {
  facility: {
    kind: "facility",
    path: "/facilities",
    label: "公共施設",
    listHeading: `${SITE.around}の公共施設を探す`,
    listDescription:
      `${SITE.covered}の図書館、市民館、地区センター、スポーツセンター、文化施設を、${SITE.regionWord}、種類、設備で探せます。出典と最終確認日時つきです。`,
    amenityFilters: SITE.amenityFilters.facility,
    feeFilter: SITE.feeFilter.facility,
  },
  spot: {
    kind: "spot",
    path: "/spots",
    label: "公園・スポット",
    listHeading: `${SITE.around}の公園とスポットを探す`,
    listDescription: `${SITE.covered}の公園と博物館を、${SITE.regionWord}、種類、遊具、駐車場で探せます。出典つきです。`,
    amenityFilters: SITE.amenityFilters.spot,
    feeFilter: SITE.feeFilter.spot,
  },
};
