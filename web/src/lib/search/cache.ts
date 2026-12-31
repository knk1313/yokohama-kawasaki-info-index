import { addDays, resolveDatePreset, tokyoToday } from "./dates";
import type { EventQuery } from "./params";

export const PUBLIC_DATA_TAG = "public-data";

export const PUBLIC_CACHE_LIFE = { stale: 60, revalidate: 300, expire: 3600 };

const SHORTEST_KEPT_SECONDS = 300;

export function untilTomorrow(now: Date): typeof PUBLIC_CACHE_LIFE {
  const midnight = Date.parse(`${addDays(tokyoToday(now), 1)}T00:00:00+09:00`);
  const expire = Math.max(SHORTEST_KEPT_SECONDS, Math.floor((midnight - now.getTime()) / 1000));
  return { stale: PUBLIC_CACHE_LIFE.stale, revalidate: expire - 1, expire };
}

export interface EventSearchArgs {
  day: string;
  params: {
    p_q: string | null;
    p_cities: string[];
    p_areas: string[];
    p_place: string | null;
    p_categories: string[];
    p_from: string | null;
    p_to: string | null;
    p_known_days: boolean;
    p_free: boolean | null;
    p_sort: string;
    p_limit: number;
    p_offset: number;
  };
}

export function eventSearchArgs(query: EventQuery, now: Date, limit: number): EventSearchArgs {
  const range = query.date ? resolveDatePreset(query.date, now) : null;
  return {
    day: tokyoToday(now),
    params: {
      p_q: query.q,
      p_cities: query.cities,
      p_areas: query.areas ?? [],
      p_place: query.place ?? null,
      p_categories: query.categories,
      p_from: range?.from ?? null,
      p_to: range?.to ?? null,
      p_known_days: query.date === "today" || query.date === "weekend",
      p_free: query.fee === null ? null : query.fee === "free",
      p_sort: query.sort,
      p_limit: limit,
      p_offset: (query.page - 1) * limit,
    },
  };
}

export const UNUSED_ID = "0000000000";

export const BUILT_AHEAD = 100;

export function staticIds(rows: readonly { public_id: string; kind: string }[], kind: string): { id: string }[] {
  const ids = rows.filter((row) => row.kind === kind).slice(0, BUILT_AHEAD).map((row) => ({ id: row.public_id }));
  return ids.length ? ids : [{ id: UNUSED_ID }];
}
