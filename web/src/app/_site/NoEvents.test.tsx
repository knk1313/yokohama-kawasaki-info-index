import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { parseEventQuery, type RawParams } from "@/lib/search/params";
import page from "../(site)/events/page.tsx?raw";
import { NoEvents, thisMonthHref } from "./NoEvents";

const count = (total: number) => vi.fn(async () => total);

describe("a list of events without a result", () => {
  it("offers the events of this month when 今日 or 今週末 has none, since those leave out events of which only the period is known, and keeps the other conditions", async () => {
    for (const date of ["today", "weekend"]) {
      const params: RawParams = { date, city: ["yokohama-naka", "yokohama-izumi"], fee: "free", page: "2" };
      const counted = count(3);
      expect(await thisMonthHref(params, counted)).toBe("/events?date=month&city=yokohama-naka&city=yokohama-izumi&fee=free");
      expect(counted).toHaveBeenCalledWith({ ...parseEventQuery(params), date: "month", page: 1 });
    }
  });

  it("offers it only when the month has one, and never counts for a list that is not of today or the weekend", async () => {
    expect(await thisMonthHref({ date: "today" }, count(0))).toBeNull();
    for (const params of [{}, { date: "month" }, { q: "祭り" }]) {
      const counted = count(3);
      expect(await thisMonthHref(params, counted)).toBeNull();
      expect(counted).not.toHaveBeenCalled();
    }
  });

  it("says the fact in one sentence and then links to one place alone, the month or the list without conditions", () => {
    expect(renderToStaticMarkup(<NoEvents monthHref="/events?date=month" />)).toBe('<p class="app__empty">条件に合うイベントはありません。<a href="/events?date=month">今月のイベント</a></p>');
    expect(renderToStaticMarkup(<NoEvents monthHref={null} />)).toBe('<p class="app__empty">条件に合うイベントはありません。<a href="/events">条件をクリア</a></p>');
  });

  it("is what the page of events shows, counting the month only when its own list is empty", () => {
    expect(page).toContain("<NoEvents monthHref={monthHref} />");
    expect(page).toContain("result.total === 0 ? await thisMonthHref(");
  });
});
