import { describe, expect, it } from "vitest";
import { eventHeading, placeHeading } from "./metadata";

const ALL = { hours: "9:00〜17:00", closed: "月曜日", fee: "無料", reservation: "窓口", parking: "yes" };
const place = (name: string, city: string | null, facts: object = ALL) => placeHeading({ name, city, hours: null, ...facts });
const event = (name: string, city: string | null, startsOn: string | null, endsOn = startsOn, ended = false) => eventHeading({ name, city, startsOn, endsOn, ended });
const width = (text: string) => [...text].reduce((sum, char) => sum + (/[ -~]/.test(char) ? 0.5 : 1), 0);

const PLACES: [string, string][] = [
  ["大師公園野球場", "川崎市川崎区"],
  ["本牧市民公園 テニスコート", "横浜市中区"],
  ["三ツ沢公園（陸上競技場）", "横浜市神奈川区"],
  ["等々力緑地 野球場・多目的広場", "川崎市中原区"],
  ["横浜市中央図書館", "横浜市西区"],
  ["横浜市都筑区民文化センター 練習室・リハーサル室", "横浜市都筑区"],
  ["川崎市中原区役所 市民活動コーナー・会議室", "川崎市中原区"],
  ["三ツ池公園テニスコート", "横浜市鶴見区"],
  ["はまぎん こども宇宙科学館（横浜こども科学館）", "横浜市磯子区"],
  ["神奈川県立地球市民かながわプラザ(あーすぷらざ 5階・2階)", "横浜市栄区"],
  ["市民ギャラリーあざみ野", "横浜市青葉区"],
  ["川崎市立高津図書館 橘分館", "川崎市高津区"],
  ["都筑公会堂", "横浜市都筑区"],
];

const EVENTS: [string, string, string, string][] = [
  ["二十歳のつどい（成人式）", "川崎市中原区", "2027-01-11", "2027-01-11"],
  ["第45回かわさき多摩川マラソン", "川崎市中原区", "2027-01-24", "2027-01-24"],
  ["野鳥写真展", "横浜市中区", "2027-01-09", "2027-01-09"],
  ["みなとみらい駅前ウインターイルミネーション2026", "横浜市西区", "2026-11-21", "2027-02-28"],
  ["ヨコハマ スケートリンク2026", "横浜市中区", "2026-12-05", "2027-02-26"],
  ["ニューイヤーコンサート2027", "横浜市西区", "2027-01-15", "2027-01-15"],
  ["横浜市中区民文化祭 第35回芸術展", "横浜市中区", "2027-01-19", "2027-01-24"],
  ["生糸がつなぐ横浜の物語", "横浜市中区", "2027-01-31", "2027-01-31"],
];

describe("titles that fit in a search result", () => {
  it("do not change at all up to 32 full-width characters before the site name, where a half-width one counts as half", () => {
    const fitting = { places: 0, events: 0 };
    for (const [name, city] of PLACES) {
      const plain = `${name}（${city}）の利用時間・休み・料金`;
      if (width(plain) > 32) continue;
      fitting.places += 1;
      expect(place(name, city)).toBe(plain);
    }
    for (const [name, city, from, to] of EVENTS) {
      const day = (date: string, withYear: boolean) => `${withYear ? `${date.slice(0, 4)}/` : ""}${Number(date.slice(5, 7))}/${Number(date.slice(8))}`;
      const year = !name.includes(from.slice(0, 4));
      const span = from === to ? day(from, year) : `${day(from, year)}〜${day(to, year && from.slice(0, 4) !== to.slice(0, 4))}`;
      const plain = `${name}（${city}・${span}）`;
      if (width(plain) > 32) continue;
      fitting.events += 1;
      expect(event(name, city, from, to)).toBe(plain);
    }
    expect(fitting).toEqual({ places: 8, events: 7 });
  });

  it("are left alone at exactly 32 and shortened from the next half character on", () => {
    const name = "あ".repeat(14);
    expect(place(name, "横浜市中区")).toBe(`${name}（横浜市中区）の利用時間・休み・料金`);
    expect(width(place(name, "横浜市中区"))).toBe(32);
    expect(place(`${name}a`, "横浜市中区")).toBe(`${name}a（横浜市中区）の利用時間・休み`);
  });
});

