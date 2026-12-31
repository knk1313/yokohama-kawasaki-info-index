import { describe, expect, it } from "vitest";
import common from "@/area/page.css?raw";
import own from "../site.css?raw";
import layout from "../layout.tsx?raw";
import source from "./page.tsx?raw";
import { SITE } from "@/site";

const css = `${common}${own}`;

describe("home page top", () => {
  it("starts straight with the shortcuts and sections, with no lead text or second search box, since the header already has search", () => {
    expect(source).not.toContain("app__hero");
    expect(source).not.toContain("SiteSearch");
    expect(source).not.toMatch(/<p>[^<]*まとめています/);
  });

  it("shows one visible h1 above the sections, styled like other page titles and naming the same three things as the page title in search results", () => {
    expect(source.match(/<PageTitle\b/g)).toHaveLength(1);
    expect(source).toMatch(/<PageTitle>\s*\{SITE\.homeHeading\.map\(/);
    expect(SITE.homeHeading.join("")).toBe("横浜・川崎のイベント・公共施設・公園を探す");
    expect(layout).toContain('title: { absolute: `${SITE_NAME}｜${SITE.homeHeading.join("")}` }');
    expect(source).not.toContain("app__sr-only");
  });

  it("keeps the same size and spacing as the h1 of other pages, without a style of its own", () => {
    expect(own).not.toContain(".app__home-title");
    expect(source).not.toContain("keepWords");
  });

  it("starts the first section right after the title's own bottom margin, as the content of other pages does", () => {
    expect(css).toMatch(/\.app__page-title \+ \.app__section\s*\{\s*margin-top: 0;\s*\}/);
  });

  it("wraps the home title only after 横浜・川崎の or a ・ on narrow screens, never inside a word", () => {
    const rule = own.match(/\.app__page-title\s*\{([^}]*)\}/)?.[1] ?? "";
    expect(rule).toContain("word-break: keep-all");
    expect(rule).toContain("overflow-wrap: anywhere");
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

  it("draws the sections once in five minutes for all visitors of a server, and anew when the day changes in Japan, since the home page is opened most and took the most computing time for one visit", () => {
    expect(source).toContain("return <CachedHomeSections day={tokyoToday(new Date())} />;");
    const code = source.slice(source.indexOf("async function CachedHomeSections"));
    expect(code).toContain('"use cache";');
    expect(code).toContain("cacheLife(PUBLIC_CACHE_LIFE);");
    expect(code).toContain("cacheTag(PUBLIC_DATA_TAG);");
  });

  it("keeps sections drawn without the closed days or the separate runs of an event for a moment only, since both reads fall back quietly and the next visit should try again", () => {
    const code = source.slice(source.indexOf("async function CachedHomeSections"));
    expect(code).toContain("const complete = (await closuresReadable()) && (await splitEventsReadable());");
    expect(code).toContain('if (!complete) cacheLife("seconds");');
  });

  it("keeps a page without the calendar for a moment only, so one failed read does not hide the two weeks for five minutes", () => {
    const code = source.slice(source.indexOf("async function daysAhead"), source.indexOf("async function HomeSections"));
    expect(code).toMatch(/catch \(error\) \{[^}]*cacheLife\("seconds"\);/);
  });

  it("links only the categories that have something to show, for events, facilities and spots, since a list with nothing in it is kept out of search results", () => {
    expect(source).toContain("categoriesWithRecords(");
    expect(source).toContain('(c) => hasRecords("event", c.slug)');
    expect(source).toContain("(c) => hasRecords(kind, c.slug)");
  });
});
