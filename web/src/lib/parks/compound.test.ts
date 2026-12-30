import { describe, expect, it } from "vitest";
import { compoundOf, parkNameOf } from "./compound";

const facility = (public_id: string, name: string) => ({ public_id, name });
const park = (id: string, name: string, city = "yokohama-naka") => ({ id, name, city: { slug: city, name: city } });

const names = (id: string, name: string, sports: ReturnType<typeof facility>[], parks: ReturnType<typeof park>[], city = "yokohama-naka") => {
  const found = compoundOf({ id, name, city }, sports, parks);
  return found && { name: found.name, places: [...found.parks, ...found.facilities].map((place) => place.name) };
};

describe("the name of the park a place belongs to", () => {
  it.each([
    ["三ツ沢公園（陸上競技場）", "三ツ沢公園"],
    ["新横浜公園（多目的グラウンド）", "新横浜公園"],
    ["本牧市民公園 テニスコート", "本牧市民公園"],
    ["岸根公園　野球場・多目的広場", "岸根公園"],
    ["港の見える丘公園体育館", "港の見える丘公園"],
    ["俣野ファミリースポーツ公園テニス場", "俣野ファミリースポーツ公園"],
    ["金沢ウェルネスパーク プール", "金沢ウェルネスパーク"],
    ["本牧市民公園", "本牧市民公園"],
    ["サーティーフォー保土ケ谷球場（保土ケ谷公園野球場）", "保土ケ谷公園"],
    ["日産フィールド小机（新横浜公園多目的グラウンド）", "新横浜公園"],
    ["ニッパツ三ツ沢球技場（三ツ沢公園球技場）", "三ツ沢公園"],
  ])("is what stands before the kind of court or field, in the brackets too when the sign of a sponsor comes first: %s", (name, expected) => {
    expect(parkNameOf(name)).toBe(expected);
  });

  it.each(["綱島テニスコート", "小机野球場", "中スポーツセンター", "武道館", "横浜市中央図書館", "境木テニスコート（保土ヶ谷公園内）"])(
    "is not known for a name that does not begin with one, since 綱島 is a district whose courts, gym and field stand apart: %s",
    (name) => {
      expect(parkNameOf(name)).toBeNull();
    },
  );

  it.each(["本牧公園通り集会所", "中央公園前テニスコート", "港の見える丘公園 駐車場", "岸根公園 野球場・西館", "（テニスコート）", ""])(
    "is not known when anything but courts and fields follows, since the place may only be named after the park: %s",
    (name) => {
      expect(parkNameOf(name)).toBeNull();
    },
  );
});

describe("the places that make up one park", () => {
  const sports = [
    facility("t", "本牧市民公園 テニスコート"),
    facility("b", "本牧市民公園 野球場"),
    facility("s", "本牧公園 テニスコート"),
  ];
  const parks = [park("P", "本牧市民公園"), park("Q", "本牧公園"), park("R", "本牧交通公園")];

  it("links a park to its courts, and a court to the park and the other courts, park first, without the place itself", () => {
    expect(names("P", "本牧市民公園", sports, parks)).toEqual({ name: "本牧市民公園", places: ["本牧市民公園 テニスコート", "本牧市民公園 野球場"] });
    expect(names("t", "本牧市民公園 テニスコート", sports, parks)).toEqual({ name: "本牧市民公園", places: ["本牧市民公園", "本牧市民公園 野球場"] });
  });

  it("needs the whole name of the park to be the same, so 本牧公園, 本牧市民公園 and 本牧交通公園 stay apart", () => {
    expect(names("Q", "本牧公園", sports, parks)?.places).toEqual(["本牧公園 テニスコート"]);
    expect(names("R", "本牧交通公園", sports, parks)).toBeNull();
    expect(names("x", "新中央公園", [facility("c", "中央公園 テニスコート")], [park("m", "中央公園")])).toBeNull();
  });

  it("links courts to each other where the park has no page of its own", () => {
    const mitsuzawa = ["テニスコート", "野球場", "陸上競技場"].map((part, i) => facility(`k${i}`, `三ツ沢公園（${part}）`));
    expect(names("k1", "三ツ沢公園（野球場）", mitsuzawa, [])?.places).toEqual(["三ツ沢公園（テニスコート）", "三ツ沢公園（陸上競技場）"]);
  });

  it("takes ヶ and ケ for the same letter, since sources write 保土ヶ谷公園 and 保土ケ谷公園, and keeps the spelling of the page itself in the heading", () => {
    const court = [facility("t", "保土ケ谷公園 テニスコート")];
    const home = [park("P", "保土ヶ谷公園", "yokohama-tsuzuki")];
    expect(names("P", "保土ヶ谷公園", court, home, "yokohama-tsuzuki")).toEqual({ name: "保土ヶ谷公園", places: ["保土ケ谷公園 テニスコート"] });
    expect(names("t", "保土ケ谷公園 テニスコート", court, home, "yokohama-tsuzuki")).toEqual({ name: "保土ケ谷公園", places: ["保土ヶ谷公園"] });
  });

  it("does not compare addresses, because 本牧市民公園 is listed at 本牧三之谷 and its courts at 本牧元町", () => {
    const court = { ...facility("t", "本牧市民公園 テニスコート"), address: "神奈川県横浜市中区本牧元町1-1" };
    const home = { ...park("P", "本牧市民公園"), address: "神奈川県横浜市中区本牧三之谷59" };
    expect(names("P", "本牧市民公園", [court], [home])?.places).toEqual(["本牧市民公園 テニスコート"]);
  });

  it("links nothing when two parks of the city share the name, since the name no longer says which one the court is in", () => {
    const twins = [park("a", "中央公園"), park("b", "中央公園")];
    const court = [facility("c", "中央公園 テニスコート"), facility("d", "中央公園 野球場")];
    expect(names("c", "中央公園 テニスコート", court, twins)).toBeNull();
    expect(names("a", "中央公園", court, twins)).toBeNull();
  });

  it("does not take a park of the same name in another city", () => {
    expect(names("c", "中央公園 テニスコート", [facility("c", "中央公園 テニスコート")], [park("m", "中央公園", "kawasaki-nakahara")])).toBeNull();
  });

  it("gives nothing for a park without courts and for a place whose name tells no park", () => {
    expect(names("R", "本牧交通公園", sports, parks)).toBeNull();
    expect(names("z", "綱島テニスコート", [facility("z", "綱島テニスコート"), facility("y", "綱島野球場")], [])).toBeNull();
  });
});
