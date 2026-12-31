import { describe, expect, it } from "vitest";
import { shortRegionName } from "@/lib/regions";
import { llmsText } from "@/lib/seo/llms";
import { eventFilterGroups } from "@/app/_site/filters";
import { SITE } from "@/site";

const sources = import.meta.glob<string>(["../**/*.{ts,tsx}", "!./site.test.ts", "!../area/names.test.ts"], {
  query: "?raw",
  import: "default",
  eager: true,
});

const OLD_CITY = /つくば|筑波|茨城|土浦|守谷|牛久|取手|龍ケ崎|阿見|常総|下妻|市町村|tsukuba|ibaraki/i;

describe("the words of the site", () => {
  it("name no place of the site this one was copied from, in the pages, the tests and the canvas alike", () => {
    expect(Object.keys(sources).length).toBeGreaterThan(200);
    const left = Object.entries(sources).filter(([, source]) => OLD_CITY.test(source));
    expect(left.map(([file]) => file)).toEqual([]);
  });

  it("offer neither seasons nor work places, which this site has no page for, to language models, in the menu or in the sitemap", () => {
    const offered = [llmsText(), sources["../app/_site/SiteNav.tsx"], sources["../app/_site/NotFoundContent.tsx"], sources["../app/sitemap.ts"]];
    for (const text of offered) expect(text).not.toMatch(/季節|作業場所|\/seasons|\/workspaces/);
  });

  it("carry no address, analytics id or verification code of any site, since those come from the environment of each deployment", () => {
    for (const [file, source] of Object.entries(sources)) {
      if (!file.includes(".test.")) expect(source, file).not.toMatch(/G-[A-Z0-9]{8,}|google-site-verification|[a-z0-9]\.supabase\.co|\.vercel\.app/);
    }
    expect(SITE.defaultUrl).toBe("http://localhost:3000");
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
