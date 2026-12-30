import type { Region, RegionCount } from "./search/repository";

export const REGION_KINDS = [
  { segment: "events", kind: "event", label: "イベント" },
  { segment: "facilities", kind: "facility", label: "公共施設" },
  { segment: "spots", kind: "spot", label: "公園・スポット" },
] as const;

export type RegionKind = (typeof REGION_KINDS)[number];

export function regionKind(segment: string): RegionKind | null {
  return REGION_KINDS.find((k) => k.segment === segment) ?? null;
}

export function listLabel(kind: RegionKind, categoryName: string | null | undefined): string {
  if (!categoryName) return kind.label;
  return kind.kind === "event" && !categoryName.endsWith(kind.label) ? `${categoryName}の${kind.label}` : categoryName;
}

export function shortRegionName(name: string, parentName: string | null | undefined): string {
  return parentName && name.startsWith(parentName) ? name.slice(parentName.length) : name;
}

export function regionPath(slug: string, segment?: string, category?: string): string {
  return ["/areas", slug, segment, category].filter(Boolean).join("/");
}

export function scopeFor(region: Pick<Region, "slug" | "region_type">): { cities: string[]; areas: string[] } {
  return region.region_type === "city" ? { cities: [region.slug], areas: [] } : { cities: [], areas: [region.slug] };
}

export interface KindSummary {
  kind: RegionKind;
  total: number;
  categories: { slug: string; name: string; count: number }[];
}

export function summarize(counts: readonly RegionCount[]): KindSummary[] {
  return REGION_KINDS.map((kind) => {
    const rows = counts.filter((c) => c.kind === kind.kind);
    return {
      kind,
      total: rows.reduce((sum, c) => sum + Number(c.count), 0),
      categories: rows
        .filter((c): c is RegionCount & { category_slug: string; category_name: string } =>
          Boolean(c.category_slug && c.category_name),
        )
        .map((c) => ({ slug: c.category_slug, name: c.category_name, count: Number(c.count) })),
    };
  });
}

export async function withRecords<T extends { slug: string }>(
  regions: readonly T[],
  loadCounts: (slug: string) => Promise<RegionCount[]>,
  chosen: readonly string[] = [],
): Promise<(T & { total: number; events: number })[]> {
  const summaries = await Promise.all(regions.map(async (r) => summarize(await loadCounts(r.slug))));
  const events = (kinds: readonly KindSummary[]) => regionTotal(kinds.filter((s) => s.kind.kind === "event"));
  return regions.map((r, index) => ({ ...r, total: regionTotal(summaries[index]), events: events(summaries[index]) })).filter((r) => r.total > 0 || chosen.includes(r.slug));
}

export function regionTotal(summaries: readonly KindSummary[]): number {
  return summaries.reduce((sum, s) => sum + s.total, 0);
}

export function placeWords(summaries: readonly KindSummary[]): string[] {
  const of = (kind: RegionKind["kind"]) => summaries.filter((s) => s.kind.kind === kind);
  const parks = of("spot").flatMap((s) => s.categories).reduce((sum, c) => sum + (c.slug === "park" ? c.count : 0), 0);
  return [
    ...(regionTotal(of("facility")) > 0 ? ["公共施設"] : []),
    ...(parks > 0 ? ["公園"] : []),
    ...(regionTotal(of("spot")) > parks ? ["スポット"] : []),
  ];
}

export function hasEvents(summaries: readonly KindSummary[]): boolean {
  return summaries.some(({ kind, total }) => kind.kind === "event" && total > 0);
}

export function regionTopics(summaries: readonly KindSummary[]): string {
  const words = placeWords(summaries);
  const events = hasEvents(summaries) ? ["イベント"] : [];
  return [...events, ...words.filter((word) => word !== "スポット" || !words.includes("公園"))].join("・") || "情報";
}

export function shownKinds<T extends { summary: KindSummary }>(sections: readonly T[]): T[] {
  return sections.filter(({ summary }) => summary.total > 0 || summary.kind.kind === "event");
}
