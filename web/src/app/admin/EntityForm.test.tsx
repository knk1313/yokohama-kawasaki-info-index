import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { EntityFields } from "./EntityForm";

const options = { cities: [], categories: [] };

describe("the dates in the form of an event", () => {
  it("shows which periods have unknown days and says in the label of the field how to mark one", () => {
    const occurrences = [{ starts_on: "2027-01-05", ends_on: "2027-01-29", start_time: null, end_time: null, days_known: false }];
    const markup = renderToStaticMarkup(<EntityFields kind="event" snapshot={{ name: "教室", occurrences }} origins={{}} options={options} />);
    expect(markup).toContain("2027-01-05〜2027-01-29 日は不明</textarea>");
    expect(markup).toContain("開催日（期間だけなら末尾に「日は不明」）</label>");
  });
});
