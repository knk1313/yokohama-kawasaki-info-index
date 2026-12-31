import type { ShortcutLink } from "@/components";
import { WEEKEND_HREF, WEEKEND_KIDS_HREF } from "./home";
import { PARK_MAP_PATH } from "./parks/parks";

export const SHORTCUT_TILES = 6;
const TILES_PER_ROW = 3;

const AREAS_LINK: ShortcutLink = { label: "地域から探す", href: "/areas" };
const EVENTS_LINK: ShortcutLink = { label: "これからのイベント", href: "/events" };

export function spareShortcuts({ events, cities }: { events: number; cities: number }): ShortcutLink[] {
  return [...(cities > 0 ? [AREAS_LINK] : []), ...(events > 0 ? [EVENTS_LINK] : [])];
}

const BY_IMPORTANCE = [
  WEEKEND_KIDS_HREF,
  WEEKEND_HREF,
  PARK_MAP_PATH,
  "/facilities?category=library",
  "/facilities?category=childcare",
  "/facilities?category=community-center",
  AREAS_LINK.href,
  EVENTS_LINK.href,
];

function importance(href: string): number {
  const rank = BY_IMPORTANCE.indexOf(href);
  return rank === -1 ? BY_IMPORTANCE.length : rank;
}

export function pickShortcuts(links: readonly ShortcutLink[]): ShortcutLink[] {
  const size = links.length >= SHORTCUT_TILES ? SHORTCUT_TILES : links.length - (links.length > TILES_PER_ROW ? links.length % TILES_PER_ROW : 0);
  const kept = [...links].sort((a, b) => importance(a.href) - importance(b.href)).slice(0, size);
  return links.filter((link) => kept.includes(link));
}
