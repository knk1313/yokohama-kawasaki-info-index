import { describe, expect, it, vi } from "vitest";
import { placeDetailMetadata } from "../../app/_site/PlacePages";
import { PLACE_KINDS } from "../places";
import { isListed, isThinPlace, type ListedEntity } from "../search/mappers";

const NOW = new Date("2027-01-16T09:00:00+09:00");
const POINT = "0101000020E610000045F5D6C056826140C009850838084240";
const facts = {
  hours_text: null, closed_days_text: null, is_free: null, fee_text: null, reservation_text: null, conditions_text: null, access_text: null, official_url: null,
};
type Known = Partial<{ [K in keyof typeof facts]: string | boolean }> & { summary?: string; amenities?: Record<string, string>; placed?: "source" | "address" };

const entity = vi.hoisted(() => ({ current: null as unknown }));
vi.mock("next/cache", () => ({ cacheLife: () => {}, cacheTag: () => {} }));
vi.mock("next/server", () => ({ connection: async () => {} }));
vi.mock("@/lib/search/repository", () => ({ getEntity: async () => entity.current }));

function listed({ summary = null as never, amenities = {}, placed, ...known }: Known): ListedEntity {
  const place_amenities = Object.entries(amenities).map(([amenity, value]) => ({ amenity, value }));
  const place = { ...facts, ...known, location: placed ? POINT : null, place_amenities } as ListedEntity["places"][number];
  return { kind: "spot", summary, matched: placed === "address" ? "address" : null, events: [], places: [place] };
}

function detail({ summary = null as never, amenities = {}, placed, ...known }: Known) {
  const position = placed === "source" ? { latitude: 35.4, longitude: 139.6 } : { latitude: null, longitude: null };
  return {
    public_id: "a000000001", kind: "spot", status: "published", name: "日吉公園", summary, city: { slug: "kawasaki-nakahara", name: "川崎市中原区" },
    category: { slug: "park", name: "公園" }, areas: [], sources: [], event: null, last_verified_at: null, last_fetched_at: null,
    place: { address: "神奈川県川崎市中原区1", ...position, ...facts, ...known, amenities },
  };
}

const THIN: [string, Known][] = [
  ["nothing but its name, category, ward and address", {}],
  ["a position worked out from the address, which says nothing the address does not", { placed: "address" }],
  ["amenities that are all unknown", { amenities: { playground: "unknown" } }],
  ["blank texts", { hours_text: " ", summary: "" }],
];

const WORTH: [string, Known][] = [
  ["hours", { hours_text: "9時から17時" }],
  ["closed days", { closed_days_text: "月曜日" }],
  ["a fee", { fee_text: "100円" }],
  ["whether it is free, also when it is not", { is_free: false }],
  ["how to book", { reservation_text: "電話" }],
  ["conditions", { conditions_text: "区民だけ" }],
  ["the way there", { access_text: "日吉駅から5分" }],
  ["a summary", { summary: "広場" }],
  ["an official page", { official_url: "https://example.org" }],
  ["an amenity known to be there", { amenities: { playground: "yes" } }],
  ["an amenity known to be missing", { amenities: { parking: "no" } }],
  ["a position given by its source", { placed: "source" }],
];

describe("which places are offered to search engines", () => {
  it.each([...THIN.map((row) => [...row, false] as const), ...WORTH.map((row) => [...row, true] as const)])(
    "decides the same in the sitemap and in the robots tag for a place with %s",
    async (_, known, offered) => {
      entity.current = detail(known);
      const { robots } = await placeDetailMetadata(PLACE_KINDS.spot, Promise.resolve({ id: "a000000001" }));
      expect(robots).toEqual(offered ? undefined : { index: false, follow: true });
      expect(isListed(listed(known), NOW)).toBe(offered);
    },
  );

  it("does not count amenities that no page shows", () => {
    expect(isThinPlace({ ...facts, summary: null, amenities: { meeting_room: "yes" }, positioned: false })).toBe(true);
  });
});
