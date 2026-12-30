import { cacheLife } from "next/cache";
import type { ReactNode } from "react";
import { homeLook, type HomeLook } from "@/lib/home-looks";
import { HomeScene } from "./HomeScene";
import "./HomeHero.css";

const LOOK_CACHE_LIFE = { stale: 300, revalidate: 1800, expire: 3600 };

const colors = ({ sky, ink }: HomeLook) => ({ backgroundColor: sky, color: ink });

export async function HomeHero({ children }: { children: ReactNode }) {
  "use cache";
  cacheLife(LOOK_CACHE_LIFE);
  return <HomeHeroContent now={new Date()}>{children}</HomeHeroContent>;
}

export function HomeHeroContent({ now, children }: { now: Date; children: ReactNode }) {
  const look = homeLook(now);
  return (
    <div className="app__look app__look--title" style={colors(look)}>
      {children}
      <HomeScene look={look} />
    </div>
  );
}
