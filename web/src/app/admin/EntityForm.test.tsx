import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { EntityFields } from "./EntityForm";

const options = { cities: [], categories: [] };

describe("a form that was sent back with a mistake", () => {
  const cities = [{ slug: "aoba", name: "青葉区" }, { slug: "asahi", name: "旭区" }];
  const drawn = (values?: Record<string, string>, kind: "event" | "facility" = "event") =>
    renderToStaticMarkup(
      <EntityFields
        kind={kind}
        snapshot={{ name: "教室", summary: "元の概要", city_slug: "aoba", is_free: true, amenities: { parking: "yes" } }}
        origins={{}}
        options={{ cities, categories: [] }}
        values={values}
      />,
    );

  it("shows what was typed in place of what is saved, in text, lists of choices and equipment alike", () => {
    const markup = drawn({ summary: "書き直した概要", city_slug: "asahi", is_free: "false", "amenity.parking": "no" }, "facility");
    expect(markup).toContain("書き直した概要</textarea>");
    expect(markup).toContain('<option value="asahi" selected="">');
    expect(markup).toContain('<option value="false" selected="">');
    expect(markup).toMatch(/<input type="radio"[^>]*name="amenity\.parking"[^>]*checked=""[^>]*value="no"/);
  });

  it("keeps a field empty when the admin emptied it, instead of bringing the saved text back", () => {
    expect(drawn({ summary: "" })).not.toContain("元の概要");
  });

  it("shows what is saved in a field that was not sent, and everywhere before the form is sent", () => {
    expect(drawn({ name: "教室" })).toContain("元の概要</textarea>");
    expect(drawn()).toContain("元の概要</textarea>");
  });
});

describe("the dates in the form of an event", () => {
  it("shows which periods have unknown days and says in the label of the field how to mark one", () => {
    const occurrences = [{ starts_on: "2027-01-05", ends_on: "2027-01-29", start_time: null, end_time: null, days_known: false }];
    const markup = renderToStaticMarkup(<EntityFields kind="event" snapshot={{ name: "教室", occurrences }} origins={{}} options={options} />);
    expect(markup).toContain("2027-01-05〜2027-01-29 日は不明</textarea>");
    expect(markup).toContain("開催日（期間だけなら末尾に「日は不明」）</label>");
  });
});
