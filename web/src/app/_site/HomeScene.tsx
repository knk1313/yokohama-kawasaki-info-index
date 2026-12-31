import { HomeScene as Scene } from "@/area/HomeScene";
import type { HomeLookSlug } from "@/area/home-scenes";
import type { HomeLook } from "@/lib/home-looks";
import { BRIDGE, CABLES, SKYLINE, WHEEL, WINDOWS } from "@/site/skyline";

const SHAPES = { skyline: SKYLINE, bridge: BRIDGE, windows: WINDOWS, cables: CABLES, wheel: WHEEL };

export function HomeScene({ look }: { look: HomeLook & { slug: HomeLookSlug } }) {
  return <Scene look={look} shapes={SHAPES} />;
}
