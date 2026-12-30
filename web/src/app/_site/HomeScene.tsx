import type { HomeLook } from "@/lib/home-looks";
import { BRIDGE, CABLES, SKYLINE, WHEEL, WINDOWS } from "@/site/skyline";
import { HOME_ART, type HomeArt } from "./home-scenes";

export const SCENE = { width: 1032, height: 240, frontTop: 120, wideLeft: 770 };

const SEA = "M0 204h1032v36H0z";

export function HomeScene({ look }: { look: HomeLook & { slug: keyof typeof HOME_ART } }) {
  const { width, height, frontTop, wideLeft } = SCENE;
  const { sky, behind, front, wide }: HomeArt = HOME_ART[look.slug];
  const low = { x: 0, y: frontTop, width, height: height - frontTop, viewBox: `0 ${frontTop} ${width} ${height - frontTop}` };
  return (
    <svg className="app__look-scene" viewBox={`0 0 ${width} ${height}`} preserveAspectRatio="xMidYMax slice" aria-hidden="true" focusable="false">
      {sky}
      {behind && <svg {...low}>{behind}</svg>}
      <path d={SEA} fill={look.ridge} />
      <path d={`${SKYLINE}${BRIDGE}`} fill={look.mountain} />
      <path d={WINDOWS} fill={look.ridge} />
      <path d={CABLES} fill="none" stroke={look.mountain} strokeWidth="2" />
      <path d={WHEEL} fill="none" stroke={look.mountain} strokeWidth="2.5" />
      <svg {...low}>{front}</svg>
      {wide && (
        <svg className="app__look-wide" x={wideLeft} y={0} width={width - wideLeft} height={height} viewBox={`${wideLeft} 0 ${width - wideLeft} ${height}`}>
          {wide}
        </svg>
      )}
    </svg>
  );
}
