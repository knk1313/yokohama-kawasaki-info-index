import type { ReactNode } from "react";
import { ShortcutIcon } from "@/area/ShortcutIcon";
import type { ShortcutLink } from "@/components";
import { WEEKEND_HREF, WEEKEND_KIDS_HREF } from "@/lib/home";

const ICONS: Readonly<Record<string, ReactNode>> = {
  [WEEKEND_KIDS_HREF]: <ShortcutIcon name="balloon" />,
  [WEEKEND_HREF]: <ShortcutIcon name="weekend" />,
  "/spots/map": <ShortcutIcon name="tree" />,
  "/calendar": <ShortcutIcon name="calendar" />,
  "/facilities?category=childcare": <ShortcutIcon name="childHouse" />,
  "/facilities?category=community-center": <ShortcutIcon name="community" />,
  "/facilities?category=library": <ShortcutIcon name="book" />,
  "/areas": <ShortcutIcon name="areaMap" />,
  "/events": <ShortcutIcon name="calendar" />,
};

export function withIcons(links: readonly ShortcutLink[]): ShortcutLink[] {
  return links.map((link) => ({ ...link, icon: ICONS[link.href] }));
}
