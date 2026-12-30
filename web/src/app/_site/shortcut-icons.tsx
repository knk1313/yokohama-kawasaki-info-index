import type { ReactNode } from "react";
import { AreaMapIcon, BalloonIcon, BookIcon, CalendarIcon, ChildHouseIcon, MapPinIcon, TreeIcon, WeekendIcon, type ShortcutLink } from "@/components";
import { WEEKEND_HREF, WEEKEND_KIDS_HREF } from "@/lib/home";

const ICONS: Readonly<Record<string, ReactNode>> = {
  [WEEKEND_KIDS_HREF]: <BalloonIcon size={24} />,
  [WEEKEND_HREF]: <WeekendIcon size={24} />,
  "/spots?category=park": <TreeIcon size={24} />,
  "/spots/map": <MapPinIcon size={24} />,
  "/calendar": <CalendarIcon size={24} />,
  "/facilities?category=childcare": <ChildHouseIcon size={24} />,
  "/facilities?category=library": <BookIcon size={24} />,
  "/areas": <AreaMapIcon size={24} />,
  "/events": <CalendarIcon size={24} />,
};

export function withIcons(links: readonly ShortcutLink[]): ShortcutLink[] {
  return links.map((link) => ({ ...link, icon: ICONS[link.href] }));
}
