import { describe, expect, it } from "vitest";
import eventsPage from "../app/(site)/events/page.tsx?raw";
import { categoryLinkGroups, homeShortcuts } from "./home";

const park = { slug: "park", name: "公園" };
const childcare = { slug: "childcare", name: "児童館・子育て支援" };
const library = { slug: "library", name: "図書館" };
const center = { slug: "community-center", name: "公民館・交流センター" };
const culture = { slug: "culture", name: "文化施設" };

describe("homeShortcuts", () => {
  it("puts what a parent looks for on a weekend first, and links each to the list that search engines index", () => {
    expect(homeShortcuts({ weekend: 6, weekendKids: 2, facilities: [library, center, culture, childcare], spots: [park] })).toEqual([
      { label: "今週末の子供向けイベント", href: "/events?date=weekend&category=kids" },
      { label: "今週末のイベント", href: "/events?date=weekend" },
      { label: "公園", href: "/spots/map" },
      { label: "児童館・子育て支援", href: "/facilities?category=childcare" },
      { label: "公民館・交流センター", href: "/facilities?category=community-center" },
      { label: "図書館", href: "/facilities?category=library" },
    ]);
  });

  it("offers the parks once, by way of the wards, since one list of thousands of parks is no way to find a near one", () => {
    const parks = homeShortcuts({ weekend: 0, weekendKids: 0, facilities: [], spots: [park] });
    expect(parks).toEqual([{ label: "公園", href: "/spots/map" }]);
  });

  it("leaves out every list that would open empty", () => {
    expect(homeShortcuts({ weekend: 1, weekendKids: 0, facilities: [culture], spots: [] })).toEqual([
      { label: "今週末のイベント", href: "/events?date=weekend" },
    ]);
    expect(homeShortcuts({ weekend: 0, weekendKids: 0, facilities: [], spots: [] })).toEqual([]);
  });
});

describe("categoryLinkGroups", () => {
  it("groups the categories by kind, so a link needs no 施設： prefix, and drops a kind without any category", () => {
    expect(categoryLinkGroups({ event: [{ slug: "kids", name: "子供向け" }], facility: [library], spot: [] })).toEqual([
      { label: "イベント", links: [{ label: "子供向け", href: "/events?category=kids" }] },
      { label: "公共施設", links: [{ label: "図書館", href: "/facilities?category=library" }, { label: "公共施設の一覧", href: "/facilities/all" }] },
    ]);
  });

  it("ends the public facilities with the page of all of them, and leaves that out with them when there is none", () => {
    const [facility] = categoryLinkGroups({ event: [], facility: [library, culture], spot: [] });
    expect(facility.links.map(({ href }) => href)).toEqual(["/facilities?category=library", "/facilities?category=culture", "/facilities/all"]);
    expect(categoryLinkGroups({ event: [], facility: [], spot: [park] })).toEqual([{ label: "公園・スポット", links: [{ label: "公園", href: "/spots?category=park" }] }]);
  });
});

describe("the list of this weekend's events", () => {
  it("deliberately keeps the programmes the home page leaves out, because its count and paging come from search_events in the database, and dropping rows after that would make both wrong; the badge 期間中 tells the reader instead", () => {
    expect(eventsPage).not.toMatch(/heldDaysUnknown|weekendTimetable/);
    expect(eventsPage).toMatch(/result\.items\.map\(\(row\) => \(\s*<EventCard/);
    expect(eventsPage).toContain("{result.total}件");
  });
});
