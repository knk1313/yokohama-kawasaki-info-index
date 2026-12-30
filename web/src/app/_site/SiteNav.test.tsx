import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { SiteNav } from "./SiteNav";

const path = vi.hoisted(() => ({ value: "/" }));
vi.mock("next/navigation", () => ({ usePathname: () => path.value }));

const current = (pathname: string) => {
  path.value = pathname;
  return renderToStaticMarkup(<SiteNav />).match(/href="([^"]+)" aria-current="page"/)?.[1];
};

describe("site navigation", () => {
  it("leads to each kind of record and then to the regions, and to nothing this site does not have", () => {
    path.value = "/";
    const inline = renderToStaticMarkup(<SiteNav />).split("</ul>")[0];
    expect([...inline.matchAll(/<a[^>]*>([^<]+)</g)].map((m) => m[1])).toEqual(["イベント", "公共施設", "公園・スポット", "地域"]);
  });

  it("marks the kind as the current place on its list and on each page below it", () => {
    expect(current("/events")).toBe("/events");
    expect(current("/events/abc")).toBe("/events");
    expect(current("/spots/map")).toBe("/spots");
    expect(current("/calendar")).toBeUndefined();
  });
});
