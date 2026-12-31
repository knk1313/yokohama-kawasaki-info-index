import { describe, expect, it } from "vitest";
import { homeShortcuts } from "./home";
import { pickShortcuts, spareShortcuts } from "./home-shortcuts";

const park = { slug: "park", name: "公園" };
const childcare = { slug: "childcare", name: "児童館・子育て支援" };
const center = { slug: "community-center", name: "公民館・交流センター" };
const library = { slug: "library", name: "図書館" };
const spare = spareShortcuts({ events: 8, cities: 27 });

const picked = ({ weekend = 3, weekendKids = 0, facilities = [childcare, center, library], spots = [park] }) =>
  pickShortcuts([...homeShortcuts({ weekend, weekendKids, facilities, spots }), ...spare]).map(({ label }) => label);

describe("pickShortcuts", () => {
  it("fills whole rows of three, so no tile of a row stands empty, whatever the weekend brings and whichever kinds have a record", () => {
    for (const weekend of [0, 3])
      for (const weekendKids of [0, 2])
        for (const facilities of [[], [library], [childcare, library], [childcare, center, library]])
          for (const spots of [[], [park]]) {
            const { length } = picked({ weekend, weekendKids: weekend && weekendKids, facilities, spots });
            expect(length === 2 || length % 3 === 0, `${length}`).toBe(true);
            expect(length).toBeLessThanOrEqual(6);
          }
  });

  it("shows this weekend, the parks, the children's centres, the community centres and the library on an ordinary week, in the order given, and the regions to fill the row", () => {
    expect(picked({})).toEqual(["今週末のイベント", "公園", "児童館・子育て支援", "公民館・交流センター", "図書館", "地域から探す"]);
  });

  it("gives way to what is on only now, first the way to all regions and all coming events", () => {
    expect(picked({ weekendKids: 2 })).toEqual(["今週末の子供向けイベント", "今週末のイベント", "公園", "児童館・子育て支援", "公民館・交流センター", "図書館"]);
  });

  it("fills up with the regions and then all coming events only when fewer than six are left, and never with a list that would open empty", () => {
    expect(picked({ weekend: 0 }).slice(-2)).toEqual(["地域から探す", "これからのイベント"]);
    expect(spareShortcuts({ events: 0, cities: 0 })).toEqual([]);
  });

  it("falls back to one full row when even those do not make six, dropping what matters least, and shows one or two as they are", () => {
    expect(picked({ weekend: 0, facilities: [library] })).toEqual(["公園", "図書館", "地域から探す"]);
    expect(pickShortcuts(spare)).toEqual(spare);
    expect(pickShortcuts([])).toEqual([]);
  });
});
