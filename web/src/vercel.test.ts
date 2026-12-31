import { describe, expect, it } from "vitest";
import config from "../vercel.json";

describe("the Vercel settings", () => {
  it("stand in the folder that Vercel reads and run the pages in Tokyo, next to the database, since pages in the United States wait for every read to cross the Pacific", () => {
    expect(config.regions).toEqual(["hnd1"]);
  });
});
