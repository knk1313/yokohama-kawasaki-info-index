import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { afterAll, beforeAll, describe, expect, it, vi } from "vitest";
import { AREAS, areaFile, areaIds, readArea, siteFacts } from "../../scripts/area.mts";
import { shortRegionName } from "@/lib/regions";
import { llmsText } from "@/lib/seo/llms";
import { eventFilterGroups } from "@/app/_site/filters";
import { SCENE } from "@/area/LookScene";
import { SITE } from "@/site";
import { MENU, NOT_FOUND_LINKS } from "@/site/menu";
import { KINDS } from "@/site/sections";

const sources = import.meta.glob<string>(["../**/*.{ts,tsx}", "!./site.test.ts", "!../area/names.test.ts"], {
  query: "?raw",
  import: "default",
  eager: true,
});

const OLD_CITY = /つくば|筑波|茨城|土浦|守谷|牛久|取手|龍ケ崎|阿見|常総|下妻|市町村|tsukuba|ibaraki/i;
const AREA_FILES = areaIds(AREAS).map((id) => [id, readArea(AREAS, id)] as const);

const width = (text: string) => [...text].reduce((sum, char) => sum + (/[ -~]/.test(char) ? 0.5 : 1), 0);
const pngSize = (path: string) => {
  const bytes = readFileSync(path);
  return [bytes.readUInt32BE(16), bytes.readUInt32BE(20)];
};

async function pagesOf(id: string, area: (typeof AREA_FILES)[number][1]) {
  vi.resetModules();
  vi.doMock("@/site/current/site.json", () => ({ default: siteFacts(id, area) }));
  const [{ PLACE_KINDS }, { listLanding }, { parkMapMetadata }, { llmsText }, { SITE }] = await Promise.all([
    import("@/lib/places"),
    import("@/lib/seo/metadata"),
    import("@/app/_site/ParkMapPage"),
    import("@/lib/seo/llms"),
    import("@/site"),
  ]);
  const longestWeekend = { from: "2026-10-31", to: "2026-11-01" };
  const landings = [
    listLanding({ date: "weekend", category: "kids" }, { subject: "イベント", categories: [{ slug: "kids", name: "子供向け" }], weekend: longestWeekend })!,
    listLanding({ date: "weekend" }, { subject: "イベント", categories: [], weekend: longestWeekend })!,
    listLanding({ category: "community-center" }, { subject: null, categories: [{ slug: "community-center", name: "公民館・交流センター" }], weekend: null })!,
  ];
  const parkMap = parkMapMetadata(9999, null);
  const suffix = ` | ${area.name}`;
  return {
    site: SITE,
    headings: [SITE.homeHeading.join(""), PLACE_KINDS.facility.listHeading, PLACE_KINDS.spot.listHeading, ...landings.map(({ title }) => title), String(parkMap.title).replace(suffix, "")],
    descriptions: [SITE.description, SITE.regionGroupsNote, PLACE_KINDS.facility.listDescription, PLACE_KINDS.spot.listDescription, ...landings.map(({ lead, tail }) => `${lead}9999件${tail}`), String(parkMap.description)],
    llms: llmsText(),
  };
}

