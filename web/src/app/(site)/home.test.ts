import { describe, expect, it } from "vitest";
import css from "../site.css?raw";
import layout from "../layout.tsx?raw";
import source from "./page.tsx?raw";
import { SITE } from "@/site";

describe("home page top", () => {
  it("starts straight with the shortcuts and sections, with no lead text or second search box, since the header already has search", () => {
    expect(source).not.toContain("app__hero");
    expect(source).not.toContain("SiteSearch");
    expect(source).not.toMatch(/<p>[^<]*まとめています/);
  });

  it("shows one visible h1 above the sections, styled like other page titles and naming the same three things as the page title in search results", () => {
    expect(source.match(/<h1\b/g)).toHaveLength(1);
    expect(source).toMatch(/<h1 className="app__page-title app__home-title">\s*\{SITE\.homeHeading\.map\(/);
    expect(SITE.homeHeading.join("")).toBe("横浜・川崎のイベント・公共施設・公園を探す");
    expect(layout).toContain('title: { absolute: `${SITE_NAME}｜${SITE.homeHeading.join("")}` }');
    expect(source).not.toContain("app__sr-only");
  });

  it("keeps the same size and spacing as the h1 of other pages, adding nothing but the wrap rule", () => {
    const rule = css.match(/\.app__home-title\s*\{([^}]*)\}/)?.[1] ?? "";
    expect(rule).not.toMatch(/padding|margin|font-size/);
  });

  it("starts the first section right after the title's own bottom margin, as the content of other pages does", () => {
    expect(css).toMatch(/\.app__page-title \+ \.app__section\s*\{\s*margin-top: 0;\s*\}/);
  });

  it("wraps the home title only after 横浜・川崎の or a ・ on narrow screens, never inside a word", () => {
    const rule = css.match(/\.app__home-title\s*\{([^}]*)\}/)?.[1] ?? "";
    expect(rule).toContain("word-break: keep-all");
    expect(source).toContain("{index > 0 && <wbr />}");
    for (const part of SITE.homeHeading.slice(0, -1)) expect(part).toMatch(/(?:の|・)$/);
  });

  it("breaks a long section heading before its dates, not inside a word, and keeps すべて見る on one line beside it on a phone", () => {
    const heading = css.match(/\.app__section-head h2\s*\{([^}]*word-break[^}]*)\}/)?.[1] ?? "";
    expect(heading).toContain("word-break: keep-all");
    expect(heading).toContain("overflow-wrap: anywhere");
    expect(css.match(/\.app__section-head a\s*\{([^}]*)\}/)?.[1]).toContain("white-space: nowrap");
  });

  it("leaves no styles for the removed top block", () => {
    expect(css).not.toContain(".app__hero");
  });

  it("makes the two weeks and this weekend from one read of the calendar, without a query of their own", () => {
    expect(source.match(/calendarEvents\(/g)).toHaveLength(1);
    expect(source).toContain("weekendTimetable(days, events, now)");
    expect(source).not.toContain('date: "weekend"');
  });

  it("keeps the rest of the page when the calendar cannot be read, since the two weeks and the weekend are extra ways in", () => {
    const code = source.slice(source.indexOf("async function daysAhead"), source.indexOf("\n}\n", source.indexOf("async function daysAhead")));
    expect(code).toContain("unstable_rethrow(error);");
    expect(code).toContain("return { days: [], weekend: null };");
  });

  it("links only the categories that have something to show, for events, facilities and spots, since a list with nothing in it is kept out of search results", () => {
    expect(source).toContain("categoriesWithRecords(");
    expect(source).toContain("(await searchEvents(parseEventQuery({ category: c.slug }), now, 1)).total > 0");
    expect(source).toContain('(await searchPlaces(kind, parsePlaceQuery({ category: c.slug }), 1)).total > 0');
  });
});
