import { describe, expect, it } from "vitest";
import type { EventRow } from "./search/mappers";
import repository from "./search/repository.ts?raw";
import { venuesOf, type EventPlace } from "./venues";

let serial = 0;
const row = (venue_name: string | null, over: Partial<EventRow> = {}): EventRow => ({
  public_id: `e${(serial += 1)}`, name: "催し", city_name: "横浜市中区", category_name: null, venue_name, is_free: null, fee_text: null, event_status: "scheduled",
  next_starts_on: "2027-01-10", next_ends_on: "2027-01-10", next_start_time: null, next_end_time: null, audiences: null, last_verified_at: null, source_names: null, total_count: 1, ...over,
});
const now = new Date("2026-12-28T12:00:00+09:00");
const venues = (rows: EventRow[], city = "横浜市中区", places: EventPlace[] = []) =>
  venuesOf(rows, places, city, now).map((venue) => [venue.name, venue.events.length]);
const named = (names: (string | null)[], city?: string) => venues(names.map((name) => row(name)), city);

describe("the venues of a ward or a city that have events", () => {
  it("are those with two or more coming events, the one with the most first and then in the order of their events", () => {
    expect(named(["本牧市民公園", "関内ホール", "三溪園", "関内ホール", "本牧市民公園", "本牧市民公園"])).toEqual([
      ["本牧市民公園", 3],
      ["関内ホール", 2],
    ]);
    expect(named(["三溪園", null])).toEqual([]);
  });

  it("put the rooms of one building together, since events write 会場 with the room, the floor or a note in many ways", () => {
    expect(
      named(["本牧地区センター 中会議室", "本牧地区センター　体育室", "横浜市本牧地区センター　料理室", "本牧地区センター駐車場"]),
    ).toEqual([["横浜市本牧地区センター", 4]]);
    expect(named(["中原市民館　多目的ホール（先着250席）", "中原市民館多目的ホール", "中原市民館"], "川崎市中原区")).toEqual([["中原市民館", 3]]);
    expect(named(["川崎市立中原図書館 6階 閲覧席", "中原図書館 6階 閲覧席"], "川崎市中原区")).toEqual([["川崎市立中原図書館", 2]]);
    expect(named(["横浜市民ギャラリーあざみ野 2F アトリエ", "ＫＡＡＴ神奈川芸術劇場", "KAAT神奈川芸術劇場（横浜市中区山下町）"], "横浜市中区")).toEqual([["KAAT神奈川芸術劇場", 2]]);
  });

  it("drop the name of a town or a village in front of the building too, as they do for a city and a ward", () => {
    expect(named(["みさき町 中央公民館 ホール", "中央公民館"], "みさき町")).toEqual([["中央公民館", 2]]);
  });

  it("keep two buildings apart although their names look alike", () => {
    expect(named(["本牧地区センター", "本牧地区センター", "竹之丸地区センター", "竹之丸地区センター"])).toEqual([
      ["本牧地区センター", 2],
      ["竹之丸地区センター", 2],
    ]);
    expect(named(["横浜市役所 アトリウム", "横浜市民ギャラリー"])).toEqual([]);
    expect(named(["屋外ステージ1", "屋外ステージ10", "屋外ステージ12"])).toEqual([]);
  });

  it("keep a branch or an annex apart from the building it is named after, also when a space or a room stands around that word", () => {
    expect(named(["都筑公会堂", "都筑公会堂 会議室", "都筑公会堂別館 多目的室", "都筑公会堂 別館"], "横浜市都筑区")).toEqual([
      ["都筑公会堂", 2],
      ["都筑公会堂 別館", 2],
    ]);
    expect(named(["川崎市立高津図書館", "川崎市立高津図書館 橘分館"], "川崎市高津区")).toEqual([]);
  });

  it("are one venue whether or not 神奈川県, the city or the ward stands before the name, and whether ヶ or ケ is written, but the library of the prefecture is not the one of the city", () => {
    expect(named(["神奈川県民ホール", "神奈川県民ホール2階 小ホール"], "横浜市中区")).toEqual([["神奈川県民ホール", 2]]);
    expect(named(["横浜市中区 関内ホール", "関内ホール 小ホール"], "横浜市中区")).toEqual([["関内ホール", 2]]);
    expect(named(["夢見ヶ崎動物公園", "夢見ケ崎動物公園 芝生広場"], "川崎市幸区")).toEqual([["夢見ヶ崎動物公園", 2]]);
    expect(named(["横浜市保土ヶ谷区狩場地区センター", "狩場地区センター"], "横浜市保土ケ谷区")).toEqual([["横浜市保土ヶ谷区狩場地区センター", 2]]);
    expect(named(["神奈川県立図書館", "横浜市立図書館"], "横浜市西区")).toEqual([]);
  });

  it("are one venue whether the source writes the city, the city and the ward, or the ward alone before the name, since the facilities of a ward are written in all three ways", () => {
    expect(named(["横浜市中央図書館", "中央図書館 ホール"], "横浜市西区")).toEqual([["横浜市中央図書館", 2]]);
    expect(named(["横浜市 関内ホール", "中区 関内ホール", "関内ホール"], "横浜市中区")).toEqual([["関内ホール", 3]]);
    expect(named(["横浜市栄区民文化センター リリス", "栄区民文化センター リリスホール"], "横浜市栄区")).toEqual([["横浜市栄区民文化センター", 2]]);
    expect(named(["横浜市中区役所 1階", "中区役所 ロビー"], "横浜市中区")).toEqual([["横浜市中区役所", 2]]);
  });

  it("are the same on the page of the whole city, but the ward offices of two wards stay two venues there", () => {
    expect(named(["横浜市中央図書館", "中央図書館 ホール"], "横浜市")).toEqual([["横浜市中央図書館", 2]]);
    expect(named(["横浜市中区役所", "横浜市西区役所"], "横浜市")).toEqual([]);
  });

  it("leave out what is no single building to go to: the city alone, several places at once, all places, or online", () => {
    for (const name of ["横浜市中区", "横浜市", "中区", "(1)本牧地区センター (2)山下公園", "①図書館②公民館", "市民会館（式典）、緑地運動公園（演技）", "博物館 / 図書館", "中原図書館／高津図書館", "市内各所", "オンライン", "バース空間（オンライン）"]) {
      expect(named([name, name]), name).toEqual([]);
    }
  });

  it("leave out a floor or 当館 written without its building, and do not count two places joined by ・ for the first of them", () => {
    for (const name of ["1F センターコート", "2 階 多目的室", "当館 視聴覚ホール"]) expect(named([name, name]), name).toEqual([]);
    expect(named(["山手111番館", "山手111番館・山手234番館"])).toEqual([]);
  });

  it("count an event once when it moved to the next page of the list between two reads", () => {
    const moved = row("関内ホール");
    expect(venues([moved, { ...moved }])).toEqual([]);
  });

  it("do not count an event that is cancelled, put off or already over today, since nobody can go", () => {
    const at = (over: Partial<EventRow>) => row("関内ホール", over);
    const over = { next_starts_on: "2026-12-28", next_ends_on: "2026-12-28", next_start_time: "09:00:00", next_end_time: "10:00:00" };
    expect(venues([at({}), at({ event_status: "cancelled" }), at({ event_status: "postponed" }), at(over)])).toEqual([]);
  });

  it("take the name and the page of the place where events are linked to one, together with events whose venue begins with that name but has no link", () => {
    const rows = [row("関内ホール 大ホール"), row("関内ホール小ホール"), row("市民文化会館"), row("関内ホール")];
    const place = { public_id: "cap", kind: "facility", name: "関内ホール" };
    const links = [rows[0], rows[2]].map(({ public_id }) => ({ event_id: public_id, place }));
    expect(venuesOf(rows, links, "横浜市中区", now)).toEqual([{ name: "関内ホール", place, events: rows }]);
  });

  it("put an event without a link into the linked place with the longest matching name, so a gym in a park is not counted for the park", () => {
    const rows = [row("等々力緑地"), row("等々力緑地 とどろきアリーナ"), row("等々力緑地とどろきアリーナアリーナ"), row("等々力緑地とどろきアリーナ")];
    const place = (public_id: string, name: string) => ({ public_id, kind: "facility", name });
    const links = [
      { event_id: rows[0].public_id, place: place("park", "等々力緑地") },
      { event_id: rows[1].public_id, place: place("gym", "等々力緑地とどろきアリーナ") },
    ];
    expect(venues(rows, "川崎市中原区", links)).toEqual([["等々力緑地とどろきアリーナ", 3]]);
  });

  it("keep two linked places apart even when one name begins with the other", () => {
    const rows = [row("a"), row("b"), row("c"), row("d")];
    const place = (public_id: string, name: string) => ({ public_id, kind: "facility", name });
    const links = rows.map(({ public_id }, i) => ({ event_id: public_id, place: i < 2 ? place("lib", "川崎市立高津図書館") : place("branch", "川崎市立高津図書館 橘分館") }));
    expect(venues(rows, "川崎市高津区", links)).toEqual([["川崎市立高津図書館", 2], ["川崎市立高津図書館 橘分館", 2]]);
  });
});

describe("reading the places of a city's events", () => {
  it("asks only for the public id, kind and name, which anyone may read already, so no function is added to the database", () => {
    const code = repository.slice(repository.indexOf("async function loadEventPlaces"));
    expect(code).toContain('.select("public_id, cities!inner(slug), events!inner(places!inner(entities!inner(public_id, kind, name)))")');
    expect(code).toContain('.in("status", ["published", "stale"])');
  });

  it("falls back to no links when that read fails, so the venues still show by their names", () => {
    expect(repository).toMatch(/export async function eventPlaces[^}]*try \{[^}]*loadEventPlaces\(city\)[\s\S]*?unstable_rethrow\(error\);[\s\S]*?return \[\];/);
  });
});