describe.each(AREA_FILES)("the pages of %s", (id, area) => {
  let pages: Awaited<ReturnType<typeof pagesOf>>;

  beforeAll(async () => {
    pages = await pagesOf(id, area);
  });
  afterAll(() => {
    vi.doUnmock("@/site/current/site.json");
    vi.resetModules();
  });

  it("carry its own name, and ask for the password of the admin pages under its own id", () => {
    expect([pages.site.name, pages.site.authRealm]).toEqual([area.name, id]);
  });

  it("have headings that fit in a search result: 32 full-width characters before the site name, even on the weekend with the longest dates", () => {
    for (const heading of pages.headings) expect(width(heading), heading).toBeLessThanOrEqual(32);
  });

  it("have descriptions of 160 characters or less, each naming what the area covers", () => {
    for (const description of pages.descriptions) expect(description.length, description).toBeLessThanOrEqual(160);
    for (const description of pages.descriptions.slice(2)) expect(description).toContain(area.words.covered);
  });

  it("break the title of the home page into two lines of 11 letters or less on a phone, each part ending where a line may end", () => {
    const parts = area.words.homeHeading;
    for (const part of parts.slice(0, -1)) expect(part).toMatch(/(?:の|・)$/);
    const lines = parts.reduce<string[]>((done, part) => {
      const last = done.at(-1);
      return last !== undefined && width(last + part) <= 11 ? [...done.slice(0, -1), last + part] : [...done, part];
    }, []);
    expect(lines.length).toBeLessThanOrEqual(2);
    for (const line of lines) expect(width(line), line).toBeLessThanOrEqual(11);
  });

  it("list its own kinds of facilities, and name no city of another area", () => {
    expect(pages.llms).toContain(`${area.words.facilityKinds}の一覧`);
    expect(pages.llms).toContain(area.words.facilityExamples);
    expect(pages.descriptions[2]).toContain(area.words.facilityKinds);
    const others = AREA_FILES.filter(([other]) => other !== id).flatMap(([, { words, cities }]) => [words.around, ...cities.map(({ name }) => name)]);
    const text = [...pages.headings, ...pages.descriptions, pages.llms, JSON.stringify(area.words)].join("\n");
    expect(others.filter((name) => text.includes(name))).toEqual([]);
  });
});

describe.each(AREA_FILES)("the images of %s", (id, area) => {
  const file = (path: string) => areaFile(AREAS, id, path);

  it("exist, either its own or the neutral ones, in the sizes that the pages announce", () => {
    expect(pngSize(file("images/og.png"))).toEqual([1200, 630]);
    expect(pngSize(file("images/apple-icon.png"))).toEqual([180, 180]);
    for (const drawing of ["images/icon.svg", "images/share-scene.svg"]) expect(readFileSync(file(drawing), "utf8")).toMatch(/^<svg xmlns="http:\/\/www\.w3\.org\/2000\/svg"/);
  });

  it("hold the same icon in both forms, so an area that draws its own icon also makes the picture for phones from it", () => {
    const own = ["images/icon.svg", "images/apple-icon.png"].map((path) => existsSync(join(AREAS, id, path)));
    expect(own[0]).toBe(own[1]);
  });

  it("have room for the words drawn on the shared picture: 11 letters of the name and two lines of 23", () => {
    expect(width(area.name)).toBeLessThanOrEqual(11);
    expect(area.words.shareImage.length).toBeLessThanOrEqual(2);
    for (const line of area.words.shareImage) expect(width(line), line).toBeLessThanOrEqual(23);
  });

  it("draw the home page with all five shapes, any of which may be empty but the skyline, which stays at the right end where the title never reaches", () => {
    const scene = JSON.parse(readFileSync(file("scene.json"), "utf8")) as Record<string, string>;
    expect(Object.keys(scene).toSorted()).toEqual(["bridge", "cables", "skyline", "wheel", "windows"]);
    for (const shape of Object.values(scene)) expect(shape).toMatch(/^(?:M[\d.\sa-zA-Z-]+)?$/);
    const lefts = [...scene.skyline.matchAll(/M(\d+)/g)].map((m) => Number(m[1]));
    expect(lefts.length).toBeGreaterThan(0);
    expect(Math.min(...lefts)).toBeGreaterThanOrEqual(SCENE.wideLeft);
  });
});

