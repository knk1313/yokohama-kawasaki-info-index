import { execFileSync, spawnSync } from "node:child_process";
import { cpSync, existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, statSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { scripts } from "../package.json";
import { AREAS, GENERATED, areaIds, chosenArea, readArea, siteFacts, tileFacts, writeArea } from "./area.mts";

const WEB = fileURLToPath(new URL("..", import.meta.url));
const SCRIPT = fileURLToPath(new URL("area.mts", import.meta.url));
const run = (area: string) => spawnSync(process.execPath, [SCRIPT], { env: { ...process.env, AREA: area }, encoding: "utf8" });

let root: string;
let areas: string;
let web: string;

beforeEach(() => {
  root = mkdtempSync(join(tmpdir(), "area-"));
  areas = join(root, "areas");
  web = join(root, "web");
  for (const id of ["_default", "yokohama-kawasaki"]) cpSync(join(AREAS, id), join(areas, id), { recursive: true });
  mkdirSync(web);
});
afterEach(() => rmSync(root, { recursive: true, force: true }));

const written = (path: string) => readFileSync(join(web, path), "utf8");
const json = (path: string) => JSON.parse(written(path));

function addFlatArea(id: string) {
  const area = {
    ...readArea(AREAS, "yokohama-kawasaki"),
    name: "ひので地方について",
    url: "https://hinode.example",
    words: { around: "ひので地方", shareImage: ["ひので地方の"] },
    cities: [{ slug: "asahi", name: "朝日市", code: "99001", tile: { row: 1, col: 1 } }],
  };
  mkdirSync(join(areas, id));
  writeFileSync(join(areas, id, "area.json"), JSON.stringify(area));
}

describe("choosing the area", () => {
  it.each([undefined, "", "  "])("takes yokohama-kawasaki when AREA is %j, so the site that was here first builds without any setting", (value) => {
    expect(chosenArea(areas, value)).toBe("yokohama-kawasaki");
  });

  it("takes the area that AREA names", () => {
    addFlatArea("hinode");
    expect(chosenArea(areas, "hinode")).toBe("hinode");
    expect(areaIds(areas)).toEqual(["hinode", "yokohama-kawasaki"]);
  });

  it("stops at an area that does not exist and lists the ones that do, instead of building the default site under another address", () => {
    addFlatArea("hinode");
    expect(() => chosenArea(areas, "atlantis")).toThrow("AREA=atlantis の設定がありません（ある地域: hinode, yokohama-kawasaki）");
    expect(() => chosenArea(areas, "../areas/hinode")).toThrow("の設定がありません");
  });

  it("does not count the folder of fallbacks as an area, since it has no area.json", () => {
    expect(areaIds(areas)).not.toContain("_default");
    expect(() => chosenArea(areas, "_default")).toThrow("の設定がありません");
  });

  it("ends the command with that one line and a failure, without a stack trace and before writing anything", () => {
    const { status, stderr } = run("atlantis");
    expect(status).toBe(1);
    expect(stderr.trim()).toBe(`AREA=atlantis の設定がありません（ある地域: ${areaIds(AREAS).join(", ")}）`);
  });
});

describe("what goes into the web folder", () => {
  it("is only the facts that the pages show, so the address, the codes and the bounds that the pipeline needs stay out of the site", () => {
    writeArea(areas, web, "yokohama-kawasaki");
    const area = readArea(areas, "yokohama-kawasaki");
    expect(json("src/site/current/site.json")).toEqual({ id: "yokohama-kawasaki", name: area.name, prefecture: area.prefecture, schema: area.schema, words: area.words, filters: area.filters });
    const tiles = json("src/site/current/tiles.json");
    expect(Object.keys(tiles)).toEqual(["tileColumns", "eventSteps", "cities"]);
    for (const city of tiles.cities) {
      expect(Object.keys(city)).toEqual(["slug", "name", "wards"]);
      for (const ward of city.wards) expect(Object.keys(ward)).toEqual(["slug", "name", "tile"]);
    }
  });

  it("gives a city without wards its own tile and an empty list of wards, so the pages read every area in one shape", () => {
    addFlatArea("hinode");
    writeArea(areas, web, "hinode");
    expect(json("src/site/current/tiles.json").cities).toEqual([{ slug: "asahi", name: "朝日市", tile: { row: 1, col: 1 }, wards: [] }]);
  });

  it("is exactly the listed files, each copied from the area's own folder when it has one", () => {
    writeArea(areas, web, "yokohama-kawasaki");
    for (const path of GENERATED) expect(existsSync(join(web, path)), path).toBe(true);
    const own = join(areas, "yokohama-kawasaki");
    expect(json("src/site/current/scene.json")).toEqual(JSON.parse(readFileSync(join(own, "scene.json"), "utf8")));
    expect(readFileSync(join(web, "public/og.png")).equals(readFileSync(join(own, "images/og.png")))).toBe(true);
    expect(readFileSync(join(web, "src/app/icon.svg")).equals(readFileSync(join(own, "images/icon.svg")))).toBe(true);
    expect(readFileSync(join(web, "src/app/apple-icon.png")).equals(readFileSync(join(own, "images/apple-icon.png")))).toBe(true);
  });

  it("falls back to the drawing and the images of _default, file by file, so a new area starts from area.json alone", () => {
    addFlatArea("hinode");
    mkdirSync(join(areas, "hinode/images"));
    writeFileSync(join(areas, "hinode/images/icon.svg"), "<svg/>");
    writeArea(areas, web, "hinode");
    expect(written("src/app/icon.svg")).toBe("<svg/>");
    expect(json("src/site/current/scene.json")).toEqual(JSON.parse(readFileSync(join(areas, "_default/scene.json"), "utf8")));
    for (const [to, from] of [["public/og.png", "og.png"], ["src/app/apple-icon.png", "apple-icon.png"]]) {
      expect(readFileSync(join(web, to)).equals(readFileSync(join(areas, "_default/images", from))), to).toBe(true);
    }
  });

  it("leaves nothing of the area that was built before, in the words, the tiles, the drawing or the images", () => {
    addFlatArea("hinode");
    writeArea(areas, web, "yokohama-kawasaki");
    const before = new Map(GENERATED.map((path) => [path, readFileSync(join(web, path))]));
    writeArea(areas, web, "hinode");
    for (const path of GENERATED) {
      const after = readFileSync(join(web, path));
      expect(after.equals(before.get(path)!), path).toBe(false);
      expect(after.toString("utf8"), path).not.toMatch(/横浜|川崎|yokohama|kawasaki/);
    }
  });

  it("is not written again when nothing changed, so a running dev server does not rebuild", () => {
    expect(writeArea(areas, web, "yokohama-kawasaki")).toEqual(GENERATED);
    const times = GENERATED.map((path) => statSync(join(web, path)).mtimeMs);
    expect(writeArea(areas, web, "yokohama-kawasaki")).toEqual([]);
    expect(GENERATED.map((path) => statSync(join(web, path)).mtimeMs)).toEqual(times);
  });
});

describe("the facts of an area as the pages and their tests read them", () => {
  it("are the same objects that the script writes, so a test of every area checks what its build would hold", () => {
    writeArea(areas, web, "yokohama-kawasaki");
    const area = readArea(areas, "yokohama-kawasaki");
    expect(json("src/site/current/site.json")).toEqual(siteFacts("yokohama-kawasaki", area));
    expect(json("src/site/current/tiles.json")).toEqual(tileFacts(area));
  });
});

describe("the generated files in the repository", () => {
  it("are ignored by git and not tracked, so a build of one area never shows up as a change of another", () => {
    const git = (...args: string[]) => execFileSync("git", args, { cwd: WEB, encoding: "utf8" }).split("\n").filter(Boolean);
    expect(git("check-ignore", ...GENERATED)).toEqual(GENERATED);
    expect(git("ls-files", ...GENERATED)).toEqual([]);
  });

  it("are written before every command that reads them, and before no other", () => {
    const { area, fonts, start, ...rest } = scripts as Record<string, string>;
    expect([area, fonts, start]).toEqual(["node scripts/area.mts", "node scripts/build-fonts.mts", "next start"]);
    const commands = Object.keys(rest).filter((name) => !name.startsWith("pre"));
    expect(commands.toSorted()).toEqual(["build", "build:compile", "dev", "lint", "test", "typecheck"]);
    for (const name of commands) expect(rest[`pre${name}`], name).toMatch(/^npm run area(?: && npm run fonts)?$/);
    for (const name of ["build", "dev"]) expect(rest[`pre${name}`]).toContain("npm run fonts");
  });
});