describe("titles too long for a search result", () => {
  it.each([
    ["横浜市栄区民文化センター リリス 練習室", "横浜市栄区", "横浜市栄区民文化センター リリス 練習室の利用時間・休み・料金"],
    ["横浜市保土ヶ谷区狩場地区センター 体育室", "横浜市保土ケ谷区", "横浜市保土ヶ谷区狩場地区センター 体育室の利用時間・休み・料金"],
    ["横浜市都筑区民文化センター 練習室・リハーサル室", "横浜市都筑区", "横浜市都筑区民文化センター 練習室・リハーサル室の利用時間・休み"],
  ])("of a place first drop the city that its name already says, and then facts: %s", (name, city, expected) => {
    expect(place(name, city)).toBe(expected);
    expect(width(expected)).toBeLessThanOrEqual(32);
  });

  it.each([
    ["等々力緑地 野球場・多目的広場", "川崎市中原区", "等々力緑地 野球場・多目的広場（川崎市中原区）の利用時間・休み"],
    ["大倉山記念館 集会室・ギャラリー・庭園", "横浜市港北区", "大倉山記念館 集会室・ギャラリー・庭園（横浜市港北区）の利用時間"],
  ])("of a place keep a city that the name does not say, since places of the same name stand in several cities: %s", (name, city, expected) => {
    expect(place(name, city)).toBe(expected);
  });

  it("of a place keep two facts when the name alone fills the space, since the title is cut either way and a search still reads the rest, and add none that is not known", () => {
    const name = "神奈川県立地球市民かながわプラザ(あーすぷらざ 5階・2階)";
    expect(place(name, "横浜市中区")).toBe(`${name}（横浜市中区）の利用時間・休み`);
    expect(place(name, "横浜市中区", { parking: "yes" })).toBe(`${name}（横浜市中区）の駐車場`);
    expect(place(name, "横浜市中区", {})).toBe(`${name}（横浜市中区）`);
  });

  it("of a place drop 料金 first and then 休み, and hold on to 予約 and 駐車場, since people type those two after the name of a place, and never shrink below one fact", () => {
    const name = "本牧市民公園 野球場・多目的広場";
    const { hours, closed, fee, reservation, parking } = ALL;
    expect(place(name, "横浜市中区", { hours, closed, reservation })).toBe(`${name}（横浜市中区）の利用時間・予約`);
    expect(place(name, "横浜市中区", { hours, fee, reservation })).toBe(`${name}（横浜市中区）の利用時間・予約`);
    expect(place(name, "横浜市中区", { hours, closed, parking })).toBe(`${name}（横浜市中区）の利用時間・駐車場`);
    expect(place(`${name}（南側）`, "横浜市中区", { closed, reservation, parking })).toBe(`${name}（南側）（横浜市中区）の予約`);
    expect(place(`${name}（南側入口）`, "横浜市中区", { closed, fee })).toBe(`${name}（南側入口）（横浜市中区）の休み`);
  });

  it("of a place do not end with 駐車場 as the only fact, since a museum would then read like a car park", () => {
    const center = "生田緑地 かわさき宙と緑の科学館（本館）";
    const { closed, fee, reservation, parking } = ALL;
    expect(place(center, "川崎市多摩区", { closed, fee, parking })).toBe(`${center}（川崎市多摩区）の休み`);
    expect(place(`${center}A`, "川崎市多摩区", { reservation, parking })).toBe(`${center}A（川崎市多摩区）の予約`);
  });

  it("of an event drop the city that its name already says, and leave the date where it is when that is enough", () => {
    expect(event("令和8年度横浜市中区民文化祭 コンサートと展示", "横浜市中区", "2027-01-19", "2027-01-24")).toBe(
      "令和8年度横浜市中区民文化祭 コンサートと展示（2027/1/19〜1/24）",
    );
  });

  it("of an event put the date first when the name pushes it out of sight, since the date tells whether the event is still to come", () => {
    const course = "第10回土曜講座 「神奈川県立歴史博物館開館60周年記念展 横浜の開港と浮世絵の変わりゆく姿」";
    expect(event(course, "横浜市中区", "2027-01-09")).toBe(`【2027/1/9】${course}（横浜市中区）`);
    expect(event("2026年度第31回全日本ラート競技選手権大会 日本代表選手選考会（決勝）", "横浜市中区", "2027-02-21")).toBe(
      "【2027/2/21】2026年度第31回全日本ラート競技選手権大会 日本代表選手選考会（決勝）（横浜市中区）",
    );
    expect(event("みなとみらい駅前ウインターイルミネーション2026", "横浜市西区", "2026-11-21", "2027-02-28")).toBe(
      "【11/21〜2/28】みなとみらい駅前ウインターイルミネーション2026（横浜市西区）",
    );
    expect(event(course, "横浜市中区", "2026-11-28", "2026-12-20", true)).toBe(`【2026/12/20終了】${course}（横浜市中区）`);
  });

  it("of a park drop its last facility before 駐車場 when the name is long, since the page is already found by that word", () => {
    const facts = { ...ALL, facilities: "テニスコート8面（照明30分220円）、野球場、多目的広場" };
    expect(place("本牧市民公園", "横浜市中区", facts)).toBe("本牧市民公園（横浜市中区）のテニスコート・野球場・駐車場");
    const long = "港を望む新横浜総合運動公園";
    expect(place(long, "横浜市都筑区", facts)).toBe(`${long}（横浜市都筑区）のテニスコート・駐車場`);
  });

  it("of a sports facility drop 休み before 予約, and keep 予約 even when the name alone fills the space", () => {
    const sports = { ...ALL, categorySlug: "sports" };
    expect(place("三ツ沢公園テニスコート（東側）", "横浜市神奈川区", sports)).toBe("三ツ沢公園テニスコート（東側）（横浜市神奈川区）の利用時間・予約");
    const stadium = "神奈川県立地球市民かながわプラザ(あーすぷらざ 5階・2階)";
    expect(place(stadium, "横浜市中区", sports)).toBe(`${stadium}（横浜市中区）の利用時間・予約`);
  });

  it("of an event leave the city out of a title that starts with the date when the name already says it", () => {
    const talk = "給食はかせ×ライブラリーピクニックin横浜市中区本牧地区センター";
    expect(event(talk, "横浜市中区", "2027-01-10")).toBe(`【2027/1/10】${talk}`);
  });

  it("of an event without a date to show, as when it is cancelled, have only the city to drop", () => {
    const long = "令和8年度男女共同参画推進講演会 子どもとジェンダーを考える 子育てを見つめ直すヒント";
    expect(event(long, "川崎市宮前区", null)).toBe(`${long}（川崎市宮前区）`);
    expect(event(`川崎市宮前区${long}`, "川崎市宮前区", null)).toBe(`川崎市宮前区${long}`);
  });

  it("never cut the name itself, since people search for it as it is", () => {
    for (const [name, city] of PLACES) expect(place(name, city)).toContain(name);
    for (const [name, city, from, to] of EVENTS) expect(event(name, city, from, to)).toContain(name);
  });
});