describe("the words of the site", () => {
  it("name no place of the site this one was copied from, in the pages, the tests and the canvas alike", () => {
    expect(Object.keys(sources).length).toBeGreaterThan(200);
    const left = Object.entries(sources).filter(([, source]) => OLD_CITY.test(source));
    expect(left.map(([file]) => file)).toEqual([]);
  });

  it("stand only in the settings of an area, so no shared source names one: neither what the area is called, nor its cities and wards, nor their slugs; the canvas is left out, since its samples show places of nowhere in particular", () => {
    const shared = Object.entries(sources).filter(([file]) => !/\.test\.|\/canvas\//.test(file));
    expect(shared.length).toBeGreaterThan(150);
    const found = AREA_FILES.flatMap(([id, { words, cities }]) => {
      const regions = cities.flatMap((city) => [city, ...(city.wards ?? [])]);
      const names = [words.around, ...regions.map(({ name }) => name)];
      const slugs = new RegExp(`(?<![\\w-])(?:${[id, ...regions.map(({ slug }) => slug)].join("|")})(?![\\w-])`, "i");
      return shared.flatMap(([file, source]) => [...names.filter((name) => source.includes(name)), ...(slugs.exec(source) ?? [])].map((name) => `${file}: ${name}`));
    });
    expect(found).toEqual([]);
  });

  it("offer neither seasons nor work places, which this site has no page for, to language models, in the menu or in the sitemap", () => {
    const offered = [llmsText(), JSON.stringify([MENU, NOT_FOUND_LINKS]), sources["../app/sitemap.ts"]];
    for (const text of offered) expect(text).not.toMatch(/季節|作業場所|\/seasons|\/workspaces/);
  });

  it("have a menu of the three kinds of records and the regions, and pages with a map that are named as the menu and the headings name them", () => {
    expect(KINDS).toEqual(["event", "facility", "spot"]);
    expect(MENU.map(({ label }) => label)).toEqual(["イベント", "公共施設", "公園・スポット", "地域"]);
    expect(NOT_FOUND_LINKS.map(({ label }) => label)).toEqual(["イベント", "公共施設", "公園・スポット", "地域から探す"]);
    expect([SITE.mapPages, SITE.mapThings, SITE.calendarLongHeading]).toEqual(["公共施設、公園・スポット、公園の一覧", "公園、施設", "期間で載せているイベント"]);
  });

  it("carry no address, analytics id or verification code of any site, since those come from the environment of each deployment", () => {
    for (const [file, source] of Object.entries(sources)) {
      if (!file.includes(".test.")) expect(source, file).not.toMatch(/G-[A-Z0-9]{8,}|google-site-verification|[a-z0-9]\.supabase\.co|\.vercel\.app/);
    }
    expect([SITE.ownUrl, SITE.defaultUrl]).toEqual([null, "http://localhost:3000"]);
  });
});

describe("the words of an area that no folder holds yet", () => {
  it("reach the lists, the descriptions and the text for language models, with nothing left of the first area", async () => {
    const [, first] = AREA_FILES[0];
    const words = { ...first.words, around: "ひので地方", covered: "ひので地方の6市", region: "市", facilityKinds: "図書館、公民館", facilityExamples: "図書館や公民館などの公共施設", homeHeading: ["ひので地方の", "催し"], description: "説明", regionGroupsNote: "範囲" };
    const pages = await pagesOf("hinode", { ...first, name: "ひので地方について", prefecture: "朝日県", words });
    vi.doUnmock("@/site/current/site.json");
    vi.resetModules();
    const text = [...pages.headings, ...pages.descriptions, pages.llms].join("\n");
    expect(text).not.toMatch(/横浜|川崎|神奈川|市民館|地区センター|区ごと|、区/);
    expect(text).toContain("ひので地方の6市の図書館、公民館を、市、種類、設備で探せます。");
    expect(pages.llms).toContain("朝日県のひので地方の6市のイベント、図書館や公民館などの公共施設、公園と博物館を、市ごとに");
    expect(pages.llms).toContain("): 図書館、公民館の一覧。");
  });
});

describe("a city and its wards", () => {
  it("drops the city from a ward name only where the name starts with it", () => {
    expect(shortRegionName("川崎市川崎区", "川崎市")).toBe("川崎区");
    expect(shortRegionName("川崎市", null)).toBe("川崎市");
  });

  it("puts the wards under their own city in the filter, with one choice for the whole city", () => {
    const yokohama = { slug: "yokohama", name: "横浜市" };
    const groups = eventFilterGroups([{ ...yokohama, parent: null }, { slug: "yokohama-naka", name: "横浜市中区", parent: yokohama }], []);
    expect(groups.filter(({ name }) => name === "city")).toEqual([
      { type: "checkbox", name: "city", label: "横浜市", paired: true, options: [{ value: "yokohama", label: "横浜市のすべて" }, { value: "yokohama-naka", label: "中区" }] },
    ]);
  });
});
