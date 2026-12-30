import { SITE } from "../../site";

export const SITE_NAME = SITE.name;

export const INDEX_THRESHOLDS = {
  areaSummary: 10,
  areaKindList: 5,
  cityEventList: 1,
} as const;

export const OG_IMAGE = { url: "/og.png", width: 1200, height: 630, alt: SITE_NAME } as const;

export function siteUrl(): string {
  return (process.env.SITE_URL?.trim() || SITE.defaultUrl).replace(/\/+$/, "");
}

export function absoluteUrl(path: string): string {
  return `${siteUrl()}${path.startsWith("/") ? path : `/${path}`}`;
}

export function meetsThreshold(count: number, threshold: number): boolean {
  return count >= threshold;
}

export interface RegionList {
  regionType: "city" | "area";
  kind: "event" | "facility" | "spot";
  category?: string;
  count: number;
}

export function regionListIndexable({ regionType, kind, category, count }: RegionList): boolean {
  const cityEvents = regionType === "city" && kind === "event" && !category;
  return meetsThreshold(count, cityEvents ? INDEX_THRESHOLDS.cityEventList : INDEX_THRESHOLDS.areaKindList);
}
