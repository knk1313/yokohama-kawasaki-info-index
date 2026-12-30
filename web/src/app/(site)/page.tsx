import { unstable_rethrow } from "next/navigation";
import { connection } from "next/server";
import { Fragment, Suspense } from "react";
import { categoriesWithRecords } from "../_site/CategoryLinks";
import { HomeContent } from "../_site/HomeContent";
import { HomeHero } from "../_site/HomeHero";
import { calendarDays, stripDays, type CalendarDay } from "@/lib/calendar";
import { HOME_SECTION_SIZE } from "@/lib/home";
import { withRecords } from "@/lib/regions";
import { parseEventQuery, parsePlaceQuery } from "@/lib/search/params";
import { calendarEvents, listCategories, listCities, regionCounts, searchEvents, searchPlaces } from "@/lib/search/repository";
import { serializeJsonLd, websiteJsonLd } from "@/lib/seo/jsonld";
import { weekendTimetable, type Weekend } from "@/lib/weekend";
import { SITE } from "@/site";


export const metadata = { alternates: { canonical: "/" } };

export default function HomePage() {
  return (
    <main className="app__main">
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: serializeJsonLd(websiteJsonLd()) }} />
      <HomeHero>
        <h1 className="app__page-title app__home-title">
          {SITE.homeHeading.map((part, index) => (
            <Fragment key={part}>
              {index > 0 && <wbr />}
              {part}
            </Fragment>
          ))}
        </h1>
      </HomeHero>
      <Suspense fallback={<p className="app__empty">読み込んでいます</p>}>
        <HomeSections />
      </Suspense>
    </main>
  );
}

async function daysAhead(now: Date): Promise<{ days: CalendarDay[]; weekend: Weekend | null }> {
  try {
    const events = await calendarEvents(now);
    const days = calendarDays(events, now);
    return { days: stripDays(days), weekend: weekendTimetable(days, events, now) };
  } catch (error) {
    unstable_rethrow(error);
    console.error(error);
    return { days: [], weekend: null };
  }
}

async function HomeSections() {
  await connection();
  const now = new Date();
  const placeCategories = (kind: "facility" | "spot") =>
    categoriesWithRecords(listCategories(kind), async (c) => (await searchPlaces(kind, parsePlaceQuery({ category: c.slug }), 1)).total > 0);
  const [ahead, latest, facilities, spots, cities, event, facility, spot] = await Promise.all([
    daysAhead(now),
    searchEvents(parseEventQuery({ sort: "new" }), now, HOME_SECTION_SIZE),
    searchPlaces("facility", parsePlaceQuery({ sort: "new" }), HOME_SECTION_SIZE),
    searchPlaces("spot", parsePlaceQuery({}), HOME_SECTION_SIZE),
    listCities().then((all) => withRecords(all, regionCounts)),
    categoriesWithRecords(listCategories("event"), async (c) => (await searchEvents(parseEventQuery({ category: c.slug }), now, 1)).total > 0),
    placeCategories("facility"),
    placeCategories("spot"),
  ]);
  return (
    <HomeContent
      data={{
        ...ahead,
        latest,
        facilities: facilities.items,
        spots: spots.items,
        cities,
        categories: { event, facility, spot },
      }}
      now={now}
    />
  );
}
