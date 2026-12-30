import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { EventCard, heldDaysUnknown } from "@/components";
import { calendarDays, longRuns, type CalendarEvent } from "@/lib/calendar";
import { heldDaysNote } from "@/lib/facts";
import { eventSchedule, toEventSummary, withWholeRun, type EventRow } from "@/lib/search/mappers";
import repository from "@/lib/search/repository.ts?raw";
import { weekendTimetable } from "@/lib/weekend";
import eventPage from "../(site)/events/[id]/page.tsx?raw";
import { EventDateRow } from "./EventDateRows";

const NOW = new Date("2027-01-16T09:00:00+09:00");
const FROM = "2027-01-15";
const TO = "2027-01-29";
const listed = (next_days_known: boolean | undefined): EventRow => ({
  public_id: "a1", name: "親子体操教室", city_name: "横浜市中区", category_name: "子供向け", venue_name: "本牧地区センター", is_free: null, fee_text: null, event_status: "scheduled",
  next_starts_on: FROM, next_ends_on: TO, next_start_time: null, next_end_time: null, next_days_known, audiences: null, last_verified_at: null, source_names: null, total_count: 1,
});
const planned = (days_known: boolean | undefined, ends_on = TO): CalendarEvent => ({
  public_id: "a1", name: "親子体操教室", city_name: "横浜市中区", category_slug: "kids", is_free: null, event_status: "scheduled",
  occurrences: [{ starts_on: FROM, ends_on, start_time: null, end_time: null, days_known }],
});
const daysOf = (event: CalendarEvent) => calendarDays([event], NOW).filter((day) => day.entries.length > 0).map((day) => day.date);

describe("an event whose source gives a period and not the days it is held on", () => {
  it("is marked by the database and not by its length, so two weeks are enough, and one day or a period known to be held through is not marked", () => {
    expect(heldDaysUnknown(eventSchedule(FROM, TO, null, null, false))).toBe(true);
    expect(heldDaysUnknown(eventSchedule(FROM, TO, null, null, true))).toBe(false);
    expect(heldDaysUnknown(eventSchedule(FROM, TO, null, null))).toBe(false);
    expect(heldDaysUnknown(eventSchedule(FROM, FROM, null, null, false))).toBe(false);
  });

  it("shows its period on a card with 期間中 in place of 開催中, which would say it is held today", () => {
    const card = (known: boolean) => renderToStaticMarkup(<EventCard event={toEventSummary(listed(known))} now={NOW.toISOString()} />);
    expect(card(false)).toMatch(/2027\/1\/15.*1\/29/);
    expect(card(false)).toContain("期間中");
    expect(card(false)).not.toContain("開催中");
    expect(card(true)).toContain("開催中");
  });

  it("keeps the mark when the list puts the parts of a split period together", () => {
    const row = withWholeRun(listed(false), [{ starts_on: "2027-01-10", ends_on: "2027-01-14", start_time: null, end_time: null, days_known: false }, { starts_on: FROM, ends_on: TO, start_time: null, end_time: null, days_known: false }], NOW);
    expect(row.next_starts_on).toBe("2027-01-10");
    expect(heldDaysUnknown(toEventSummary(row).schedule)).toBe(true);
  });

  it("says 期間中 beside its last day in the rows of a region's page too", () => {
    const markup = renderToStaticMarkup(<EventDateRow row={listed(false)} now={NOW} />);
    expect(markup).toContain("〜1/29");
    expect(markup).toContain("期間中");
  });

  it("stands on no single day of the calendar, only in the list of periods below it, while a period held through stands on each of its days", () => {
    expect(daysOf(planned(false))).toEqual([]);
    expect(longRuns([planned(false)], NOW).map(({ times }) => times)).toEqual([["2027/1/15〜1/29"]]);
    expect(daysOf(planned(true))).toHaveLength(14);
    expect(longRuns([planned(true)], NOW)).toEqual([]);
  });

  it("stands on its day like any other when the period is a single day", () => {
    expect(daysOf(planned(false, FROM))).toEqual([]);
    expect(calendarDays([planned(false, FROM)], new Date("2027-01-15T09:00:00+09:00"))[0].entries).toHaveLength(1);
  });

  it("is left out of this weekend's timetable and its number, since nobody knows whether it is held then", () => {
    const weekend = (event: CalendarEvent) => weekendTimetable(calendarDays([event], NOW), [event], NOW);
    expect(weekend(planned(false))).toMatchObject({ total: 0, kids: 0 });
    expect(weekend(planned(false))?.days.every(({ others, timed, longRun }) => others.length + timed.length === 0 && !longRun)).toBe(true);
    expect(weekend(planned(true))).toMatchObject({ total: 1, kids: 1 });
  });

  it("tells on its own page that it may not be held every day", () => {
    expect(heldDaysNote({ schedule: eventSchedule(FROM, TO, null, null, false), officialUrl: "https://www.city.yokohama.lg.jp/", open: true })).toBe("期間中、毎日開かれるとは限りません。開催日は公式サイトで確かめてください。");
    expect(eventPage).toContain("eventSchedule(current.starts_on, current.ends_on, current.start_time, current.end_time, current.days_known)");
  });

  it("brings the mark along in every read of dates", () => {
    const reads = [...repository.matchAll(/event_occurrences(?:!inner)?\((starts_on[^)]*)\)/g)].map((m) => m[1]);
    expect(reads.length).toBeGreaterThanOrEqual(2);
    for (const columns of reads) expect(columns).toContain("days_known");
  });
});
