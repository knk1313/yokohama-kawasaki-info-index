import { afterEach, describe, expect, it, vi } from "vitest";
import siteLayout from "../(site)/layout.tsx?raw";
import { goToHash, placeLeft, startPlace, stoppedShort } from "./GoToHash";

const place = () => ({ scrollIntoView: vi.fn() });

describe("going to the place in the address after the content has arrived", () => {
  it("brings the element with that id into view", () => {
    const day = place();
    const find = vi.fn(() => day);
    goToHash({ hash: "#d-2027-01-10", scrollY: 0 }, find);
    expect(find).toHaveBeenCalledWith("d-2027-01-10");
    expect(day.scrollIntoView).toHaveBeenCalledTimes(1);
  });

  it("stays where the reader already is, when they scrolled while the page was loading", () => {
    const day = place();
    goToHash({ hash: "#d-2027-01-10", scrollY: 400 }, () => day);
    expect(day.scrollIntoView).not.toHaveBeenCalled();
  });

  it("does nothing without a place in the address, or when no element has it, such as a day that is over", () => {
    const find = vi.fn(() => null);
    goToHash({ hash: "", scrollY: 0 }, find);
    expect(find).not.toHaveBeenCalled();
    expect(() => goToHash({ hash: "#d-2026-12-31", scrollY: 0 }, find)).not.toThrow();
  });

  it("does not fail on an address that cannot be decoded", () => {
    const find = vi.fn(() => null);
    expect(() => goToHash({ hash: "#%E3", scrollY: 0 }, find)).not.toThrow();
    expect(find).toHaveBeenCalledWith("%E3");
  });
});

describe("coming back to a long list whose content arrives after the page has loaded", () => {
  const back = { type: "back_forward", documentPath: "/calendar", path: "/calendar" };

  it("finds where the reader left the page, when they come back to it or load it again", () => {
    expect(placeLeft(back, "9400")).toBe(9400);
    expect(placeLeft({ ...back, type: "reload" }, "9400")).toBe(9400);
  });

  it("starts anew when the page is opened from a link or an address, even if it was read before", () => {
    expect(placeLeft({ ...back, type: "navigate" }, "9400")).toBeNull();
  });

  it("starts anew when the page was reached inside the site after coming back to another page, since the browser still calls that a way back", () => {
    expect(placeLeft({ ...back, documentPath: "/" }, "9400")).toBeNull();
  });

  it("starts anew when nothing was kept, or what was kept is not a number", () => {
    expect(placeLeft(back, null)).toBeNull();
    expect(placeLeft(back, "")).toBeNull();
    expect(placeLeft(back, "abc")).toBeNull();
  });

  it("goes back there rather than to the day in the address, and also when the browser could go only as far as the short loading page reached", () => {
    const day = place();
    const scrollTo = vi.fn();
    startPlace({ left: 9400, hash: "#d-2027-01-20", scrollY: 170, innerHeight: 800 }, () => day, scrollTo);
    expect(scrollTo).toHaveBeenCalledWith(0, 9400);
    expect(day.scrollIntoView).not.toHaveBeenCalled();
  });

  it("stays at the top, and does not go to the day in the address, when the reader left the page at the top", () => {
    const day = place();
    const scrollTo = vi.fn();
    startPlace({ left: 0, hash: "#d-2027-01-20", scrollY: 0, innerHeight: 800 }, () => day, scrollTo);
    expect(scrollTo).not.toHaveBeenCalled();
    expect(day.scrollIntoView).not.toHaveBeenCalled();
  });

  it("moves only a page that the browser stopped within the first screen, since the loading page is one screen long and a reader further down has scrolled there", () => {
    expect(stoppedShort({ scrollY: 301, innerHeight: 800 }, 4700)).toBe(true);
    expect(stoppedShort({ scrollY: 4000, innerHeight: 800 }, 4700)).toBe(false);
    expect(stoppedShort({ scrollY: 4700, innerHeight: 800 }, 4700)).toBe(false);
    expect(stoppedShort({ scrollY: 600, innerHeight: 800 }, 500)).toBe(false);
  });

  it("goes to the day in the address when there is no place to go back to", () => {
    const day = place();
    const scrollTo = vi.fn();
    startPlace({ left: null, hash: "#d-2027-01-20", scrollY: 0, innerHeight: 800 }, () => day, scrollTo);
    expect(day.scrollIntoView).toHaveBeenCalledTimes(1);
    expect(scrollTo).not.toHaveBeenCalled();
  });
});

type Effect = () => (() => void) | void;

