import { afterEach, describe, expect, it, vi } from "vitest";

const asked: string[] = [];

async function askWith(schema: string) {
  vi.resetModules();
  vi.stubEnv("NEXT_PUBLIC_SUPABASE_URL", "http://localhost:54321");
  vi.stubEnv("NEXT_PUBLIC_SUPABASE_ANON_KEY", "key");
  vi.stubGlobal("fetch", async (_: string, init: RequestInit) => {
    asked.push(new Headers(init.headers).get("accept-profile") ?? "");
    return Response.json([]);
  });
  vi.doMock("@/site", () => ({ SITE: { schema } }));
  const { publicClient } = await import("./supabase");
  await publicClient().from("cities").select("slug");
  return asked.pop();
}

afterEach(() => {
  vi.doUnmock("@/site");
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

describe("the reads of the public pages", () => {
  it.each(["public", "sample_town"])("ask for the tables of the schema of the area (%s), since several areas share one database", async (schema) => {
    expect(await askWith(schema)).toBe(schema);
  });
});
