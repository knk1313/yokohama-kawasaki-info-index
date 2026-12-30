import { afterEach, describe, expect, it, vi } from "vitest";
import robots from "@/app/robots";
import { securityHeaders } from "../security-headers";
import { canonicalRedirect } from "./canonical-host";
import { openToSearchEngines, siteUrl } from "./config";

const FREE = { VERCEL_PROJECT_PRODUCTION_URL: "yokohama-kawasaki.vercel.app" };

describe("the site on the free address", () => {
  afterEach(() => vi.unstubAllEnvs());

  it("knows its own address without a setting, and moves to the domain once one is added", () => {
    expect(siteUrl(FREE)).toBe("https://yokohama-kawasaki.vercel.app");
    expect(siteUrl({ VERCEL_PROJECT_PRODUCTION_URL: "example.org" })).toBe("https://example.org");
    expect(siteUrl({ ...FREE, SITE_URL: "https://example.org" })).toBe("https://example.org");
  });

  it("stays out of search engines until it has a domain of its own", () => {
    expect(openToSearchEngines(FREE)).toBe(false);
    expect(openToSearchEngines({})).toBe(false);
    expect(openToSearchEngines({ ...FREE, SITE_URL: "https://example.org" })).toBe(true);
  });

  it("says so on every response, and names no sitemap", () => {
    const tag = { key: "X-Robots-Tag", value: "noindex" };
    expect(securityHeaders(true, { hidden: true })).toContainEqual(tag);
    expect(securityHeaders(true)).not.toContainEqual(tag);
    vi.stubEnv("SITE_URL", "https://yokohama-kawasaki.vercel.app");
    expect(robots().sitemap).toBeUndefined();
    vi.stubEnv("SITE_URL", "https://example.org");
    expect(robots().sitemap).toBe("https://example.org/sitemap.xml");
  });

  it("never sends a visitor to the address of a development server", () => {
    expect(canonicalRedirect(new URL("https://a.vercel.app/events"), siteUrl({}), "production")).toBeNull();
  });
});