async function openDocument({ type, kept, path = "/calendar", hash = "#d-2027-01-20", blocked = false, longest = 301, scrollY = 170, entry }: { type: string; kept: Record<string, string>; path?: string; hash?: string; blocked?: boolean; longest?: number; scrollY?: number; entry?: string }) {
  vi.resetModules();
  const effects: Effect[] = [];
  vi.doMock("react", () => ({ useEffect: (run: Effect) => void effects.push(run) }));
  const listeners = new Map<string, Set<() => void>>();
  const page = { longest };
  const window = {
    location: { hash, pathname: path, search: "" },
    scrollY,
    innerHeight: 800,
    navigation: entry ? { currentEntry: { key: entry } } : undefined,
    scrollTo: vi.fn((_: number, y: number) => void (window.scrollY = Math.min(y, page.longest))),
    get sessionStorage() {
      if (blocked) throw new Error("blocked");
      return { getItem: (key: string) => kept[key] ?? null, setItem: (key: string, value: string) => void (kept[key] = value) };
    },
    addEventListener: (name: string, run: () => void) => void listeners.set(name, (listeners.get(name) ?? new Set()).add(run)),
    removeEventListener: (name: string, run: () => void) => void listeners.get(name)?.delete(run),
  };
  const watchers = new Set<() => void>();
  class ResizeObserver {
    constructor(private readonly run: () => void) {}
    observe(watched: unknown) {
      if (watched !== body) return;
      watchers.add(this.run);
      queueMicrotask(this.run);
    }
    disconnect() {
      watchers.delete(this.run);
    }
  }
  const day = place();
  const body = {};
  const document = {
    getElementById: () => day,
    body,
    visibilityState: "visible",
    addEventListener: window.addEventListener,
    removeEventListener: window.removeEventListener,
  };
  vi.stubGlobal("window", window);
  vi.stubGlobal("document", document);
  vi.stubGlobal("performance", { getEntriesByType: () => [{ type, name: `https://example.org${path}${hash}` }] });
  vi.stubGlobal("ResizeObserver", ResizeObserver);
  const parts = await import("./GoToHash");
  const show = async (part: () => null) => {
    part();
    const stop = effects.pop()?.();
    await Promise.resolve();
    return stop;
  };
  return {
    window,
    document,
    day,
    watching: () => watchers.size > 0,
    contentArrives: (reaches: number) => {
      page.longest = reaches;
      [...watchers].forEach((run) => run());
    },
    happens: (name: string) => [...(listeners.get(name) ?? [])].forEach((run) => run()),
    listening: () => [...listeners.values()].some((runs) => runs.size > 0),
    showLayout: () => show(parts.KeepPlace),
    showContent: () => show(parts.GoToHash),
  };
}

afterEach(() => {
  vi.doUnmock("react");
  vi.unstubAllGlobals();
});

describe("the content of a page that links to a day", () => {
  it("goes back to where the reader was, when they come back to the page", async () => {
    const { window, day, showContent } = await openDocument({ type: "back_forward", kept: { "place:/calendar": "9400" } });
    await showContent();
    expect(window.scrollTo).toHaveBeenCalledWith(0, 9400);
    expect(day.scrollIntoView).not.toHaveBeenCalled();
  });

  it("does not use the kept place again when the page is shown once more without loading, since the reader has moved on by then", async () => {
    const { window, showContent } = await openDocument({ type: "back_forward", kept: { "place:/calendar": "9400" } });
    await showContent();
    window.scrollTo.mockClear();
    window.scrollY = 200;
    await showContent();
    expect(window.scrollTo).not.toHaveBeenCalled();
  });
});

