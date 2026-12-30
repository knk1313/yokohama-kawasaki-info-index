import { describe, expect, it } from "vitest";

const pages = import.meta.glob<string>(["./_site/*.{ts,tsx}", "./(site)/**/*.tsx", "../lib/*.ts", "../lib/parks/*.ts", "../site/*.ts", "../lib/search/*.ts", "../components/*.tsx", "!../**/*.test.{ts,tsx}"], {
  query: "?raw",
  import: "default",
  eager: true,
});

const EXPLAINS_THE_SCREEN = /を押すと|から探せます|探し直せます|に戻れます|選べるように|だけを載せています|自動で消え|の一覧は下に/;

describe("words on the public pages (docs/site-copy.md)", () => {
  it("use none of the listed phrases, which tell where to press, what a link does or how the page was put together, all of which the screen already shows", () => {
    expect(Object.keys(pages).length).toBeGreaterThan(80);
    for (const [path, source] of Object.entries(pages)) {
      for (const line of source.split("\n")) expect(line, path).not.toMatch(EXPLAINS_THE_SCREEN);
    }
  });

  it("call the hours of a place 利用時間 on cards and pages alike, since most places are public facilities, and two words would read as two facts", () => {
    for (const [path, source] of Object.entries(pages)) expect(source, path).not.toContain("営業時間");
  });
});
