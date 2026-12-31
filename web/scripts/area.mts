import { existsSync, mkdirSync, readFileSync, readdirSync, realpathSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import type { AreaFile, SiteFacts, TileFacts } from "../src/site/area.ts";

export const DEFAULT_AREA = "yokohama-kawasaki";
export const FALLBACK = "_default";
export const WEB = fileURLToPath(new URL("..", import.meta.url));
export const AREAS = fileURLToPath(new URL("../../areas", import.meta.url));

const COPIED: Record<string, string> = {
  "src/site/current/scene.json": "scene.json",
  "public/og.png": "images/og.png",
  "src/app/icon.svg": "images/icon.svg",
  "src/app/apple-icon.png": "images/apple-icon.png",
};

export const GENERATED = ["src/site/current/site.json", "src/site/current/tiles.json", ...Object.keys(COPIED)];

export function areaIds(areas: string): string[] {
  return readdirSync(areas)
    .filter((id) => existsSync(join(areas, id, "area.json")))
    .sort();
}

export function chosenArea(areas: string, chosen: string | undefined): string {
  const id = chosen?.trim() || DEFAULT_AREA;
  const ids = areaIds(areas);
  if (!ids.includes(id)) throw new Error(`AREA=${id} の設定がありません（ある地域: ${ids.join(", ")}）`);
  return id;
}

export function readArea(areas: string, id: string): AreaFile {
  return JSON.parse(readFileSync(join(areas, id, "area.json"), "utf8")) as AreaFile;
}

export function areaFile(areas: string, id: string, path: string): string {
  const own = join(areas, id, path);
  return existsSync(own) ? own : join(areas, FALLBACK, path);
}

export function siteFacts(id: string, { name, prefecture, schema, words, filters }: AreaFile): SiteFacts {
  return { id, name, prefecture, schema, words, filters };
}

export function tileFacts({ tileColumns, eventSteps, cities }: AreaFile): TileFacts {
  return {
    tileColumns,
    eventSteps,
    cities: cities.map(({ slug, name, tile, wards = [] }) => ({
      slug,
      name,
      ...(tile && { tile }),
      wards: wards.map((ward) => ({ slug: ward.slug, name: ward.name, tile: ward.tile })),
    })),
  };
}

export function writeArea(areas: string, web: string, id: string): string[] {
  const area = readArea(areas, id);
  const json = (facts: unknown) => Buffer.from(`${JSON.stringify(facts, null, 2)}\n`);
  const contents: Record<string, Buffer> = {
    "src/site/current/site.json": json(siteFacts(id, area)),
    "src/site/current/tiles.json": json(tileFacts(area)),
    ...Object.fromEntries(Object.entries(COPIED).map(([to, from]) => [to, readFileSync(areaFile(areas, id, from))])),
  };
  return GENERATED.filter((path) => {
    const target = join(web, path);
    if (existsSync(target) && readFileSync(target).equals(contents[path])) return false;
    mkdirSync(dirname(target), { recursive: true });
    writeFileSync(target, contents[path]);
    return true;
  });
}

if (process.argv[1] && import.meta.url === pathToFileURL(realpathSync(process.argv[1])).href) {
  try {
    writeArea(AREAS, WEB, chosenArea(AREAS, process.env.AREA));
  } catch (error) {
    console.error(error instanceof Error ? error.message : error);
    process.exitCode = 1;
  }
}