describe("keeping the place on every page of the site", () => {
  const list = { path: "/events", hash: "" };

  it("is part of the layout, so a list or a detail page needs nothing of its own", () => {
    expect(siteLayout).toContain("<KeepPlace />");
  });

  it("keeps the place when the reader leaves, for each address apart", async () => {
    const kept: Record<string, string> = { "place:/facilities": "50" };
    const { window, happens, showLayout } = await openDocument({ ...list, type: "navigate", kept });
    await showLayout();
    window.scrollY = 4700;
    happens("pagehide");
    expect(kept).toEqual({ "place:/facilities": "50", "place:/events": "4700" });
  });

  it("keeps it under the address the reader leaves from, after moving inside the site without loading", async () => {
    const kept: Record<string, string> = {};
    const { window, happens, showLayout } = await openDocument({ ...list, type: "navigate", kept });
    await showLayout();
    window.location = { hash: "", pathname: "/areas/kita/events", search: "?page=2" };
    window.scrollY = 900;
    happens("pagehide");
    expect(kept).toEqual({ "place:/areas/kita/events?page=2": "900" });
  });

  it("follows the page as the content arrives in parts, until the place is reached, and then leaves the reader alone", async () => {
    const { window, watching, contentArrives, showLayout } = await openDocument({ ...list, type: "back_forward", kept: { "place:/events": "4700" }, longest: 301 });
    await showLayout();
    contentArrives(301);
    expect(window.scrollY).toBe(301);
    contentArrives(2000);
    expect(window.scrollY).toBe(2000);
    expect(watching()).toBe(true);
    contentArrives(6000);
    expect(window.scrollY).toBe(4700);
    expect(watching()).toBe(false);
  });

  it("counts a place as reached when the browser rounds it", async () => {
    const { watching, contentArrives, showLayout } = await openDocument({ ...list, type: "back_forward", kept: { "place:/events": "4700.6" } });
    await showLayout();
    contentArrives(4700);
    expect(watching()).toBe(false);
  });

  it.each(["wheel", "touchstart", "pointerdown", "keydown", "popstate"])("gives way to the reader at the first %s, even if the place was not reached", async (sign) => {
    const { window, happens, watching, contentArrives, showLayout } = await openDocument({ ...list, type: "back_forward", kept: { "place:/events": "4700" }, longest: 301 });
    await showLayout();
    contentArrives(301);
    happens(sign);
    expect(watching()).toBe(false);
    window.scrollTo.mockClear();
    contentArrives(6000);
    expect(window.scrollTo).not.toHaveBeenCalled();
  });

  it("moves nothing when the page is opened from a link, or was left at the top", async () => {
    const opened = await openDocument({ ...list, type: "navigate", kept: { "place:/events": "4700" } });
    await opened.showLayout();
    expect(opened.watching()).toBe(false);
    const top = await openDocument({ ...list, type: "back_forward", kept: { "place:/events": "0" } });
    await top.showLayout();
    expect(top.watching()).toBe(false);
  });

  it("keeps the place it was going to when the reader leaves before the content has arrived, such as by loading twice", async () => {
    const kept: Record<string, string> = { "place:/events": "4700" };
    const { happens, showLayout } = await openDocument({ ...list, type: "reload", kept });
    await showLayout();
    happens("keydown");
    happens("pagehide");
    expect(kept["place:/events"]).toBe("4700");
  });

  it("keeps the new place when the reader has scrolled since, even if the old one was not reached", async () => {
    const kept: Record<string, string> = { "place:/events": "4700" };
    const { window, happens, showLayout } = await openDocument({ ...list, type: "reload", kept });
    await showLayout();
    happens("wheel");
    window.scrollY = 120;
    happens("pagehide");
    expect(kept["place:/events"]).toBe("120");
  });

  it("does not pull back a reader who scrolled before the page could run anything", async () => {
    const { window, watching, showLayout } = await openDocument({ ...list, type: "back_forward", kept: { "place:/events": "4700" }, longest: 6000, scrollY: 5500 });
    await showLayout();
    expect(watching()).toBe(false);
    expect(window.scrollY).toBe(5500);
  });

  it("tells two visits to the same address in one tab apart, where the browser names them", async () => {
    const kept: Record<string, string> = {};
    const first = await openDocument({ ...list, type: "navigate", kept, entry: "a" });
    await first.showLayout();
    first.window.scrollY = 4000;
    first.happens("pagehide");
    const second = await openDocument({ ...list, type: "navigate", kept, entry: "b" });
    await second.showLayout();
    second.window.scrollY = 300;
    second.happens("pagehide");
    const back = await openDocument({ ...list, type: "back_forward", kept, entry: "a" });
    await back.showLayout();
    back.contentArrives(6000);
    expect(back.window.scrollY).toBe(4000);
  });

  it("keeps the place when the tab is put away too, since a phone can drop the page without telling it", async () => {
    const kept: Record<string, string> = {};
    const { window, document, happens, showLayout } = await openDocument({ ...list, type: "navigate", kept });
    await showLayout();
    window.scrollY = 9000;
    happens("visibilitychange");
    expect(kept).toEqual({});
    document.visibilityState = "hidden";
    happens("visibilitychange");
    expect(kept["place:/events"]).toBe("9000");
  });

  it("does not fight with the content that links to a day: the reader who moved on after the place was reached stays there", async () => {
    const { window, day, happens, contentArrives, showLayout, showContent } = await openDocument({ type: "back_forward", kept: { "place:/calendar": "9400" } });
    await showLayout();
    contentArrives(12000);
    expect(window.scrollY).toBe(9400);
    happens("wheel");
    window.scrollY = 9900;
    await showContent();
    expect(window.scrollY).toBe(9900);
    expect(day.scrollIntoView).not.toHaveBeenCalled();
  });

  it("stops everything when the layout is taken away", async () => {
    const { listening, watching, showLayout } = await openDocument({ ...list, type: "back_forward", kept: { "place:/events": "4700" }, longest: 301 });
    const stop = await showLayout();
    expect(listening()).toBe(true);
    stop?.();
    expect(listening()).toBe(false);
    expect(watching()).toBe(false);
  });

  it("does not fail in a browser that does not let the site keep anything", async () => {
    const { watching, happens, showLayout } = await openDocument({ ...list, type: "back_forward", kept: {}, blocked: true });
    await showLayout();
    expect(watching()).toBe(false);
    expect(() => happens("pagehide")).not.toThrow();
  });
});
