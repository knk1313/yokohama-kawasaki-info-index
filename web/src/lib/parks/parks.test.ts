import { describe, expect, it } from "vitest";
import { chosenWard, filterParks, parkMapHref, parksByWard, toParks, type ParkRow } from "./parks";

const cities = {
  naka: { slug: "yokohama-naka", name: "横浜市中区", sort_order: 10 },
  nakahara: { slug: "kawasaki-nakahara", name: "川崎市中原区", sort_order: 50 },
};
const row = (name: string, over: Partial<Omit<ParkRow, "entities">> = {}, entity: Partial<ParkRow["entities"]> = {}): ParkRow => ({
  address: "神奈川県横浜市中区山下町1",
  location: "0101000020E610000045F5D6C056826140C009850838084240",
  is_free: null,
  place_amenities: [],
  ...over,
  entities: { public_id: name, name, matched: null, cities: cities.naka, ...entity },
});
const amenities = (values: Record<string, string>) => ({ place_amenities: Object.entries(values).map(([amenity, value]) => ({ amenity, value })) });
const names = (parks: readonly { name: string }[]) => parks.map((park) => park.name);

describe("toParks", () => {
  it("names only what a park is known to have, leaving out what it lacks, what is unknown and what is not one of the four filters", () => {
    const [park] = toParks([row("a", { ...amenities({ playground: "yes", sandbox: "unknown", parking: "no", wifi: "yes" }), is_free: true })]);
    expect(park.features).toEqual(["playground", "free"]);
    expect(toParks([row("b", { is_free: false })])[0].features).toEqual([]);
    expect(toParks([row("c")])[0].features).toEqual([]);
  });

  it("keeps a park without a readable position, only without a point, so the list still has it", () => {
    const parks = toParks([row("a", { location: null }), row("b", { location: "broken" })]);
    expect(parks.map((park) => park.point)).toEqual([null, null]);
  });

  it("marks a position worked out from the address, which needs its source credited and is only near the park", () => {
    expect(toParks([row("a", {}, { matched: "address" }), row("b")]).map((park) => park.approximate)).toEqual([true, false]);
    expect(toParks([row("a", { location: null }, { matched: "address" })])[0].approximate).toBe(false);
  });

  it("puts the parks in the order of the cities on the rest of the site, then by name, and a park without a city last", () => {
    const parks = toParks([row("い", {}, { cities: null }), row("う", {}, { cities: cities.nakahara }), row("え"), row("あ")]);
    expect(names(parks)).toEqual(["あ", "え", "う", "い"]);
  });
});

const parks = toParks([
  row("all", { ...amenities({ playground: "yes", sandbox: "yes", parking: "yes" }), is_free: true }),
  row("play", amenities({ playground: "yes", parking: "no" })),
  row("unknown", amenities({ playground: "unknown" })),
  row("kawasaki-nakahara", amenities({ playground: "yes", parking: "yes" }), { cities: cities.nakahara }),
  row("nowhere", {}, { cities: null }),
]);

describe("filterParks", () => {
  it("shows every park until something is chosen", () => {
    expect(filterParks(parks, [])).toHaveLength(5);
  });

  it("keeps only the parks known to have the thing, never one where it is unknown", () => {
    expect(names(filterParks(parks, ["playground"]))).toEqual(["all", "play", "kawasaki-nakahara"]);
  });

  it("asks for all the chosen things at once", () => {
    expect(names(filterParks(parks, ["playground", "parking"]))).toEqual(["all", "kawasaki-nakahara"]);
  });

  it("can end with none", () => {
    expect(filterParks(parks.filter((park) => park.city?.slug === "kawasaki-nakahara"), ["free"])).toEqual([]);
    expect(filterParks([], [])).toEqual([]);
  });
});

describe("parks by ward", () => {
  const yokohama = { slug: "yokohama", name: "横浜市" };
  const kawasaki = { slug: "kawasaki", name: "川崎市" };
  const known = [
    { ...yokohama, parent: null },
    { slug: "yokohama-naka", name: "横浜市中区", parent: yokohama },
    { slug: "yokohama-sakae", name: "横浜市栄区", parent: yokohama },
    { ...kawasaki, parent: null },
    { slug: "kawasaki-nakahara", name: "川崎市中原区", parent: kawasaki },
  ];

  const offered = parksByWard(new Map([["yokohama", 3], ["yokohama-naka", 3], ["kawasaki", 1], ["kawasaki-nakahara", 1]]), known);

  it("takes the counts of the regions, which are ready for every page, and not the 4,000 parks themselves, and leaves out a ward without a park", () => {
    expect(offered).toEqual([
      { slug: "yokohama", name: "横浜市", count: 3, wards: [{ slug: "yokohama-naka", name: "中区", count: 3 }] },
      { slug: "kawasaki", name: "川崎市", count: 1, wards: [{ slug: "kawasaki-nakahara", name: "中原区", count: 1 }] },
    ]);
  });

  it("offers the parks of which only the city is known under the name of the city, and leaves out a city without a park", () => {
    expect(parksByWard(new Map([["yokohama", 1]]), known)).toEqual([{ slug: "yokohama", name: "横浜市", count: 1, wards: [{ slug: "yokohama", name: "横浜市", count: 1 }] }]);
    expect(parksByWard(new Map([["yokohama", 5], ["yokohama-naka", 3]]), known)[0].wards.map(({ slug, count }) => [slug, count])).toEqual([["yokohama", 2], ["yokohama-naka", 3]]);
  });

  it("chooses the ward named in the address by its full name, the first when it names two", () => {
    expect(chosenWard(offered, known, { city: "yokohama-naka" })).toEqual({ slug: "yokohama-naka", name: "横浜市中区", count: 3 });
    expect(chosenWard(offered, known, { city: ["kawasaki-nakahara", "yokohama-naka"] })?.slug).toBe("kawasaki-nakahara");
  });

  it("chooses no ward when the address names none or one without a park", () => {
    for (const params of [{}, { city: "" }, { city: "yokohama-sakae" }, { city: "yokohama" }, { utm_source: "x" }]) expect(chosenWard(offered, known, params)).toBeNull();
  });
});

describe("the address of the map", () => {
  it("names the ward whose parks it shows", () => {
    expect(parkMapHref()).toBe("/spots/map");
    expect(parkMapHref("yokohama-naka")).toBe("/spots/map?city=yokohama-naka");
  });
});
