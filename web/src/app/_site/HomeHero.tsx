import { cacheLife } from "next/cache";
import type { ReactNode } from "react";
import { LookTitle } from "@/area/Look";
import { homeLook } from "@/lib/home-looks";
import { HomeScene } from "./HomeScene";

const LOOK_CACHE_LIFE = { stale: 300, revalidate: 1800, expire: 3600 };

export async function HomeHero({ children }: { children: ReactNode }) {
  "use cache";
  cacheLife(LOOK_CACHE_LIFE);
  return <HomeHeroContent now={new Date()}>{children}</HomeHeroContent>;
}

export function HomeHeroContent({ now, children }: { now: Date; children: ReactNode }) {
  const look = homeLook(now);
  return (
    <LookTitle look={look} scene={<HomeScene look={look} />}>
      {children}
    </LookTitle>
  );
}
