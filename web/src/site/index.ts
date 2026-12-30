import type { PlaceAmenityFilter } from "@/lib/search/params";
import type { PlaceKind } from "@/lib/places";

export interface SiteConfig {
  name: string;
  defaultUrl: string;
  authRealm: string;
  prefecture: string;
  around: string;
  covered: string;
  regionWord: string;
  regionGroupsNote: string;
  noEventsNote: string;
  description: string;
  homeHeading: readonly string[];
  amenityFilters: Record<PlaceKind, readonly PlaceAmenityFilter[]>;
  feeFilter: Record<PlaceKind, boolean>;
}

export const SITE: SiteConfig = {
  name: "横浜・川崎について",
  defaultUrl: "http://localhost:3000",
  authRealm: "yokohama-kawasaki",
  prefecture: "神奈川県",
  around: "横浜・川崎",
  covered: "横浜市と川崎市",
  regionWord: "区",
  regionGroupsNote: "横浜市の18区と川崎市の7区ごとに、イベント、公共施設、公園をまとめています。",
  noEventsNote: "0件の区の催しは、まだ集めていません。",
  description: "横浜市と川崎市のイベント、図書館や地区センター、市民館などの公共施設、公園を、区ごとに、出典と最終確認日時つきで探せます。",
  homeHeading: ["横浜・川崎の", "イベント・", "公共施設・", "公園を探す"],
  amenityFilters: { facility: ["parking", "food_allowed"], spot: ["playground", "sandbox", "parking"] },
  feeFilter: { facility: false, spot: false },
};
